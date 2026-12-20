"""
Floating Adeet Control Bar — OpenSky-inspired Lightweight Desktop Command Bar.
Features:
- Global configurable Win32 RegisterHotKey (default Ctrl+Space, fallback Ctrl+Shift+Space / Alt+Space)
- Single-instance enforcement (both in-process singleton & Win32 named mutex for standalone mode)
- Live startup & hotkey diagnostic status exposed on bar and via get_hotkey_diagnostics()
- Draggable frameless always-on-top compact bar independent of the main chat window
- Voice activation button + immediate Stop/Esc interruption (cancels voice, computer use & active Dot)
- Text command input + Dot Agent selector + Screen Understanding privacy indicator
- Settings access + Minimize & Close/Hide controls
"""

import ctypes
import json
import os
import re
import sys
import threading
from typing import Callable, Dict, Optional

from PyQt6.QtCore import QFile, QIODevice, QObject, QPoint, Qt, QThread, QTimer, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor, QGuiApplication, QKeySequence, QShortcut
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineCore import QWebEngineScript
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QVBoxLayout, QWidget
import requests


SERVER_URL = os.environ.get("ADEET_SERVER_URL", "http://localhost:5000")
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
CONTROL_BAR_MUTEX_NAME = "Local\\AdeetAI_ControlBar_Mutex"

_bar_mutex_handle = None


def acquire_control_bar_mutex() -> bool:
    """Prevents multiple standalone Control Bar processes from competing for the hotkey."""
    global _bar_mutex_handle
    if not sys.platform.startswith("win"):
        return True
    try:
        k32 = ctypes.windll.kernel32
        h = k32.CreateMutexW(None, False, CONTROL_BAR_MUTEX_NAME)
        last_err = k32.GetLastError()
        if not h:
            return True
        if last_err == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(h)
            return False
        _bar_mutex_handle = h
        return True
    except Exception:
        return True


def release_control_bar_mutex() -> None:
    global _bar_mutex_handle
    if _bar_mutex_handle and sys.platform.startswith("win"):
        try:
            ctypes.windll.kernel32.CloseHandle(_bar_mutex_handle)
        except Exception:
            pass
        _bar_mutex_handle = None


def parse_hotkey_spec(spec: str):
    """Parses shortcut like 'Ctrl+Space' or 'Ctrl+Shift+Space' into (mods, vk)."""
    raw = str(spec or "Ctrl+Space").strip()
    parts = [p.strip().lower() for p in re.split(r"[+\s]+", raw) if p.strip()]
    mods = MOD_NOREPEAT
    vk = 0x20  # VK_SPACE
    for p in parts:
        if p in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif p == "alt":
            mods |= MOD_ALT
        elif p == "shift":
            mods |= MOD_SHIFT
        elif p == "space":
            vk = 0x20
        elif len(p) == 1 and p.isalnum():
            vk = ord(p.upper())
        elif p.startswith("f") and p[1:].isdigit():
            n = int(p[1:])
            if 1 <= n <= 12:
                vk = 0x6F + n
    return mods, vk


class WinHotkeyListener(QObject):
    triggered = pyqtSignal()
    hold_started = pyqtSignal()
    hold_released = pyqtSignal()
    escape_triggered = pyqtSignal()
    status_changed = pyqtSignal(dict)

    def __init__(self, shortcut: str = "Ctrl+Space", parent=None):
        super().__init__(parent)
        self.shortcut = shortcut or "Ctrl+Space"
        self.hold_mode = False
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._registered = False
        self._active_shortcut = ""
        self._error = ""
        self._fallback_used = False
        self._esc_active = False

    def set_hold_mode(self, enabled: bool):
        self.hold_mode = bool(enabled)

    def get_diagnostics(self) -> Dict[str, object]:
        return {
            "requested_shortcut": self.shortcut,
            "active_shortcut": self._active_shortcut,
            "registered": bool(self._registered),
            "fallback_used": bool(self._fallback_used),
            "error": self._error,
            "listener_alive": bool(self._thread and self._thread.is_alive()),
        }

    def start(self) -> bool:
        if not sys.platform.startswith("win"):
            self._error = "Global RegisterHotKey is only implemented on Windows."
            return False
        if self._thread and self._thread.is_alive():
            return self._registered
        self._stop_evt.clear()
        ready_evt = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(ready_evt,), daemon=True, name="AdeetBarHotkey")
        self._thread.start()
        ready_evt.wait(timeout=2.0)
        self.status_changed.emit(self.get_diagnostics())
        return self._registered

    def update_shortcut(self, shortcut: str) -> bool:
        self.stop()
        self.shortcut = str(shortcut or "Ctrl+Space").strip() or "Ctrl+Space"
        return self.start()

    def set_escape_active(self, enabled: bool):
        """Registers/unregisters global Esc interrupt ONLY while Control Bar is visible or working."""
        self._esc_active = bool(enabled)
        if sys.platform.startswith("win") and self._thread_id:
            try:
                # WM_APP + 1 -> toggle Esc hotkey on listener thread
                ctypes.windll.user32.PostThreadMessageW(int(self._thread_id), 0x8001, 1 if enabled else 0, 0)
            except Exception:
                pass

    def stop(self):
        self._stop_evt.set()
        if sys.platform.startswith("win") and self._thread_id:
            try:
                ctypes.windll.user32.PostThreadMessageW(int(self._thread_id), 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._registered = False
        self._thread_id = None

    def _run(self, ready_evt: threading.Event):
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        self._thread_id = int(k32.GetCurrentThreadId())

        candidates = [self.shortcut]
        for fb in ("Ctrl+Shift+Space", "Alt+Space"):
            if fb.lower() != self.shortcut.lower():
                candidates.append(fb)

        registered = False
        chosen = ""
        last_err = 0
        for idx, cand in enumerate(candidates):
            mods, vk = parse_hotkey_spec(cand)
            ctypes.set_last_error(0)
            if bool(u32.RegisterHotKey(None, 1, mods, vk)):
                registered = True
                chosen = cand
                self._fallback_used = idx > 0
                break
            last_err = int(ctypes.get_last_error() or 0)

        self._registered = registered
        self._active_shortcut = chosen
        if registered:
            self._error = f"Primary shortcut '{self.shortcut}' occupied (WinErr {last_err}); using '{chosen}'." if self._fallback_used else ""
        else:
            self._error = f"Failed to register global shortcut '{self.shortcut}' (WinErr {last_err}). Use the Control Bar button to open manually."
        ready_evt.set()
        if not registered:
            return

        from ctypes import wintypes

        msg = wintypes.MSG()
        try:
            while not self._stop_evt.is_set():
                ret = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                if msg.message == 0x8001:  # WM_APP + 1: toggle Esc hotkey
                    if msg.wParam:
                        u32.RegisterHotKey(None, 2, MOD_NOREPEAT, 0x1B)
                    else:
                        u32.UnregisterHotKey(None, 2)
                elif msg.message == WM_HOTKEY and msg.wParam == 1:
                    if self.hold_mode:
                        import time as _t
                        _, active_vk = parse_hotkey_spec(chosen or self.shortcut)
                        t0 = _t.monotonic()
                        held = False
                        while not self._stop_evt.is_set() and (int(u32.GetAsyncKeyState(active_vk)) & 0x8000):
                            if (_t.monotonic() - t0) >= 0.30:
                                held = True
                                self.hold_started.emit()
                                break
                            _t.sleep(0.025)
                        if held:
                            while not self._stop_evt.is_set() and (int(u32.GetAsyncKeyState(active_vk)) & 0x8000):
                                _t.sleep(0.025)
                            self.hold_released.emit()
                        else:
                            self.triggered.emit()
                    else:
                        self.triggered.emit()
                elif msg.message == WM_HOTKEY and msg.wParam == 2:
                    self.escape_triggered.emit()
        finally:
            try:
                u32.UnregisterHotKey(None, 1)
                u32.UnregisterHotKey(None, 2)
            except Exception:
                pass
            self._registered = False


class _BarCommandWorker(QThread):
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, endpoint: str, payload: dict, auth_token: str = ""):
        super().__init__()
        self.endpoint = endpoint
        self.payload = payload
        self.auth_token = auth_token

    def run(self):
        try:
            headers = {
                "Content-Type": "application/json",
                "X-Adeet-Client": "desktop-bar",
            }
            if self.auth_token:
                headers["Authorization"] = f"Bearer {self.auth_token}"
            r = requests.post(f"{SERVER_URL}{self.endpoint}", json=self.payload, headers=headers, timeout=25)
            data = {}
            try:
                data = r.json()
            except Exception:
                data = {"status": "error", "message": f"HTTP {r.status_code}"}
            data["_http_status"] = r.status_code
            self.completed.emit(data)
        except Exception as exc:
            self.failed.emit(str(exc))


_ALLOWED_BRIDGE_CHANNELS = {
    "overlay:draw",
    "overlay:clear",
    "agent:cursor-state",
    "agent:cursor-move",
    "voice:start",
    "voice:stop",
    "voice:transcript",
    "voice:level",
    "voice:state",
}


class AdeetBarBridge(QObject):
    """Strictly scoped QWebChannel bridge between adeet_bar.html renderer and desktop overlay/bar/voice."""

    def __init__(self, bar_window: "AdeetControlBarWindow", parent=None):
        super().__init__(parent)
        self._bar = bar_window
        self._drag_origin_win = QPoint()
        self._drag_origin_ptr = QPoint()

    @pyqtSlot(int, int)
    def resizeBar(self, width: int, height: int):
        self._bar.resize_to_content(width, height)

    @pyqtSlot(int, int)
    def beginDrag(self, screen_x: int, screen_y: int):
        self._drag_origin_win = self._bar.pos()
        self._drag_origin_ptr = QPoint(int(screen_x), int(screen_y))

    @pyqtSlot(int, int)
    def dragTo(self, screen_x: int, screen_y: int):
        self._bar._user_dragged = True
        delta = QPoint(int(screen_x), int(screen_y)) - self._drag_origin_ptr
        self._bar.move(self._drag_origin_win + delta)

    @pyqtSlot(bool)
    def setHoldMode(self, enabled: bool):
        self._bar._hotkey.set_hold_mode(bool(enabled))

    @pyqtSlot()
    def hideBar(self):
        self._bar.hide()

    @pyqtSlot()
    def openMainSettings(self):
        self._bar._handle_settings()

    @pyqtSlot(result=str)
    def getBarMeta(self) -> str:
        try:
            meta = {"control_bar": self._bar.get_hotkey_diagnostics()}
            if callable(self._bar.on_meta):
                extra = self._bar.on_meta()
                if isinstance(extra, dict):
                    meta.update(extra)
            return json.dumps(meta)
        except Exception as exc:
            return json.dumps({"status": "error", "error": str(exc)})

    @pyqtSlot(str, str, result=str)
    def dispatchChannel(self, channel: str, payload_json: str) -> str:
        ch = str(channel or "").strip()
        if ch not in _ALLOWED_BRIDGE_CHANNELS:
            return json.dumps({"status": "error", "error": f"Blocked channel: {ch}"})
        try:
            payload = json.loads(payload_json or "{}")
            if not isinstance(payload, dict):
                return json.dumps({"status": "error", "error": "Invalid JSON object payload."})
        except Exception:
            return json.dumps({"status": "error", "error": "Malformed JSON payload."})

        try:
            res = self._bar.handle_overlay_channel(ch, payload)
            return json.dumps(res)
        except Exception as exc:
            return json.dumps({"status": "error", "error": str(exc)})


class AdeetControlBarWindow(QWidget):
    """Frameless, transparent, always-on-top Adeet Bar (Phase 1 exact adeet-overlay-v4.html UI + Phase 7 Voice)."""

    DEFAULT_WIDTH = 344
    DEFAULT_HEIGHT = 96
    EXPANDED_WIDTH = 684
    _eval_js_signal = pyqtSignal(str)

    def __init__(
        self,
        auth_token: str = "",
        on_open_settings: Optional[Callable[[], None]] = None,
        shortcut: str = "Ctrl+Space",
        on_stop: Optional[Callable[[], None]] = None,
        on_channel: Optional[Callable[[str, dict], dict]] = None,
        on_meta: Optional[Callable[[], dict]] = None,
        auth_token_provider: Optional[Callable[[], str]] = None,
    ):
        super().__init__()
        self.auth_token = auth_token
        self.auth_token_provider = auth_token_provider
        self.on_open_settings = on_open_settings
        self.on_stop = on_stop
        self.on_channel = on_channel
        self.on_meta = on_meta
        self._busy = False
        self._user_dragged = False
        self._last_esc_ts = 0.0
        self._hotkey = WinHotkeyListener(shortcut=shortcut, parent=self)
        self._hotkey.triggered.connect(self.on_hotkey_tap)
        self._hotkey.hold_started.connect(self.on_hotkey_hold_start)
        self._hotkey.hold_released.connect(self.on_hotkey_hold_release)
        self._hotkey.escape_triggered.connect(self._on_escape)
        self._hotkey.status_changed.connect(self._on_hotkey_status)
        self._eval_js_signal.connect(self._run_eval_js_on_gui, Qt.ConnectionType.QueuedConnection)

        self._init_ui()

    def start_hotkey(self) -> bool:
        ok = self._hotkey.start()
        self._on_hotkey_status(self._hotkey.get_diagnostics())
        return ok

    def update_shortcut(self, shortcut: str) -> bool:
        ok = self._hotkey.update_shortcut(shortcut)
        self._on_hotkey_status(self._hotkey.get_diagnostics())
        return ok

    def stop_hotkey(self):
        self._hotkey.stop()

    def get_hotkey_diagnostics(self) -> Dict[str, object]:
        diag = self._hotkey.get_diagnostics()
        diag["bar_visible"] = bool(self.isVisible() and not self.isMinimized())
        diag["busy"] = bool(self._busy)
        return diag

    def set_auth_token(self, token: str):
        self.auth_token = str(token or "").strip()

    def _on_hotkey_status(self, _diag: Dict[str, object]):
        self.eval_js("window.__ADEET_BAR__ && window.__ADEET_BAR__.refreshBarMetadata && window.__ADEET_BAR__.refreshBarMetadata();")

    def _init_ui(self):
        self.setWindowTitle("Adeet AI Control Bar")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(self.DEFAULT_WIDTH, self.DEFAULT_HEIGHT)

        self._position_top_center()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.web = QWebEngineView(self)
        self.web.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.web.setStyleSheet("background: transparent;")
        self.web.page().setBackgroundColor(QColor(Qt.GlobalColor.transparent))

        self._channel = QWebChannel(self.web.page())
        self._bridge = AdeetBarBridge(self, self.web.page())
        self._channel.registerObject("adeetBridge", self._bridge)
        self.web.page().setWebChannel(self._channel)
        self._inject_qwebchannel_script()
        self.web.load(QUrl(f"{SERVER_URL}/adeet-bar"))
        lay.addWidget(self.web)

        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._esc_shortcut.activated.connect(self._on_escape)

    def _inject_qwebchannel_script(self) -> None:
        """Inject Qt's official qwebchannel.js at DocumentCreation so http:// origins never hit blocked qrc:// loads."""
        try:
            qwc = QFile(":/qtwebchannel/qwebchannel.js")
            if not qwc.open(QIODevice.OpenModeFlag.ReadOnly):
                return
            src = bytes(qwc.readAll()).decode("utf-8", errors="ignore")
            qwc.close()
            if not src.strip():
                return
            sc = QWebEngineScript()
            sc.setName("adeet_qtwebchannel")
            sc.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
            sc.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
            sc.setRunsOnSubFrames(False)
            sc.setSourceCode(src)
            self.web.page().scripts().insert(sc)
        except Exception:
            pass

    def _position_top_center(self):
        scr = QGuiApplication.primaryScreen()
        if scr:
            geo = scr.availableGeometry()
            w = min(self.DEFAULT_WIDTH, max(280, geo.width() - 24))
            self.resize(w, self.height())
            self.move(geo.left() + max(0, (geo.width() - w) // 2), geo.top() + 8)

    def resize_to_content(self, width: int, height: int):
        scr = self.screen() or QGuiApplication.primaryScreen()
        max_w = scr.availableGeometry().width() - 16 if scr else 1200
        max_h = scr.availableGeometry().height() - 24 if scr else 700
        cw = self.width() if int(width) <= 0 else max(280, min(int(width), max(320, min(self.EXPANDED_WIDTH + 40, max_w))))
        ch = max(78, min(int(height), max_h))
        if cw != self.width() or ch != self.height():
            self.resize(cw, ch)
            if not self._user_dragged and int(width) > 0 and scr:
                geo = scr.availableGeometry()
                self.move(geo.left() + max(0, (geo.width() - cw) // 2), self.y())

    def set_bar_width(self, width: int):
        scr = self.screen() or QGuiApplication.primaryScreen()
        max_w = scr.availableGeometry().width() - 16 if scr else 1200
        nw = max(280, min(int(width), max_w))
        self.resize(nw, self.height())
        if scr:
            geo = scr.availableGeometry()
            self.move(geo.left() + max(0, (geo.width() - nw) // 2), self.y())

    def _run_eval_js_on_gui(self, script: str):
        try:
            if hasattr(self, "web") and self.web is not None:
                self.web.page().runJavaScript(script)
        except Exception:
            pass

    def eval_js(self, script: str, callback=None):
        try:
            if hasattr(self, "web") and self.web is not None:
                if callback is not None:
                    self.web.page().runJavaScript(script, callback)
                elif QThread.currentThread() != self.thread():
                    self._eval_js_signal.emit(str(script))
                else:
                    self.web.page().runJavaScript(script)
        except Exception:
            pass

    def handle_overlay_channel(self, channel: str, payload: dict) -> dict:
        if callable(self.on_channel):
            return self.on_channel(channel, payload)
        # Standalone HTTP fallback if on_channel hook wasn't passed
        ep_map = {
            "overlay:draw": "/api/overlay/draw",
            "overlay:clear": "/api/overlay/clear",
            "agent:cursor-state": "/api/agent/cursor-state",
            "agent:cursor-move": "/api/agent/cursor-move",
            "voice:start": "/api/voice/handsfree/start",
            "voice:stop": "/api/voice/handsfree/stop",
        }
        ep = ep_map.get(channel)
        if not ep:
            return {"status": "error", "error": f"Unknown channel {channel}"}
        hdrs = {"Content-Type": "application/json", "X-Adeet-Client": "desktop-bar"}
        tok = str(self.auth_token or "").strip()
        if not tok and callable(self.auth_token_provider):
            try:
                tok = str(self.auth_token_provider() or "").strip()
            except Exception:
                tok = ""
        if tok:
            hdrs["Authorization"] = f"Bearer {tok}"
        r = requests.post(f"{SERVER_URL}{ep}", json=payload, headers=hdrs, timeout=3.0)
        if r.status_code == 401:
            return {"status": "error", "code": 401, "error": "Sign in to Adeet AI first to use voice control."}
        return r.json() if r.content else {"status": "success"}

    def push_voice_event(self, evt: dict) -> None:
        try:
            payload = json.dumps(evt or {})
            self.eval_js(f"try{{window.__ADEET_VOICE__&&window.__ADEET_VOICE__.handleIncomingEvent({payload});}}catch(e){{}}")
        except Exception:
            pass

    def _on_escape(self):
        import time as _t
        now = _t.monotonic()
        if (now - self._last_esc_ts) < 0.16:
            return
        self._last_esc_ts = now
        # Two-step Esc: 1st Esc stops active task; 2nd Esc collapses card to compact pill; 3rd Esc hides Bar
        def _after_js(res):
            if res == "hide_bar":
                self.stop_active_task()
                self.hide()
                self._hotkey.set_escape_active(False)
            elif res == "stopped":
                if callable(self.on_stop):
                    try:
                        self.on_stop()
                    except Exception:
                        pass
        if self.isVisible():
            self.eval_js(
                "try{window.__ADEET_BAR__&&window.__ADEET_BAR__.handleEscapeKey?window.__ADEET_BAR__.handleEscapeKey():'hide_bar'}catch(e){'hide_bar'}",
                _after_js,
            )
        else:
            self.stop_active_task()
            self.hide()
            self._hotkey.set_escape_active(False)

    def show_and_focus(self, start_voice_tap: bool = False):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._hotkey.set_escape_active(True)
        if sys.platform.startswith("win"):
            try:
                u32 = ctypes.windll.user32
                fg = u32.GetForegroundWindow()
                fg_tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
                cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
                if fg_tid and fg_tid != cur_tid:
                    u32.AttachThreadInput(cur_tid, fg_tid, True)
                    u32.SetForegroundWindow(int(self.winId()))
                    u32.AttachThreadInput(cur_tid, fg_tid, False)
                else:
                    u32.SetForegroundWindow(int(self.winId()))
            except Exception:
                pass
        self.web.setFocus()
        sv = "true" if start_voice_tap else "false"
        self.eval_js(f"try{{window.__ADEET_BAR__&&window.__ADEET_BAR__.onShowFromHost({sv});}}catch(e){{try{{document.getElementById('q')&&document.getElementById('q').focus();}}catch(_e){{}}}}")

    def on_hotkey_tap(self):
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.show_and_focus(start_voice_tap=True)

    def on_hotkey_hold_start(self):
        if not self.isVisible() or self.isMinimized():
            self.show_and_focus(start_voice_tap=False)
        self.eval_js("try{window.__ADEET_BAR__&&window.__ADEET_BAR__.onHoldStart&&window.__ADEET_BAR__.onHoldStart();}catch(e){}")

    def on_hotkey_hold_release(self):
        self.eval_js("try{window.__ADEET_BAR__&&window.__ADEET_BAR__.onHoldRelease&&window.__ADEET_BAR__.onHoldRelease();}catch(e){}")

    def hideEvent(self, event):
        self._hotkey.set_escape_active(False)
        self.eval_js("try{window.__ADEET_BAR__&&window.__ADEET_BAR__.onHostHidden&&window.__ADEET_BAR__.onHostHidden();}catch(e){}")
        super().hideEvent(event)

    def closeEvent(self, event):
        self.stop_hotkey()
        super().closeEvent(event)

    def toggle_visibility(self):
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.show_and_focus(start_voice_tap=False)

    def _handle_settings(self):
        if callable(self.on_open_settings):
            self.on_open_settings()

    def stop_active_task(self):
        self._busy = False
        if callable(self.on_stop):
            try:
                self.on_stop()
            except Exception:
                pass
        self.eval_js("try{if(window.handleRequest)window.handleRequest('stop','typed');}catch(e){}")
