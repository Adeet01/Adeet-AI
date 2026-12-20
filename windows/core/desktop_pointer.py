"""
Adeet AI — Completely Independent Virtual AI Cursor & Shared Desktop Control Engine
Maintains a dedicated, visually branded Adeet AI virtual cursor overlay with its own
independent (X, Y) coordinates and target highlight/annotation overlay.

CRITICAL ARCHITECTURE INVARIANT:
- Never calls SetCursorPos() or mouse SendInput() for AI cursor movement or clicks.
- Never queries GetCursorPos() as the AI cursor's own position state.
- User retains 100% uninterrupted physical mouse control at all times.
- Real button clicks, text entry, scrolling, and UI discovery use Windows UI Automation
  (IUIAutomation COM) and Win32 window/control messages (BM_CLICK, WM_CHAR, WM_VSCROLL).
- When an application does not expose independent accessibility/message support, the
  limitation is disclosed honestly rather than secretly hijacking the physical cursor.
"""

import ctypes
from ctypes import wintypes
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.win_uia_backend import (
    SENSITIVE_TITLE_RE,
    arrange_desktop_windows,
    inspect_window_elements,
    invoke_accessible_element,
    list_external_window_hwnds,
    resolve_ui_element_at_point,
    resolve_ui_target,
    scroll_accessible_element,
    send_keyboard_shortcut_only,
    type_into_accessible_element,
)

# Keyboard-only SendInput support for explicit shortcuts (zero mouse events!)
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
SM_CXSCREEN = 0
SM_CYSCREEN = 1

VK_MAP: Dict[str, int] = {
    "ctrl": 0x11,
    "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    "lwin": 0x5B,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pgup": 0x21,
    "pgdn": 0x22,
}
for _i in range(1, 13):
    VK_MAP[f"f{_i}"] = 0x6F + _i
for _ch in "abcdefghijklmnopqrstuvwxyz":
    VK_MAP[_ch] = ord(_ch.upper())
for _d in "0123456789":
    VK_MAP[_d] = ord(_d)

SAFE_DESKTOP_APPS: Dict[str, List[str]] = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "paint": ["mspaint.exe"],
    "mspaint": ["mspaint.exe"],
    "explorer": ["explorer.exe"],
    "file explorer": ["explorer.exe"],
    "edge": ["cmd.exe", "/c", "start", "", "msedge"],
    "chrome": ["cmd.exe", "/c", "start", "", "chrome"],
    "vscode": ["cmd.exe", "/c", "start", "", "code"],
    "vs code": ["cmd.exe", "/c", "start", "", "code"],
    "wordpad": ["write.exe"],
    "word": ["cmd.exe", "/c", "start", "", "winword"],
    "browser": ["cmd.exe", "/c", "start", "", "msedge"],
    "settings": ["cmd.exe", "/c", "start", "", "ms-settings:"],
    "snipping tool": ["SnippingTool.exe"],
}

ADMIN_OR_CONSEQUENTIAL_APPS = {
    "powershell", "cmd", "terminal", "wt", "regedit", "taskmgr", "msiexec", "control", "mmc", "diskpart",
}

_APP_CATALOG_LOCK = threading.Lock()
_APP_CATALOG_CACHE: Dict[str, Any] = {"ts": 0.0, "shortcuts": [], "start_apps": []}
_SKIP_SHORTCUT_RE = re.compile(r"^(?:uninstall|remove|help|manual|faq|readme|release\s+notes)\b", re.IGNORECASE)


def _get_windows_app_catalog(force_refresh: bool = False) -> Dict[str, Any]:
    """Enumerates Start Menu/Desktop shortcuts and shell:AppsFolder StartApps with 60s caching."""
    now = time.time()
    with _APP_CATALOG_LOCK:
        if not force_refresh and (now - float(_APP_CATALOG_CACHE.get("ts") or 0.0)) < 60.0 and _APP_CATALOG_CACHE.get("shortcuts"):
            return _APP_CATALOG_CACHE

    shortcuts: List[Tuple[str, str]] = []
    if sys.platform.startswith("win"):
        roots = [
            os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
            os.path.join(os.environ.get("PROGRAMDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
            os.path.join(os.environ.get("USERPROFILE", ""), "Desktop"),
            os.path.join(os.environ.get("PUBLIC", ""), "Desktop"),
        ]
        seen_paths = set()
        for root in roots:
            if not root or not os.path.isdir(root):
                continue
            for dirpath, _dirnames, filenames in os.walk(root):
                for fn in filenames:
                    low_fn = fn.lower()
                    if not (low_fn.endswith(".lnk") or low_fn.endswith(".url")):
                        continue
                    stem = os.path.splitext(fn)[0].strip()
                    if not stem or _SKIP_SHORTCUT_RE.search(stem):
                        continue
                    full_p = os.path.join(dirpath, fn)
                    key_p = full_p.lower()
                    if key_p not in seen_paths:
                        seen_paths.add(key_p)
                        shortcuts.append((stem, full_p))

    start_apps: List[Tuple[str, str]] = []
    if sys.platform.startswith("win"):
        try:
            ps_res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
                capture_output=True,
                text=True,
                timeout=6,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
            if ps_res.returncode == 0 and ps_res.stdout.strip():
                parsed = json.loads(ps_res.stdout)
                items = parsed if isinstance(parsed, list) else ([parsed] if isinstance(parsed, dict) else [])
                for it in items:
                    nm = str(it.get("Name") or "").strip()
                    aid = str(it.get("AppID") or "").strip()
                    if nm and aid and not _SKIP_SHORTCUT_RE.search(nm):
                        start_apps.append((nm, aid))
        except Exception:
            pass

    with _APP_CATALOG_LOCK:
        _APP_CATALOG_CACHE["ts"] = now
        _APP_CATALOG_CACHE["shortcuts"] = shortcuts
        _APP_CATALOG_CACHE["start_apps"] = start_apps
        return _APP_CATALOG_CACHE


def _match_catalog_entry(query: str, entries: List[Tuple[str, str]]) -> Optional[Tuple[str, str]]:
    q = re.sub(r"\s+", " ", (query or "").strip().lower())
    q_comp = q.replace(" ", "")
    if not q:
        return None
    best_score = -1
    best_item: Optional[Tuple[str, str]] = None
    for name, val in entries:
        nm = re.sub(r"\s+", " ", name.strip().lower())
        nm_comp = nm.replace(" ", "")
        score = -1
        if nm == q or nm_comp == q_comp:
            score = 100
        elif nm.startswith(q + " ") or nm_comp.startswith(q_comp):
            score = 80 - min(20, max(0, len(nm) - len(q)))
        elif re.search(r"\b" + re.escape(q) + r"\b", nm):
            score = 60 - min(20, max(0, len(nm) - len(q)))
        elif len(q_comp) >= 4 and q_comp in nm_comp:
            score = 40 - min(20, max(0, len(nm_comp) - len(q_comp)))
        if score > best_score:
            best_score = score
            best_item = (name, val)
    return best_item if best_score > 0 else None


def resolve_installed_windows_app(app_query: str) -> Optional[Dict[str, Any]]:
    """
    Resolves an installed Windows application by query across:
    1. SAFE_DESKTOP_APPS aliases
    2. Start Menu / Desktop shortcuts (.lnk / .url)
    3. Windows StartApps / shell:AppsFolder AUMIDs (e.g. Roblox GDK/Store apps)
    4. Windows App Paths / PATH executables
    5. Registered custom URI protocol schemes (only when URL Protocol exists in registry)
    """
    raw = re.sub(r'[&|;><`$\r\n"\']', "", str(app_query or "")).strip()
    raw = re.sub(r"^(?:the|my|app|application)\s+", "", raw, flags=re.IGNORECASE).strip()
    if not raw or len(raw) > 80:
        return None
    low = raw.lower()
    if low.startswith(("http://", "https://", "file://")):
        return None

    alias_map = {"code": "vscode", "msedge": "edge", "file explorer": "explorer"}
    canon = alias_map.get(low, low)
    if canon in SAFE_DESKTOP_APPS:
        return {"kind": "cmd", "name": canon, "cmd": list(SAFE_DESKTOP_APPS[canon])}

    if not sys.platform.startswith("win"):
        return None

    cat = _get_windows_app_catalog()
    sc_match = _match_catalog_entry(low, cat.get("shortcuts") or [])
    sa_match = _match_catalog_entry(low, cat.get("start_apps") or [])

    # Prefer exact StartApps match when exact (e.g. 'roblox' -> ROBLOXCorporation.RobloxGDK_...!Game)
    if sa_match and sa_match[0].strip().lower() == low:
        aid = sa_match[1]
        if aid.lower().endswith(".exe") and os.path.exists(aid):
            return {"kind": "exe", "name": sa_match[0], "cmd": [aid]}
        return {"kind": "aumid", "name": sa_match[0], "app_id": aid, "cmd": ["explorer.exe", f"shell:AppsFolder\\{aid}"]}

    if sc_match:
        return {"kind": "shortcut", "name": sc_match[0], "path": sc_match[1]}

    if sa_match:
        aid = sa_match[1]
        if aid.lower().endswith(".exe") and os.path.exists(aid):
            return {"kind": "exe", "name": sa_match[0], "cmd": [aid]}
        return {"kind": "aumid", "name": sa_match[0], "app_id": aid, "cmd": ["explorer.exe", f"shell:AppsFolder\\{aid}"]}

    # Check Windows App Paths + PATH
    try:
        import winreg
        exe_candidates = [f"{low}.exe", f"{low.replace(' ', '')}.exe"]
        for root_hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for exe_nm in exe_candidates:
                sub = f"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{exe_nm}"
                try:
                    with winreg.OpenKey(root_hive, sub) as k:
                        val, _ = winreg.QueryValueEx(k, None)
                        exe_p = str(val or "").strip().strip('"')
                        if exe_p and os.path.exists(exe_p):
                            return {"kind": "exe", "name": raw, "cmd": [exe_p]}
                except OSError:
                    continue
        # Registered custom URI scheme (requires explicit URL Protocol value)
        scheme_cand = re.sub(r"[^a-z0-9\-+.]", "", low.replace(" ", ""))
        if scheme_cand:
            for hive, base in ((winreg.HKEY_CURRENT_USER, "Software\\Classes"), (winreg.HKEY_CLASSES_ROOT, "")):
                sub = f"{base}\\{scheme_cand}" if base else scheme_cand
                try:
                    with winreg.OpenKey(hive, sub) as k:
                        winreg.QueryValueEx(k, "URL Protocol")
                        return {"kind": "uri", "name": raw, "uri": f"{scheme_cand}:"}
                except OSError:
                    continue
    except Exception:
        pass

    which_p = shutil.which(low) or shutil.which(f"{low}.exe")
    if which_p:
        return {"kind": "exe", "name": raw, "cmd": [which_p]}
    return None

SENSITIVE_WINDOW_RE = SENSITIVE_TITLE_RE

SENSITIVE_INPUT_RE = re.compile(
    r"(AIza[0-9A-Za-z_\-]{20,}|sk-[0-9A-Za-z\-]{16,}|ghp_[0-9A-Za-z]{20,}|gsk_[0-9A-Za-z]{20,}|"
    r"\b(?:password|passcode|pin|cvv|otp|secret_key|api_key)\s*[:=])",
    re.IGNORECASE,
)

CONSEQUENTIAL_TEXT_RE = re.compile(
    r"\b(delete|remove|erase|overwrite|format|install|uninstall|shutdown|restart|reboot|purchase|checkout|"
    r"buy now|pay now|send email|send message|publish|submit|transfer money|submit payment|runas|admin|"
    r"drop table|rm -rf|del /|rmdir)\b",
    re.IGNORECASE,
)


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


def _user32():
    return ctypes.windll.user32


def get_virtual_bounds() -> Tuple[int, int, int, int]:
    u32 = _user32()
    vx = u32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = u32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = u32.GetSystemMetrics(SM_CXVIRTUALSCREEN) or u32.GetSystemMetrics(SM_CXSCREEN) or 1920
    vh = u32.GetSystemMetrics(SM_CYVIRTUALSCREEN) or u32.GetSystemMetrics(SM_CYSCREEN) or 1080
    return vx, vy, vw, vh


def clamp_coords(x: int, y: int) -> Tuple[int, int]:
    vx, vy, vw, vh = get_virtual_bounds()
    cx = max(vx, min(vx + vw - 1, int(x)))
    cy = max(vy, min(vy + vh - 1, int(y)))
    return cx, cy


def _resolve_agent_svg_path(filename: str) -> Optional[str]:
    candidates = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(sys._MEIPASS, "ui", "static", "assets", "agent", filename))
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates.append(os.path.join(root_dir, "ui", "static", "assets", "agent", filename))
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


def _system_prefers_reduced_motion() -> bool:
    if not sys.platform.startswith("win"):
        return False
    try:
        anim = wintypes.BOOL(1)
        # SPI_GETCLIENTAREAANIMATION = 0x1042
        if _user32().SystemParametersInfoW(0x1042, 0, ctypes.byref(anim), 0):
            return not bool(anim.value)
    except Exception:
        pass
    return False


def _enforce_win32_click_through(widget: Any) -> None:
    """Guarantees Win32 WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_NOACTIVATE so overlay never captures clicks or focus."""
    if not sys.platform.startswith("win") or widget is None:
        return
    try:
        hwnd = int(widget.winId())
        if not hwnd:
            return
        u32 = _user32()
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_NOACTIVATE = 0x08000000
        WS_EX_TOOLWINDOW = 0x00000080
        cur = int(u32.GetWindowLongW(hwnd, GWL_EXSTYLE))
        u32.SetWindowLongW(hwnd, GWL_EXSTYLE, cur | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
    except Exception:
        pass


def _physical_to_qt_logical(px: int, py: int, QGuiApplication: Any) -> Tuple[int, int, float]:
    """Maps physical desktop coordinates (including multi-monitor & negative origins) to Qt logical coordinates."""
    try:
        screens = list(QGuiApplication.screens() or [])
        if screens:
            for scr in screens:
                g = scr.geometry()
                dpr = float(scr.devicePixelRatio() or 1.0)
                p_left = g.x() * dpr
                p_top = g.y() * dpr
                p_right = (g.x() + g.width()) * dpr
                p_bottom = (g.y() + g.height()) * dpr
                if p_left <= px < p_right and p_top <= py < p_bottom:
                    lx = g.x() + (px - p_left) / dpr
                    ly = g.y() + (py - p_top) / dpr
                    return int(round(lx)), int(round(ly)), dpr
            # Nearest screen fallback (if coordinate sits on monitor edge or off-bounds)
            best_scr = min(
                screens,
                key=lambda s: (
                    max(0.0, max(s.geometry().x() * float(s.devicePixelRatio() or 1.0) - px, px - (s.geometry().x() + s.geometry().width()) * float(s.devicePixelRatio() or 1.0))) ** 2
                    + max(0.0, max(s.geometry().y() * float(s.devicePixelRatio() or 1.0) - py, py - (s.geometry().y() + s.geometry().height()) * float(s.devicePixelRatio() or 1.0))) ** 2
                ),
            )
            g = best_scr.geometry()
            dpr = float(best_scr.devicePixelRatio() or 1.0)
            lx = g.x() + (px - g.x() * dpr) / dpr
            ly = g.y() + (py - g.y() * dpr) / dpr
            return int(round(lx)), int(round(ly)), dpr
    except Exception:
        pass
    return int(px), int(py), 1.0


def get_foreground_window_info() -> Dict[str, Any]:
    u32 = _user32()
    hwnd = u32.GetForegroundWindow()
    title = ""
    rect_info = None
    if hwnd:
        buf = ctypes.create_unicode_buffer(512)
        u32.GetWindowTextW(hwnd, buf, 512)
        title = buf.value or ""
        rect = wintypes.RECT()
        if u32.GetWindowRect(hwnd, ctypes.byref(rect)):
            rect_info = {
                "left": int(rect.left),
                "top": int(rect.top),
                "right": int(rect.right),
                "bottom": int(rect.bottom),
                "width": int(rect.right - rect.left),
                "height": int(rect.bottom - rect.top),
            }
    return {
        "hwnd": int(hwnd) if hwnd else 0,
        "title": title,
        "sensitive": bool(SENSITIVE_WINDOW_RE.search(title)),
        "rect": rect_info,
    }


def list_visible_windows(limit: int = 20) -> List[Dict[str, Any]]:
    """Lists ordinary visible top-level windows, excluding Adeet AI overlays and sensitive windows."""
    u32 = _user32()
    windows: List[Dict[str, Any]] = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: int, _lp: int) -> bool:
        if not u32.IsWindowVisible(hwnd):
            return True
        length = u32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(min(length + 1, 256))
        u32.GetWindowTextW(hwnd, buf, len(buf))
        title = (buf.value or "").strip()
        if not title or SENSITIVE_WINDOW_RE.search(title):
            return True
        if title in {
            "AdeetAI_VirtualCursor",
            "AdeetAI_TargetHighlight",
            "AdeetAI_StatusHUD",
            "AdeetAI_NumberBadges",
            "AdeetAI_PenTrail",
            "Adeet AI Control Bar",
            "Adeet Bar",
        }:
            return True
        rect = wintypes.RECT()
        rect_dict = None
        if u32.GetWindowRect(hwnd, ctypes.byref(rect)):
            w = int(rect.right - rect.left)
            h = int(rect.bottom - rect.top)
            if w <= 10 or h <= 10:
                return True
            rect_dict = {
                "left": int(rect.left),
                "top": int(rect.top),
                "right": int(rect.right),
                "bottom": int(rect.bottom),
                "width": w,
                "height": h,
            }
        windows.append({"hwnd": int(hwnd), "title": title, "rect": rect_dict})
        return len(windows) < limit

    u32.EnumWindows(EnumProc(_cb), 0)
    return windows


def _send_vk(vk_code: int, keyup: bool = False) -> bool:
    extra = ctypes.c_ulong(0)
    flags = KEYEVENTF_KEYUP if keyup else 0
    inp = _INPUT(type=INPUT_KEYBOARD)
    inp.union.ki = _KEYBDINPUT(
        wVk=vk_code,
        wScan=0,
        dwFlags=flags,
        time=0,
        dwExtraInfo=ctypes.pointer(extra),
    )
    return bool(_user32().SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)))


# ─── PyQt6 Independent Virtual Cursor + Target Highlight Overlays ─────────────
class DesktopPointerOverlayManager:
    """
    Manages two dedicated, click-through PyQt6 topmost overlays:
    1) `_PointerOverlayWidget` (branded Adeet AI virtual mouse pointer at independent X/Y),
    2) `_TargetHighlightWidget` (visual outline + annotation tooltip for pointed/explained targets).
    Never reads or modifies the physical mouse cursor.
    """

    def __init__(self) -> None:
        self._widget: Any = None
        self._highlight_widget: Any = None
        self._hud_widget: Any = None
        self._numbers_widget: Any = None
        self._trail_widget: Any = None
        self._signal_bridge: Any = None

    def attach_qt_app(self, qt_app: Any) -> bool:
        if self._widget is not None:
            return True
        try:
            from PyQt6.QtCore import Qt, QObject, QTimer, pyqtSignal, QPointF, QRectF, QVariantAnimation, QEasingCurve
            from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QGuiApplication
            from PyQt6.QtSvg import QSvgRenderer
            from PyQt6.QtWidgets import QWidget

            class _SignalBridge(QObject):
                updated = pyqtSignal(int, int, str, str, bool, bool)
                smooth_moved = pyqtSignal(int, int, str, str, int, bool)
                highlight_updated = pyqtSignal(int, int, int, int, str, str, bool)
                hud_updated = pyqtSignal(str, str, bool)
                numbers_updated = pyqtSignal(list, bool)
                trail_updated = pyqtSignal(list, bool)

            class _NumberedBadgesOverlayWidget(QWidget):
                """Draws click-through numbered UI control badges across the virtual screen (20s TTL)."""

                def __init__(self) -> None:
                    super().__init__(None)
                    self.setWindowTitle("AdeetAI_NumberBadges")
                    self.setWindowFlags(
                        Qt.WindowType.FramelessWindowHint
                        | Qt.WindowType.WindowStaysOnTopHint
                        | Qt.WindowType.Tool
                        | Qt.WindowType.WindowTransparentForInput
                    )
                    self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                    self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                    self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
                    self._items: List[Dict[str, Any]] = []
                    self._ttl_timer = QTimer(self)
                    self._ttl_timer.setSingleShot(True)
                    self._ttl_timer.timeout.connect(self.hide)
                    self.hide()

                def on_numbers(self, items: list, visible: bool) -> None:
                    self._ttl_timer.stop()
                    if not visible or not items:
                        self._items = []
                        self.hide()
                        return
                    self._items = list(items)
                    vx, vy, vw, vh = get_virtual_bounds()
                    lx1, ly1, _ = _physical_to_qt_logical(vx, vy, QGuiApplication)
                    lx2, ly2, _ = _physical_to_qt_logical(vx + vw, vy + vh, QGuiApplication)
                    self.setGeometry(lx1, ly1, max(300, lx2 - lx1), max(200, ly2 - ly1))
                    if not self.isVisible():
                        self.show()
                        _enforce_win32_click_through(self)
                    self.raise_()
                    self.update()
                    self._ttl_timer.start(20000)

                def paintEvent(self, event: Any) -> None:  # noqa: N802
                    if not self._items:
                        return
                    p = QPainter(self)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    ox = self.geometry().left()
                    oy = self.geometry().top()
                    f = QFont("Segoe UI", 9)
                    f.setBold(True)
                    p.setFont(f)
                    for it in self._items[:48]:
                        num = str(it.get("number") or "")
                        rect = it.get("rect") or {}
                        px, py, _ = _physical_to_qt_logical(int(it.get("x") or 0), int(it.get("y") or 0), QGuiApplication)
                        px -= ox
                        py -= oy
                        if rect.get("left") is not None and rect.get("top") is not None:
                            rl = int(rect["left"])
                            rt = int(rect["top"])
                            rw = int(rect.get("width") or 24)
                            rh = int(rect.get("height") or 24)
                            bx1, by1, _ = _physical_to_qt_logical(rl, rt, QGuiApplication)
                            bx2, by2, _ = _physical_to_qt_logical(rl + rw, rt + rh, QGuiApplication)
                            bx = bx1 - ox
                            by = by1 - oy
                            bw = max(16, bx2 - bx1)
                            bh = max(16, by2 - by1)
                            p.setPen(QPen(QColor("#d4694a"), 2.0))
                            p.setBrush(QColor(212, 105, 74, 26))
                            p.drawRoundedRect(bx, by, bw, bh, 10, 10)
                            px = max(10, min(self.width() - 28, bx - 6 if bx > 20 else bx + 4))
                            py = max(10, min(self.height() - 24, by - 10 if by > 20 else by + 4))
                        badge_r = 12.0
                        p.setBrush(QColor("#231d19"))
                        p.setPen(QPen(QColor("#d4694a"), 2.0))
                        p.drawEllipse(QPointF(float(px), float(py)), badge_r, badge_r)
                        p.setPen(QColor("#fdf8f1"))
                        p.drawText(int(px - 10), int(py - 8), 20, 16, Qt.AlignmentFlag.AlignCenter, num)
                    p.end()

            class _StatusHudWidget(QWidget):
                """Floating top-center Adeet AI JARVIS status pill (inspired by desktop assistant HUD)."""
                def __init__(self) -> None:
                    super().__init__(None)
                    self.setWindowTitle("AdeetAI_StatusHUD")
                    self.setWindowFlags(
                        Qt.WindowType.FramelessWindowHint
                        | Qt.WindowType.WindowStaysOnTopHint
                        | Qt.WindowType.Tool
                        | Qt.WindowType.WindowTransparentForInput
                    )
                    self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                    self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                    self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
                    self._title = "Adeet AI Ready"
                    self._detail = ""
                    self.resize(390, 42)
                    self.hide()

                def on_hud(self, title: str, detail: str, visible: bool) -> None:
                    # Adeet Bar is now the unified top-center HUD; keep legacy HUD hidden to prevent overlap.
                    self.hide()
                    return

                def paintEvent(self, event: Any) -> None:  # noqa: N802
                    p = QPainter(self)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    pill = QPainterPath()
                    pill.addRoundedRect(2.0, 2.0, float(self.width() - 4), float(self.height() - 4), 19.0, 19.0)
                    p.fillPath(pill, QColor(12, 14, 20, 240))
                    p.setPen(QPen(QColor("#10a37f"), 1.5))
                    p.drawPath(pill)
                    p.setBrush(QColor("#10a37f"))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawEllipse(QPointF(18.0, 21.0), 4.5, 4.5)
                    p.setPen(QColor("#f4f4f5"))
                    f = QFont("Segoe UI", 9)
                    f.setBold(True)
                    p.setFont(f)
                    txt = f"ADEET AI · {self._title}" + (f"  |  {self._detail}" if self._detail else "")
                    p.drawText(30, 25, txt[:62])
                    p.end()

            class _TargetHighlightWidget(QWidget):
                def __init__(self) -> None:
                    super().__init__(None)
                    self.setWindowTitle("AdeetAI_TargetHighlight")
                    self.setWindowFlags(
                        Qt.WindowType.FramelessWindowHint
                        | Qt.WindowType.WindowStaysOnTopHint
                        | Qt.WindowType.Tool
                        | Qt.WindowType.WindowTransparentForInput
                    )
                    self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                    self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                    self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
                    self._label = ""
                    self._tooltip = ""
                    self._box_w = 120
                    self._box_h = 40
                    self.hide()

                def on_highlight(self, x: int, y: int, w: int, h: int, label: str, tooltip: str, visible: bool) -> None:
                    if not visible or w <= 0 or h <= 0:
                        self.hide()
                        return
                    lx1, ly1, _ = _physical_to_qt_logical(x, y, QGuiApplication)
                    lx2, ly2, _ = _physical_to_qt_logical(x + w, y + h, QGuiApplication)
                    lx = lx1 - 6
                    ly = ly1 - 6
                    lw = max(24, lx2 - lx1) + 12
                    lh = max(20, ly2 - ly1) + 12
                    self._label = (label or "Target")[:36]
                    self._tooltip = (tooltip or "")[:110]
                    self._box_w = lw
                    self._box_h = lh
                    extra_w = max(lw, 290) if self._tooltip or self._label else lw
                    extra_h = lh + (62 if self._tooltip else 34)
                    self.resize(extra_w, extra_h)
                    self.move(lx, ly)
                    if not self.isVisible():
                        self.show()
                        _enforce_win32_click_through(self)
                    self.raise_()
                    self.update()

                def paintEvent(self, event: Any) -> None:  # noqa: N802
                    p = QPainter(self)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    # Matches adeet-overlay-v2.html .box + .tag visual system (terracotta #d4694a + warm ink #231d19)
                    outline_rect = QPainterPath()
                    outline_rect.addRoundedRect(4.0, 4.0, max(12.0, self._box_w - 8.0), max(12.0, self._box_h - 8.0), 10.0, 10.0)
                    p.fillPath(outline_rect, QColor(212, 105, 74, 26))
                    p.setPen(QPen(QColor("#d4694a"), 2.0))
                    p.drawPath(outline_rect)

                    tip_y = float(self._box_h + 4)
                    f = QFont("Segoe UI", 9)
                    f.setBold(True)
                    p.setFont(f)
                    head_txt = self._label or "Target"
                    fm = p.fontMetrics()
                    req_w = max(fm.horizontalAdvance(head_txt) + 28, (fm.horizontalAdvance(self._tooltip[:52]) + 28) if self._tooltip else 0, 110)
                    badge_h = 46.0 if self._tooltip else 26.0
                    badge_w = min(float(self.width() - 6), float(req_w))
                    pill = QPainterPath()
                    pill.addRoundedRect(4.0, tip_y, badge_w, badge_h, 13.0, 13.0)
                    p.fillPath(pill, QColor("#231d19"))
                    p.setPen(QPen(QColor("#d4694a"), 1.2))
                    p.drawPath(pill)

                    p.setPen(QColor("#fdf8f1"))
                    p.drawText(14, int(tip_y + 17), head_txt[:40])
                    if self._tooltip:
                        f2 = QFont("Segoe UI", 8)
                        p.setFont(f2)
                        p.setPen(QColor("#d6c7b8"))
                        p.drawText(14, int(tip_y + 36), self._tooltip[:52])
                    p.end()

            class _PenTrailOverlayWidget(QWidget):
                """Draws click-through pen trails across multiple displays during Cursor Drawing state."""

                def __init__(self) -> None:
                    super().__init__(None)
                    self.setWindowTitle("AdeetAI_PenTrail")
                    self.setWindowFlags(
                        Qt.WindowType.FramelessWindowHint
                        | Qt.WindowType.WindowStaysOnTopHint
                        | Qt.WindowType.Tool
                        | Qt.WindowType.WindowTransparentForInput
                    )
                    self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                    self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                    self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
                    self._points: List[Tuple[int, int]] = []
                    self.hide()

                def on_trail(self, pts: list, visible: bool) -> None:
                    if not visible or len(pts or []) < 2:
                        self._points = []
                        self.hide()
                        return
                    self._points = [(int(p[0]), int(p[1])) for p in pts[-64:]]
                    vx, vy, vw, vh = get_virtual_bounds()
                    lx1, ly1, dpr = _physical_to_qt_logical(vx, vy, QGuiApplication)
                    lx2, ly2, _ = _physical_to_qt_logical(vx + vw, vy + vh, QGuiApplication)
                    self.setGeometry(lx1, ly1, max(300, lx2 - lx1), max(200, ly2 - ly1))
                    if not self.isVisible():
                        self.show()
                        _enforce_win32_click_through(self)
                    self.raise_()
                    self.update()

                def paintEvent(self, event: Any) -> None:  # noqa: N802
                    if len(self._points) < 2:
                        return
                    p = QPainter(self)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    ox = self.geometry().left()
                    oy = self.geometry().top()
                    path = QPainterPath()
                    for idx, (px, py) in enumerate(self._points):
                        lx, ly, _ = _physical_to_qt_logical(px, py, QGuiApplication)
                        pt = QPointF(float(lx - ox), float(ly - oy))
                        if idx == 0:
                            path.moveTo(pt)
                        else:
                            path.lineTo(pt)
                    pen = QPen(QColor("#d4694a"), 4.0)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                    p.setPen(pen)
                    p.drawPath(path)
                    p.end()

            class _PointerOverlayWidget(QWidget):
                """Phase 4 Adeet AI SVG Cursor with exact (5, 3) viewBox hotspot and state animations."""
                PAD_X = 48
                PAD_Y = 48
                SCALE = 2.0  # Renders 32x32 viewBox at 64x64 matching supplied SVG width/height
                HOTSPOT_X = 5.0 * SCALE  # 10.0 px inside SVG rect
                HOTSPOT_Y = 3.0 * SCALE  # 6.0 px inside SVG rect

                def __init__(self) -> None:
                    super().__init__(None)
                    self.setWindowTitle("AdeetAI_VirtualCursor")
                    self.setWindowFlags(
                        Qt.WindowType.FramelessWindowHint
                        | Qt.WindowType.WindowStaysOnTopHint
                        | Qt.WindowType.Tool
                        | Qt.WindowType.WindowTransparentForInput
                    )
                    self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                    self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                    self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
                    self.resize(296, 164)
                    self._state = "idle"
                    self._label = "Adeet"
                    self._pulse = 0.0
                    self._phase = 0.0
                    self._phys_x = 320.0
                    self._phys_y = 220.0
                    self._trail_pts: List[Tuple[int, int]] = []

                    idle_svg = _resolve_agent_svg_path("adeet-cursor.svg")
                    tag_svg = _resolve_agent_svg_path("adeet-cursor-with-tag.svg")
                    self._svg_idle = QSvgRenderer(idle_svg) if idle_svg else None
                    self._svg_tag = QSvgRenderer(tag_svg) if tag_svg else None

                    self._anim_timer = QTimer(self)
                    self._anim_timer.setInterval(33)
                    self._anim_timer.timeout.connect(self._tick_anim)

                    self._move_anim = QVariantAnimation(self)
                    self._move_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                    self._move_anim.valueChanged.connect(self._on_anim_step)
                    self.hide()

                def _normalize_visual_state(self, raw_state: str) -> str:
                    s = str(raw_state or "idle").strip().lower()
                    if s in ("idle", "ready", "enabled"):
                        return "idle"
                    if s in ("thinking", "waiting", "wait"):
                        return "thinking"
                    if s in ("clicking", "click"):
                        return "clicking"
                    if s in ("drawing", "draw"):
                        return "drawing"
                    if s in ("working", "running", "moving", "pointing", "highlighting", "explaining", "typing", "scrolling"):
                        return "working"
                    return "idle"

                def _tick_anim(self) -> None:
                    self._phase = (self._phase + 0.055) % 1.0
                    if self._pulse > 0.0:
                        self._pulse = max(0.0, self._pulse - 0.065)
                    if self._state not in ("thinking", "clicking", "drawing") and self._pulse <= 0.0:
                        self._anim_timer.stop()
                    self.update()

                def _on_anim_step(self, val: Any) -> None:
                    try:
                        x, y = val.x(), val.y()
                        self._phys_x, self._phys_y = float(x), float(y)
                        self._move_hotspot_to(int(round(x)), int(round(y)))
                        if self._state == "drawing":
                            self._trail_pts.append((int(round(x)), int(round(y))))
                            if len(self._trail_pts) > 48:
                                self._trail_pts = self._trail_pts[-48:]
                        self.update()
                    except Exception:
                        pass

                def _move_hotspot_to(self, px: int, py: int) -> None:
                    lx, ly, _dpr = _physical_to_qt_logical(px, py, QGuiApplication)
                    tip_off_x = int(round(self.PAD_X + self.HOTSPOT_X))  # 58
                    tip_off_y = int(round(self.PAD_Y + self.HOTSPOT_Y))  # 54
                    self.move(lx - tip_off_x, ly - tip_off_y)

                def on_state_update(self, x: int, y: int, state: str, label: str, visible: bool, pulse: bool) -> None:
                    self._state = self._normalize_visual_state(state)
                    self._label = (label or "Adeet")[:28]
                    self._phys_x, self._phys_y = float(x), float(y)
                    if pulse or self._state == "clicking":
                        self._pulse = 1.0
                    if self._state in ("thinking", "clicking", "drawing") or self._pulse > 0.0:
                        if not self._anim_timer.isActive():
                            self._anim_timer.start()
                    if self._state != "drawing":
                        self._trail_pts = []
                    if visible:
                        self._move_hotspot_to(x, y)
                        if not self.isVisible():
                            self.show()
                            _enforce_win32_click_through(self)
                        self.raise_()
                        self.update()
                    else:
                        self._anim_timer.stop()
                        self._move_anim.stop()
                        self.hide()

                def on_smooth_move(self, x: int, y: int, state: str, label: str, duration_ms: int, visible: bool) -> None:
                    self._state = self._normalize_visual_state(state or self._state)
                    if label:
                        self._label = label[:28]
                    if not visible:
                        self._move_anim.stop()
                        self.hide()
                        return
                    if not self.isVisible():
                        self._move_hotspot_to(int(round(self._phys_x)), int(round(self._phys_y)))
                        self.show()
                        _enforce_win32_click_through(self)
                    self.raise_()
                    if self._state in ("thinking", "clicking", "drawing"):
                        if not self._anim_timer.isActive():
                            self._anim_timer.start()
                    reduced = _system_prefers_reduced_motion() or int(duration_ms) <= 0
                    if reduced:
                        self._move_anim.stop()
                        self._phys_x, self._phys_y = float(x), float(y)
                        self._move_hotspot_to(x, y)
                        self.update()
                        return
                    from PyQt6.QtCore import QPointF as _QPF
                    self._move_anim.stop()
                    self._move_anim.setDuration(max(600, min(800, int(duration_ms))))
                    self._move_anim.setStartValue(_QPF(self._phys_x, self._phys_y))
                    self._move_anim.setEndValue(_QPF(float(x), float(y)))
                    self._move_anim.start()

                def paintEvent(self, event: Any) -> None:  # noqa: N802
                    p = QPainter(self)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    tip_x = float(self.PAD_X + self.HOTSPOT_X)
                    tip_y = float(self.PAD_Y + self.HOTSPOT_Y)

                    # Thinking state: pulsing ring centered on (5, 3) hotspot (matches adeet-cursor-states.svg)
                    if self._state == "thinking":
                        t = self._phase
                        r = 6.0 + t * 16.0
                        c = QColor("#d4694a")
                        c.setAlphaF(max(0.05, (1.0 - t) * 0.6))
                        p.setPen(QPen(c, 3.0))
                        p.setBrush(Qt.BrushStyle.NoBrush)
                        p.drawEllipse(QPointF(tip_x, tip_y), r, r)

                    # Clicking state: expanding ripple centered precisely on (5, 3) hotspot
                    if self._state == "clicking" or self._pulse > 0.01:
                        t = (1.0 - self._pulse) if self._pulse > 0.01 else self._phase
                        r = 4.0 + t * 26.0
                        c = QColor("#d4694a")
                        c.setAlphaF(max(0.04, (1.0 - t) * 0.45))
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(c)
                        p.drawEllipse(QPointF(tip_x, tip_y), r, r)

                    # Drawing state: curved trailing pen stroke behind tip inside cursor canvas
                    if self._state == "drawing":
                        pen = QPen(QColor("#d4694a"), 3.6)
                        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                        p.setPen(pen)
                        p.setBrush(Qt.BrushStyle.NoBrush)
                        trail = QPainterPath()
                        trail.moveTo(tip_x - 36.0, tip_y + 24.0)
                        trail.cubicTo(tip_x - 24.0, tip_y + 2.0, tip_x - 14.0, tip_y + 28.0, tip_x, tip_y)
                        p.drawPath(trail)

                    # Render supplied SVG artwork verbatim (working uses adeet-cursor-with-tag.svg for 'Adeet', or dynamic matching tag pill)
                    custom_tag = (
                        self._label
                        and self._label.strip().lower() not in ("adeet", "idle", "thinking", "clicking", "drawing", "working", "ready", "enabled")
                    )
                    use_svg_tag = (self._state == "working") and not custom_tag
                    renderer = self._svg_tag if (use_svg_tag and self._svg_tag and self._svg_tag.isValid()) else self._svg_idle
                    svg_w = 190.0 if (renderer is self._svg_tag) else 64.0
                    svg_h = 64.0
                    if self._state == "clicking":
                        p.save()
                        p.translate(tip_x, tip_y)
                        p.scale(0.92, 0.92)
                        p.translate(-tip_x, -tip_y)
                    if renderer is not None and renderer.isValid():
                        renderer.render(p, QRectF(float(self.PAD_X), float(self.PAD_Y), svg_w, svg_h))
                    if self._state == "clicking":
                        p.restore()
                    if custom_tag and (self._state == "working" or self._label):
                        tag_txt = self._label.strip()[:22]
                        tf = QFont("Segoe UI", 9)
                        tf.setBold(True)
                        p.setFont(tf)
                        tw = max(72, p.fontMetrics().horizontalAdvance(tag_txt) + 22)
                        pill = QPainterPath()
                        tx = float(self.PAD_X + 44)
                        ty = float(self.PAD_Y + 34)
                        pill.addRoundedRect(tx, ty, float(tw), 28.0, 14.0, 14.0)
                        p.fillPath(pill, QColor("#231d19"))
                        p.setPen(QColor("#fdf8f1"))
                        p.drawText(QRectF(tx, ty, float(tw), 28.0), Qt.AlignmentFlag.AlignCenter, tag_txt)
                    p.end()

            bridge = _SignalBridge(qt_app)
            widget = _PointerOverlayWidget()
            hl_widget = _TargetHighlightWidget()
            hud_widget = _StatusHudWidget()
            num_widget = _NumberedBadgesOverlayWidget()
            trail_widget = _PenTrailOverlayWidget()
            bridge.updated.connect(widget.on_state_update)
            bridge.smooth_moved.connect(widget.on_smooth_move)
            bridge.highlight_updated.connect(hl_widget.on_highlight)
            bridge.hud_updated.connect(hud_widget.on_hud)
            bridge.numbers_updated.connect(num_widget.on_numbers)
            bridge.trail_updated.connect(trail_widget.on_trail)
            self._signal_bridge = bridge
            self._widget = widget
            self._highlight_widget = hl_widget
            self._hud_widget = hud_widget
            self._numbers_widget = num_widget
            self._trail_widget = trail_widget
            return True
        except Exception as exc:
            print(f"[DesktopPointerOverlay Init]: {exc}")
            return False

    def smooth_move(self, x: int, y: int, state: str = "idle", label: str = "Adeet", duration_ms: int = 680, visible: bool = True) -> None:
        if self._signal_bridge is not None:
            try:
                self._signal_bridge.smooth_moved.emit(int(x), int(y), str(state), str(label), int(duration_ms), bool(visible))
            except Exception:
                pass

    def update_trail(self, points: Optional[List[Tuple[int, int]]] = None, visible: bool = False) -> None:
        if self._signal_bridge is not None:
            try:
                self._signal_bridge.trail_updated.emit(list(points or []), bool(visible and points))
            except Exception:
                pass

    def update(self, x: int, y: int, state: str, label: str, visible: bool, pulse: bool = False) -> None:
        if self._signal_bridge is not None:
            try:
                self._signal_bridge.updated.emit(int(x), int(y), str(state), str(label), bool(visible), bool(pulse))
            except Exception:
                pass

    def update_highlight(self, rect: Optional[Dict[str, Any]], label: str = "", tooltip: str = "", visible: bool = False) -> None:
        if self._signal_bridge is not None:
            try:
                r = rect or {}
                self._signal_bridge.highlight_updated.emit(
                    int(r.get("left", 0)),
                    int(r.get("top", 0)),
                    int(r.get("width", 0)),
                    int(r.get("height", 0)),
                    str(label),
                    str(tooltip),
                    bool(visible and rect),
                )
            except Exception:
                pass

    def update_hud(self, title: str = "", detail: str = "", visible: bool = False) -> None:
        if self._signal_bridge is not None:
            try:
                self._signal_bridge.hud_updated.emit(str(title), str(detail), bool(visible))
            except Exception:
                pass

    def update_numbers(self, controls: Optional[List[Dict[str, Any]]] = None, visible: bool = False) -> None:
        if self._signal_bridge is not None:
            try:
                self._signal_bridge.numbers_updated.emit(list(controls or []), bool(visible and controls))
            except Exception:
                pass

    def close_all(self) -> None:
        """Closes and detaches all overlay top-level widgets so Qt exits cleanly."""
        for attr in ("_widget", "_highlight_widget", "_hud_widget", "_numbers_widget", "_trail_widget"):
            w = getattr(self, attr, None)
            if w is not None:
                try:
                    w.hide()
                    w.close()
                    w.deleteLater()
                except Exception:
                    pass
                setattr(self, attr, None)
        self._signal_bridge = None


# ─── Shared Independent Virtual Cursor & Desktop Automation Service ───────────
class DesktopAutomationService:
    """
    Single authoritative virtual AI cursor and desktop interaction service shared across
    Chat Mode and Agent Mode:
    - Independent virtual coordinates (x, y) completely separate from physical cursor,
    - Explicit opt-in (`enabled=False` on fresh boot), Show/Hide cursor (`cursor_visible`),
      and Highlight-Only / Explain modes,
    - Authoritative `control_state`: disabled | enabled | running | paused | stopping | stopped | error,
    - Cross-mode mutual exclusion (`active_mode`: chat | agent | None),
    - Pause / Resume / Stop, consequential confirmation gate, & sensitive credential protection.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        vx, vy, vw, vh = get_virtual_bounds()
        self.enabled: bool = False
        self.cursor_visible: bool = False
        self.highlight_only: bool = False
        self.running: bool = False
        self.paused: bool = False
        self.stopping: bool = False
        self.stopped: bool = False
        self.control_state: str = "disabled"
        self.active_mode: Optional[str] = None
        self.status_label: str = "Disabled"
        self.cursor_visual_state: str = "idle"
        self.x: int = vx + vw // 2
        self.y: int = vy + vh // 2
        self.overlay_visible: bool = False
        self.trail_points: List[Tuple[int, int]] = []
        self.highlight_rect: Optional[Dict[str, Any]] = None
        self.highlight_label: str = ""
        self.highlight_tooltip: str = ""
        self.last_target: Optional[Dict[str, Any]] = None
        self.last_error: Optional[str] = None
        self.recent_steps: List[Dict[str, Any]] = []

        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()

        self._confirm_lock = threading.Lock()
        self._pending_confirmation: Optional[Dict[str, Any]] = None
        self._confirm_event = threading.Event()
        self._confirm_approved: bool = False

        self.overlay = DesktopPointerOverlayManager()
        self._listeners: List[Callable[[Dict[str, Any]], None]] = []

    def add_listener(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            if cb in self._listeners:
                self._listeners.remove(cb)

    def _emit_state(self, pulse: bool = False) -> None:
        snap = self.get_state()
        self.overlay.update(
            snap["x"],
            snap["y"],
            snap.get("cursor_visual_state") or snap["status_label"],
            snap["status_label"],
            snap["overlay_visible"],
            pulse=pulse,
        )
        self.overlay.update_highlight(
            snap["highlight_rect"],
            label=snap["highlight_label"],
            tooltip=snap["highlight_tooltip"],
            visible=bool(snap["overlay_visible"] and snap["highlight_rect"]),
        )
        hud_vis = bool(snap["enabled"] and not snap["stopped"] and (snap["running"] or snap["paused"] or snap["highlight_rect"]))
        self.overlay.update_hud(
            title=snap["status_label"],
            detail=snap["highlight_label"] or snap["last_target_name"],
            visible=hud_vis,
        )
        with self._lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(snap)
            except Exception:
                pass

    def get_state(self) -> Dict[str, Any]:
        with self._lock:
            vis = bool(self.enabled and self.cursor_visible and not self.stopped)
            return {
                "enabled": self.enabled,
                "cursor_visible": self.cursor_visible,
                "cursor_visual_state": self.cursor_visual_state,
                "hotspot": {"x": 5, "y": 3, "viewBox": "0 0 32 32"},
                "asset": "adeet-cursor-with-tag.svg" if self.cursor_visual_state == "working" else "adeet-cursor.svg",
                "highlight_only": self.highlight_only,
                "running": self.running,
                "paused": self.paused,
                "stopping": self.stopping,
                "stopped": self.stopped,
                "control_state": self.control_state,
                "active_mode": self.active_mode,
                "status_label": self.status_label,
                "x": self.x,
                "y": self.y,
                "overlay_visible": vis,
                "highlight_rect": dict(self.highlight_rect) if self.highlight_rect else None,
                "highlight_label": self.highlight_label,
                "highlight_tooltip": self.highlight_tooltip,
                "last_target_name": (self.last_target or {}).get("name") or (self.last_target or {}).get("control_type") or "",
                "pending_confirmation": dict(self._pending_confirmation) if self._pending_confirmation else None,
                "recent_steps": list(self.recent_steps[-15:]),
                "last_error": self.last_error,
            }

    def set_enabled(self, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            self.enabled = bool(enabled)
            self.last_error = None
            if not self.enabled:
                self.stop()
                self.cursor_visible = False
                self.highlight_only = False
                self.control_state = "disabled"
                self.status_label = "Disabled"
                self.overlay_visible = False
                self.highlight_rect = None
                self.highlight_label = ""
                self.highlight_tooltip = ""
                self.last_target = None
            else:
                vx, vy, vw, vh = get_virtual_bounds()
                if not self.x and not self.y:
                    self.x, self.y = vx + vw // 2, vy + vh // 2
                self.cursor_visible = True
                self.stopped = False
                self.stopping = False
                self._stop_event.clear()
                self._pause_event.set()
                self.paused = False
                self.control_state = "enabled"
                self.status_label = "Ready"
                self.overlay_visible = True
        self._emit_state()
        return self.get_state()

    def set_cursor_visible(self, visible: bool) -> Dict[str, Any]:
        with self._lock:
            self.cursor_visible = bool(visible)
            self.overlay_visible = bool(self.enabled and self.cursor_visible and not self.stopped)
        self._emit_state()
        return self.get_state()

    def set_cursor_visual_state(
        self,
        state: str = "idle",
        label: Optional[str] = None,
        visible: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Phase 4 cursor state transition (`idle`, `thinking`, `clicking`, `drawing`, `working`)."""
        clean = str(state or "idle").strip().lower()
        if clean not in {"idle", "thinking", "clicking", "drawing", "working"}:
            clean = "idle"
        with self._lock:
            if visible is not None:
                self.cursor_visible = bool(visible)
            if self.cursor_visible and not self.enabled:
                self.enabled = True
                self.stopped = False
                self.control_state = "enabled"
            self.stopped = False
            self.cursor_visual_state = clean
            if label:
                self.status_label = str(label)[:32]
            else:
                self.status_label = clean.capitalize()
            if clean != "drawing":
                self.trail_points = []
            self.overlay_visible = bool(self.enabled and self.cursor_visible and not self.stopped)
        if clean != "drawing":
            self.overlay.update_trail([], False)
        self._emit_state(pulse=(clean == "clicking"))
        return self.get_state()

    def move_cursor_smooth(
        self,
        x: int,
        y: int,
        state: Optional[str] = None,
        label: Optional[str] = None,
        duration_ms: int = 680,
    ) -> Dict[str, Any]:
        """Moves the SVG cursor smoothly (600-800ms OutCubic) landing hotspot (5, 3) on (x, y)."""
        cx, cy = clamp_coords(int(x), int(y))
        with self._lock:
            if not self.enabled:
                self.enabled = True
                self.control_state = "enabled"
            self.stopped = False
            if state:
                st_clean = str(state).strip().lower()
                if st_clean in {"idle", "thinking", "clicking", "drawing", "working"}:
                    self.cursor_visual_state = st_clean
            if label:
                self.status_label = str(label)[:32]
            self.x, self.y = cx, cy
            if self.cursor_visual_state == "drawing":
                self.trail_points.append((cx, cy))
                if len(self.trail_points) > 48:
                    self.trail_points = self.trail_points[-48:]
            else:
                self.trail_points = []
            self.overlay_visible = bool(self.enabled and self.cursor_visible and not self.stopped)
            vis = self.overlay_visible
            cur_st = self.cursor_visual_state
            cur_lbl = self.status_label
            pts = list(self.trail_points)
        if cur_st == "drawing" and len(pts) >= 2 and vis:
            self.overlay.update_trail(pts, True)
        else:
            self.overlay.update_trail([], False)
        self.overlay.smooth_move(cx, cy, cur_st, cur_lbl, max(600, min(800, int(duration_ms))), vis)
        return self.get_state()

    def overlay_draw(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Phase 4 overlay:draw handler (cursor_only, highlight, pen_trail)."""
        data = payload or {}
        raw_kind = str(data.get("kind") or "").strip().lower()
        if not raw_kind:
            if data.get("points") or data.get("trail"):
                raw_kind = "pen_trail"
            elif data.get("rect"):
                raw_kind = "highlight"
            else:
                raw_kind = "cursor_only"
        kind = raw_kind
        if kind == "clear":
            return self.overlay_clear()
        if kind == "pen_trail":
            raw_pts = data.get("points") or data.get("trail") or []
            pts = []
            for p in raw_pts:
                if isinstance(p, (list, tuple)) and len(p) >= 2:
                    pts.append((int(p[0]), int(p[1])))
                elif isinstance(p, dict) and "x" in p and "y" in p:
                    pts.append((int(p["x"]), int(p["y"])))
            with self._lock:
                self.trail_points = pts[-48:]
                self.cursor_visual_state = "drawing"
                if not self.enabled:
                    self.enabled = True
                    self.control_state = "enabled"
                self.stopped = False
                self.overlay_visible = bool(self.cursor_visible)
            self.overlay.update_trail(self.trail_points, bool(self.trail_points))
            if self.trail_points:
                lx, ly = self.trail_points[-1]
                self.move_cursor_smooth(lx, ly, state="drawing", label=str(data.get("label") or "Drawing"))
            return self.get_state()
        if kind == "highlight":
            rect = data.get("rect") or {}
            if rect:
                with self._lock:
                    if not self.enabled:
                        self.enabled = True
                        self.control_state = "enabled"
                    self.stopped = False
                    self.overlay_visible = bool(self.cursor_visible)
                    self.highlight_rect = {
                        "left": int(rect.get("left", 0)),
                        "top": int(rect.get("top", 0)),
                        "width": int(rect.get("width", 80)),
                        "height": int(rect.get("height", 36)),
                    }
                    self.highlight_label = str(data.get("label") or "Target")[:40]
                    self.highlight_tooltip = str(data.get("tooltip") or "")[:110]
                self._emit_state()
            return self.get_state()
        return self.set_cursor_visual_state(
            str(data.get("state") or self.cursor_visual_state or "idle"),
            label=data.get("label"),
            visible=data.get("visible"),
        )

    def overlay_clear(self) -> Dict[str, Any]:
        """Phase 4 overlay:clear handler."""
        with self._lock:
            self.highlight_rect = None
            self.highlight_label = ""
            self.highlight_tooltip = ""
            self.trail_points = []
            self.cursor_visual_state = "idle"
            if self.enabled:
                self.status_label = "Ready"
        self.overlay.update_trail([], False)
        self.overlay.update_numbers([], False)
        self._emit_state()
        return self.get_state()

    def set_highlight_only(self, highlight_only: bool) -> Dict[str, Any]:
        with self._lock:
            self.highlight_only = bool(highlight_only)
            if self.highlight_only and self.enabled:
                self.status_label = "Highlight Only"
            elif self.enabled and not self.paused and not self.running:
                self.status_label = "Ready"
        self._emit_state()
        return self.get_state()

    def clear_highlight(self) -> Dict[str, Any]:
        with self._lock:
            self.highlight_rect = None
            self.highlight_label = ""
            self.highlight_tooltip = ""
        self._emit_state()
        return self.get_state()

    def shutdown(self) -> None:
        self.set_enabled(False)

    def acquire_mode_session(self, caller_mode: str) -> Tuple[bool, Optional[str]]:
        mode_clean = "agent" if str(caller_mode).lower() == "agent" else "chat"
        with self._lock:
            if not self.enabled:
                return False, "AI Virtual Cursor is disabled. Enable it first."
            if self.active_mode and self.active_mode != mode_clean and self.running:
                return (
                    False,
                    f"AI Virtual Cursor is busy in {self.active_mode.title()} mode. Wait or click Stop first.",
                )
            self.active_mode = mode_clean
            self.stopped = False
            self.stopping = False
            self._stop_event.clear()
            return True, None

    def release_mode_session(self, caller_mode: str) -> None:
        mode_clean = "agent" if str(caller_mode).lower() == "agent" else "chat"
        with self._lock:
            if self.active_mode == mode_clean:
                self.active_mode = None
                if self.enabled and not self.paused and not self.stopped and self.control_state == "running":
                    self.running = False
                    self.control_state = "enabled"
                    self.status_label = "Highlight Only" if self.highlight_only else "Ready"
                    self.overlay_visible = self.cursor_visible
        self._emit_state()

    def pause(self) -> Dict[str, Any]:
        with self._lock:
            if not self.enabled or self.paused:
                return self.get_state()
            self.paused = True
            self._pause_event.clear()
            self.control_state = "paused"
            self.status_label = "Paused"
        self._emit_state()
        return self.get_state()

    def resume(self) -> Dict[str, Any]:
        with self._lock:
            if not self.enabled:
                return self.get_state()
            self.paused = False
            self.stopped = False
            self.stopping = False
            self._stop_event.clear()
            self._pause_event.set()
            self.control_state = "running" if self.running else "enabled"
            self.status_label = "Running" if self.running else ("Highlight Only" if self.highlight_only else "Ready")
            self.overlay_visible = self.cursor_visible
        self._emit_state()
        return self.get_state()

    def stop(self) -> Dict[str, Any]:
        with self._lock:
            self.stopping = True
            self.control_state = "stopping"
            self.status_label = "Stopping"
            self._stop_event.set()
            self._pause_event.set()
        self._emit_state()

        with self._confirm_lock:
            if self._pending_confirmation:
                self._confirm_approved = False
                self._confirm_event.set()
                self._pending_confirmation = None

        with self._lock:
            self.stopping = False
            self.stopped = True
            self.running = False
            self.paused = False
            self.active_mode = None
            self.overlay_visible = False
            self.highlight_rect = None
            self.highlight_label = ""
            self.highlight_tooltip = ""
            self.control_state = "stopped" if self.enabled else "disabled"
            self.status_label = "Stopped" if self.enabled else "Disabled"
        self.overlay.update_numbers([], False)
        self._emit_state()
        return self.get_state()

    def show_numbers_overlay(self, controls: List[Dict[str, Any]]) -> None:
        self.overlay.update_numbers(controls, bool(controls))

    def clear_numbers_overlay(self) -> None:
        self.overlay.update_numbers([], False)

    def begin_session(self, caller_mode: Optional[str] = None) -> None:
        with self._lock:
            if caller_mode:
                self.active_mode = "agent" if str(caller_mode).lower() == "agent" else "chat"
            self.stopped = False
            self.stopping = False
            self.paused = False
            self.running = True
            self.control_state = "running"
            self.last_error = None
            self._stop_event.clear()
            self._pause_event.set()
            self.overlay_visible = bool(self.enabled and self.cursor_visible)

    def end_session(self, label: str = "Ready", caller_mode: Optional[str] = None) -> None:
        with self._lock:
            if caller_mode and self.active_mode:
                norm_caller = "agent" if str(caller_mode).lower() == "agent" else "chat"
                if self.active_mode != norm_caller:
                    return
            self.running = False
            self.active_mode = None
            if self.stopped or not self.enabled:
                self.control_state = "stopped" if self.enabled else "disabled"
                self.overlay_visible = False
            else:
                self.control_state = "enabled"
                self.status_label = label or "Ready"
                self.overlay_visible = bool(self.enabled and self.cursor_visible)
        self._emit_state()

    def confirm(self, confirm_id: str, approved: bool) -> Dict[str, Any]:
        with self._confirm_lock:
            if not self._pending_confirmation or self._pending_confirmation.get("id") != confirm_id:
                return {"status": "error", "error": "No matching pending confirmation."}
            self._confirm_approved = bool(approved)
            self._pending_confirmation = None
            self._confirm_event.set()
        self._emit_state()
        return {"status": "success", "approved": bool(approved), "state": self.get_state()}

    def _check_gates(self, caller_mode: Optional[str] = None) -> Optional[str]:
        with self._lock:
            if not self.enabled:
                return "AI Virtual Cursor is disabled. Enable it first."
            if self._stop_event.is_set() or self.stopping:
                return "AI Virtual Cursor stopped by user."
            if caller_mode:
                norm_caller = "agent" if str(caller_mode).lower() == "agent" else "chat"
                if self.active_mode and self.active_mode != norm_caller and self.running:
                    return f"AI Virtual Cursor is busy ({self.active_mode} mode is active)."
        while not self._pause_event.is_set():
            if self._stop_event.is_set():
                return "AI Virtual Cursor stopped by user."
            self._stop_event.wait(0.05)
        if self._stop_event.is_set():
            return "AI Virtual Cursor stopped by user."
        return None

    def _require_user_confirmation(self, action: str, detail: str, reason: str) -> Tuple[bool, Optional[str]]:
        confirm_id = str(uuid.uuid4())[:8]
        with self._confirm_lock:
            self._confirm_event.clear()
            self._confirm_approved = False
            self._pending_confirmation = {
                "id": confirm_id,
                "action": action,
                "detail": detail,
                "reason": reason,
                "created_at": time.time(),
            }
        with self._lock:
            self.status_label = "Awaiting Confirmation"
        self._emit_state()

        deadline = time.time() + 90.0
        while time.time() < deadline:
            if self._stop_event.is_set():
                with self._confirm_lock:
                    self._pending_confirmation = None
                return False, "Stopped while awaiting confirmation."
            if self._confirm_event.wait(0.15):
                approved = self._confirm_approved
                return approved, None if approved else "User denied consequential desktop action."
        with self._confirm_lock:
            self._pending_confirmation = None
        return False, "Confirmation timed out after 90 seconds."

    def _log_step(self, action: str, status_label: str, detail: str) -> None:
        with self._lock:
            self.recent_steps.append({
                "time": round(time.time(), 2),
                "mode": self.active_mode or "shared",
                "action": action,
                "status": status_label,
                "detail": detail[:120],
            })
            if len(self.recent_steps) > 20:
                self.recent_steps = self.recent_steps[-20:]

    def _animate_virtual_cursor(
        self,
        target_x: int,
        target_y: int,
        label: str = "Moving AI cursor",
        steps: int = 16,
        dry_run: bool = False,
        caller_mode: Optional[str] = None,
    ) -> Optional[str]:
        """Moves ONLY the independent AI virtual cursor overlay (self.x, self.y). Never touches physical mouse."""
        tx, ty = clamp_coords(target_x, target_y)
        sx, sy = self.x, self.y
        with self._lock:
            self.running = True
            self.control_state = "running"
            self.overlay_visible = bool(self.enabled and self.cursor_visible)
            self.status_label = label
        self._emit_state()

        n = 1 if dry_run else max(1, min(28, steps))
        for i in range(1, n + 1):
            err = self._check_gates(caller_mode=caller_mode)
            if err:
                return err
            t = i / n
            eased = 1.0 - (1.0 - t) * (1.0 - t)
            nx = int(round(sx + (tx - sx) * eased))
            ny = int(round(sy + (ty - sy) * eased))
            with self._lock:
                self.x, self.y = nx, ny
            self._emit_state()
            if not dry_run and self._stop_event.wait(0.012):
                return "AI Virtual Cursor stopped by user."
        return None

    def _resolve_target_or_last(
        self,
        target: str = "",
        hwnd: Optional[int] = None,
        window_title: Optional[str] = None,
    ) -> Dict[str, Any]:
        q = (target or "").strip()
        if q.lower() in {"", "this", "that", "it", "there", "this element", "that element", "this button", "that button", "this box"}:
            if self.last_target:
                return {"status": "success", "element": dict(self.last_target), "from_context": True}
        res = resolve_ui_target(q or "button", hwnd=hwnd, window_title=window_title)
        if res.get("status") == "success" or hwnd or window_title:
            return res
        # Search across top visible external app windows behind Adeet AI if top window lacked match
        for ext_h, _ in list_external_window_hwnds(limit=5):
            r_ext = resolve_ui_target(q or "button", hwnd=ext_h)
            if r_ext.get("status") in ("success", "ambiguous"):
                return r_ext
        return res

    def execute_action(
        self,
        action: str,
        x: Optional[int] = None,
        y: Optional[int] = None,
        target: str = "",
        tooltip: str = "",
        button: str = "left",
        text: str = "",
        keys: Optional[List[str]] = None,
        amount: int = -300,
        seconds: float = 0.5,
        app: str = "",
        url: str = "",
        path: str = "",
        title: str = "",
        content: str = "",
        recipient: str = "",
        mode: str = "tile",
        hwnd: Optional[int] = None,
        window_title: Optional[str] = None,
        require_confirm: bool = False,
        sensitive: bool = False,
        dry_run: bool = False,
        caller_mode: Optional[str] = None,
        include_image: bool = False,
    ) -> Dict[str, Any]:
        """Executes an independent virtual cursor, highlight, explain, or accessible UIA action."""
        with self._lock:
            if self.paused:
                return {
                    "status": "blocked",
                    "error": "AI Virtual Cursor is Paused. Click Resume to allow new actions.",
                }
        err = self._check_gates(caller_mode=caller_mode)
        if err:
            status_val = "busy" if "busy" in err.lower() else ("stopped" if "stopped" in err.lower() else "blocked")
            return {"status": status_val, "error": err}

        act = (action or "").strip().lower()
        if act == "right_click":
            act = "click"
            button = "right"

        win_info = get_foreground_window_info()
        if win_info["sensitive"] and act in {"type_text", "shortcut", "click", "double_click", "capture_screen", "inspect_ui", "point", "explain", "highlight"}:
            return {
                "status": "blocked",
                "error": f"Blocked on sensitive window '{win_info['title']}'. Never read or enter credentials/passwords.",
                "window": win_info,
            }

        if act == "type_text" and (sensitive or SENSITIVE_INPUT_RE.search(text or "")):
            return {
                "status": "blocked",
                "error": "Blocked entering sensitive credentials, passwords, or API keys automatically.",
            }

        # Consequential action confirmations (skip when Highlight Only prevents any real click/input)
        conseq_reason = None
        will_skip_for_hl = self.highlight_only and act in {"click", "double_click"}
        if not will_skip_for_hl:
            if require_confirm:
                conseq_reason = "Explicitly flagged for user confirmation."
            elif act == "type_text" and CONSEQUENTIAL_TEXT_RE.search(text or ""):
                conseq_reason = "Typed text matches consequential action (delete, install, purchase, send, submit, or admin)."
            elif act == "shortcut" and keys:
                combo = "+".join(str(k).lower() for k in keys)
                if combo in {"alt+f4", "ctrl+w", "shift+delete", "shift+del", "win+r"}:
                    conseq_reason = f"Shortcut '{combo}' is consequential and needs confirmation."
            elif act == "open_app" and app:
                app_low = app.strip().lower()
                if any(k in app_low for k in ADMIN_OR_CONSEQUENTIAL_APPS) or CONSEQUENTIAL_TEXT_RE.search(app_low):
                    conseq_reason = f"Opening administrative or consequential tool '{app}' needs confirmation."
            elif act == "click" and target and CONSEQUENTIAL_TEXT_RE.search(target):
                conseq_reason = f"Clicking '{target}' matches consequential action (delete, submit, send, purchase, or admin)."

        if conseq_reason:
            ok_conf, conf_err = self._require_user_confirmation(
                action=act,
                detail=f"{act} ({caller_mode or 'shared'}): target={target or app or ''}, text={text[:40] if text else ''}".strip(", "),
                reason=conseq_reason,
            )
            if not ok_conf:
                self._log_step(act, "Denied", conf_err or "User denied confirmation")
                return {"status": "denied", "error": conf_err or "Action denied by user."}

        self.begin_session(caller_mode=caller_mode)
        try:
            # 1. Pure virtual cursor movement (NEVER touches physical cursor)
            if act == "move":
                tx, ty = x, y
                if target and (tx is None or ty is None):
                    res_t = self._resolve_target_or_last(target=target, hwnd=hwnd, window_title=window_title)
                    if res_t.get("status") != "success":
                        self.end_session("Ready", caller_mode=caller_mode)
                        return res_t
                    el = res_t["element"]
                    with self._lock:
                        self.last_target = el
                    tx, ty = el["rect"]["cx"], el["rect"]["cy"]
                if tx is None or ty is None:
                    self.end_session("Ready", caller_mode=caller_mode)
                    return {"status": "error", "error": "Target or (x, y) coordinates are required for move."}
                m_err = self._animate_virtual_cursor(tx, ty, label="Moving AI cursor", dry_run=dry_run, caller_mode=caller_mode)
                if m_err:
                    return {"status": "stopped", "error": m_err}
                self._log_step("move", "Moved AI cursor", f"({self.x}, {self.y})")
                self.end_session("Ready", caller_mode=caller_mode)
                return {"status": "success", "action": "move", "x": self.x, "y": self.y, "label": "Moved AI cursor"}

            # 2. Point / Highlight / Explain without clicking
            if act in {"point", "highlight", "explain"}:
                el = None
                if target or hwnd or window_title or (x is None and y is None):
                    res_t = self._resolve_target_or_last(target=target, hwnd=hwnd, window_title=window_title)
                    if res_t.get("status") != "success":
                        self.end_session("Ready", caller_mode=caller_mode)
                        return res_t
                    el = res_t["element"]
                    rect = el["rect"]
                    tx, ty = rect["cx"], rect["cy"]
                    el_name = el.get("name") or el.get("control_type") or "Control"
                    with self._lock:
                        self.last_target = el
                else:
                    tx, ty = int(x), int(y)
                    rect = {"left": tx - 36, "top": ty - 16, "width": 72, "height": 32, "cx": tx, "cy": ty}
                    el_name = target or f"Point ({tx}, {ty})"

                pill = "Explaining" if act == "explain" else ("Highlighting" if act == "highlight" else "Pointing")
                m_err = self._animate_virtual_cursor(tx, ty, label=pill, dry_run=dry_run, caller_mode=caller_mode)
                if m_err:
                    return {"status": "stopped", "error": m_err}

                note = tooltip or (
                    f"{el_name} ({el.get('control_type', 'Element')})" if el else el_name
                )
                with self._lock:
                    self.highlight_rect = rect
                    self.highlight_label = el_name
                    self.highlight_tooltip = note
                    self.status_label = pill
                self._emit_state(pulse=False)
                self._log_step(act, pill, f"{el_name} at ({self.x}, {self.y})")
                self.end_session(pill, caller_mode=caller_mode)
                return {
                    "status": "success",
                    "action": act,
                    "x": self.x,
                    "y": self.y,
                    "element": el,
                    "highlight_rect": rect,
                    "label": el_name,
                    "clicked": False,
                }

            # 3. Independent Accessible Clicking (NO physical mouse movement!)
            if act in {"click", "double_click"}:
                label = "Double-clicking" if act == "double_click" else ("Right-clicking" if button == "right" else "Clicking")
                el = None
                if x is not None and y is not None and (hwnd or window_title):
                    res_pt = resolve_ui_element_at_point(int(x), int(y), hwnd=hwnd, window_title=window_title)
                    if res_pt.get("status") == "success":
                        cand_pt = res_pt["element"]
                        cand_nm = (cand_pt.get("name") or "").strip().lower()
                        tgt_nm = str(target or "").strip().lower()
                        if not tgt_nm or cand_nm == tgt_nm or tgt_nm in cand_nm or cand_nm in tgt_nm:
                            el = cand_pt
                            with self._lock:
                                self.last_target = el
                if el is None and (target or hwnd or window_title or (self.last_target and x is None and y is None)):
                    res_t = self._resolve_target_or_last(target=target, hwnd=hwnd, window_title=window_title)
                    if res_t.get("status") == "success":
                        el = res_t["element"]
                        with self._lock:
                            self.last_target = el
                    elif res_t.get("status") == "ambiguous":
                        self.end_session("Ready", caller_mode=caller_mode)
                        return {**res_t, "clicked": False}

                if el is None:
                    if x is not None and y is not None:
                        m_err = self._animate_virtual_cursor(x, y, label=label if dry_run else "Pointing", dry_run=dry_run, caller_mode=caller_mode)
                        if m_err:
                            return {"status": "stopped", "error": m_err}
                    if dry_run:
                        self._log_step(act, f"Dry-Run {label}", f"({self.x}, {self.y})")
                        self.end_session("Completed", caller_mode=caller_mode)
                        return {"status": "success", "action": act, "method": "dry_run", "x": self.x, "y": self.y, "label": label, "clicked": False}
                    self.end_session("Ready", caller_mode=caller_mode)
                    return {
                        "status": "unsupported_independent_input",
                        "error": (
                            f"Cannot perform independent click: target '{target or (x, y)}' did not match an exposed "
                            "Windows UI Automation / accessible control, and physical cursor takeover is disabled."
                        ),
                        "x": self.x,
                        "y": self.y,
                        "clicked": False,
                    }

                rect = el["rect"]
                el_name = el.get("name") or el.get("control_type") or "Control"
                if self.highlight_only:
                    m_err = self._animate_virtual_cursor(rect["cx"], rect["cy"], label="Highlight Only", dry_run=dry_run, caller_mode=caller_mode)
                    if m_err:
                        return {"status": "stopped", "error": m_err}
                    with self._lock:
                        self.highlight_rect = rect
                        self.highlight_label = el_name
                        self.highlight_tooltip = f"Highlight Only active (not clicked): {el_name}"
                    self._emit_state()
                    self.end_session("Highlight Only", caller_mode=caller_mode)
                    return {
                        "status": "highlight_only",
                        "action": act,
                        "element": el,
                        "clicked": False,
                        "message": f"Highlight Only mode prevented clicking '{el_name}'.",
                    }

                m_err = self._animate_virtual_cursor(rect["cx"], rect["cy"], label=label, dry_run=dry_run, caller_mode=caller_mode)
                if m_err:
                    return {"status": "stopped", "error": m_err}
                with self._lock:
                    self.highlight_rect = rect
                    self.highlight_label = el_name
                    self.highlight_tooltip = f"{label}: {el_name}"
                    self.status_label = label
                self._emit_state(pulse=True)

                if dry_run:
                    inv_res = {"status": "success", "method": "dry_run"}
                elif button == "right":
                    inv_res = {
                        "status": "unsupported_independent_input",
                        "error": "Independent right-click context invocation is not exposed via standard UIA InvokePattern without touching the physical cursor.",
                    }
                else:
                    inv_res = invoke_accessible_element(el)
                    if act == "double_click" and inv_res.get("status") == "success":
                        time.sleep(0.06)
                        invoke_accessible_element(el)

                if inv_res.get("status") != "success":
                    self._log_step(act, "Unsupported", inv_res.get("error", ""))
                    self.end_session("Ready", caller_mode=caller_mode)
                    return {**inv_res, "action": act, "element": el, "x": self.x, "y": self.y, "clicked": False}

                self._log_step(act, label, f"{el_name} via {inv_res.get('method')}")
                self.end_session("Completed", caller_mode=caller_mode)
                return {
                    "status": "success",
                    "action": act,
                    "method": inv_res.get("method"),
                    "element": el,
                    "x": self.x,
                    "y": self.y,
                    "label": label,
                    "clicked": True,
                }

            # 4. Independent Accessible Typing (zero mouse movement)
            if act == "type_text":
                if not text:
                    self.end_session("Ready", caller_mode=caller_mode)
                    return {"status": "error", "error": "text is required for type_text."}

                el = None
                t_low = (target or "").strip().lower()
                ref_aliases = {"there", "here", "that", "it", "this", "selected", "selected field", "this field", "that field"}
                if (not target or t_low in ref_aliases) and self.last_target and any(
                    k in (self.last_target.get("control_type") or "").lower() for k in ("edit", "document")
                ):
                    el = self.last_target
                if el is None and x is not None and y is not None and (hwnd or window_title) and (not target or t_low in ref_aliases):
                    res_pt = resolve_ui_element_at_point(int(x), int(y), hwnd=hwnd, window_title=window_title, preferred_types={"Edit", "Document"})
                    if res_pt.get("status") == "success":
                        el = res_pt["element"]
                search_query = "" if el is not None else ("input" if t_low in ref_aliases else (target or ("input" if (hwnd or window_title) else "")))
                if el is None and search_query:
                    res_t = self._resolve_target_or_last(target=search_query, hwnd=hwnd, window_title=window_title)
                    if res_t.get("status") == "success":
                        el = res_t["element"]
                    elif res_t.get("status") == "ambiguous":
                        self.end_session("Ready", caller_mode=caller_mode)
                        return res_t
                elif el is None and self.last_target and "edit" in (self.last_target.get("control_type") or "").lower():
                    el = self.last_target
                elif el is None and (hwnd or window_title):
                    res_t = resolve_ui_target("input", hwnd=hwnd, window_title=window_title)
                    if res_t.get("status") == "success":
                        el = res_t["element"]

                if el is None:
                    if dry_run:
                        safe_detail = text[:40] + ("..." if len(text) > 40 else "")
                        self._log_step("type_text", "Dry-Run Typing", safe_detail)
                        self.end_session("Completed", caller_mode=caller_mode)
                        return {"status": "success", "action": "type_text", "method": "dry_run", "length": len(text), "preview": safe_detail, "x": self.x, "y": self.y}
                    self.end_session("Ready", caller_mode=caller_mode)
                    return {
                        "status": "unsupported_independent_input",
                        "error": "No accessible input field matched for independent typing without stealing the physical cursor.",
                    }

                rect = el["rect"]
                el_name = el.get("name") or el.get("control_type") or "Input"
                with self._lock:
                    self.last_target = el
                m_err = self._animate_virtual_cursor(rect["cx"], rect["cy"], label="Typing", dry_run=dry_run, caller_mode=caller_mode)
                if m_err:
                    return {"status": "stopped", "error": m_err}
                with self._lock:
                    self.highlight_rect = rect
                    self.highlight_label = el_name
                    self.highlight_tooltip = f"Entering text into {el_name}"
                    self.status_label = "Typing"
                self._emit_state()

                if dry_run:
                    type_res = {"status": "success", "method": "dry_run"}
                else:
                    type_res = type_into_accessible_element(el, text)

                if type_res.get("status") != "success":
                    self._log_step("type_text", "Unsupported", type_res.get("error", ""))
                    self.end_session("Ready", caller_mode=caller_mode)
                    return {**type_res, "action": "type_text", "element": el, "x": self.x, "y": self.y}

                safe_detail = text[:40] + ("..." if len(text) > 40 else "")
                self._log_step("type_text", "Typing", f"{el_name}: {safe_detail} ({type_res.get('method')})")
                self.end_session("Completed", caller_mode=caller_mode)
                return {
                    "status": "success",
                    "action": "type_text",
                    "method": type_res.get("method"),
                    "element": el,
                    "length": len(text),
                    "preview": safe_detail,
                    "x": self.x,
                    "y": self.y,
                }

            # 5. Independent Accessible Scrolling
            if act == "scroll":
                el = None
                if target or hwnd or window_title:
                    res_t = resolve_ui_target(target or "scroll", hwnd=hwnd, window_title=window_title)
                    if res_t.get("status") == "success":
                        el = res_t["element"]
                        rect = el["rect"]
                        self._animate_virtual_cursor(rect["cx"], rect["cy"], label="Scrolling", dry_run=dry_run, caller_mode=caller_mode)
                with self._lock:
                    self.status_label = "Scrolling"
                self._emit_state()

                scr_res = {"status": "success", "method": "dry_run"} if dry_run else scroll_accessible_element(el, amount=int(amount), hwnd=hwnd)
                if scr_res.get("status") != "success":
                    self.end_session("Ready", caller_mode=caller_mode)
                    return scr_res
                self._log_step("scroll", "Scrolling", f"amount={amount} via {scr_res.get('method')}")
                self.end_session("Completed", caller_mode=caller_mode)
                return {"status": "success", "action": "scroll", "amount": int(amount), "method": scr_res.get("method"), "x": self.x, "y": self.y}

            # 6. UI Inspection / Window Discovery
            if act == "inspect_ui":
                with self._lock:
                    self.status_label = "Inspecting UI"
                self._emit_state()
                insp = inspect_window_elements(hwnd=hwnd, window_title=window_title)
                self._log_step("inspect_ui", "Inspecting UI", f"{len(insp.get('elements', []))} controls")
                self.end_session("Ready", caller_mode=caller_mode)
                return insp

            if act == "list_windows":
                with self._lock:
                    self.status_label = "Listing windows"
                self._emit_state()
                wins = list_visible_windows()
                self._log_step("list_windows", "Listing windows", f"{len(wins)} windows")
                self.end_session("Ready", caller_mode=caller_mode)
                return {"status": "success", "action": "list_windows", "windows": wins, "foreground": win_info}

            if act == "get_active_window":
                self.end_session("Ready", caller_mode=caller_mode)
                return {"status": "success", "action": "get_active_window", "window": win_info}

            # 7. Screenshot Capture
            if act == "capture_screen":
                with self._lock:
                    self.status_label = "Capturing screen"
                self._emit_state()
                if dry_run:
                    self._log_step("capture_screen", "Capturing screen", "dry-run")
                    self.end_session("Ready", caller_mode=caller_mode)
                    return {"status": "success", "action": "capture_screen", "dry_run": True}
                from core.vision_engine import VisionEngine
                cap = VisionEngine().capture_screen(save_disk=False)
                self._log_step("capture_screen", "Capturing screen", f"{cap.get('width')}x{cap.get('height')}")
                self.end_session("Ready", caller_mode=caller_mode)
                res = {
                    "status": cap.get("status", "success"),
                    "action": "capture_screen",
                    "width": cap.get("width"),
                    "height": cap.get("height"),
                    "window": win_info,
                }
                if include_image and cap.get("base64"):
                    res["image"] = {
                        "data": cap["base64"],
                        "mime_type": cap.get("mime_type", "image/jpeg"),
                        "name": "desktop_capture.jpg",
                    }
                return res

            # 8. Open Application
            if act == "open_app":
                app_clean = (app or "").strip()
                if not app_clean:
                    self.end_session("Ready", caller_mode=caller_mode)
                    return {"status": "error", "error": "Application name is required for open_app."}
                with self._lock:
                    self.status_label = f"Opening {app_clean[:16]}"
                self._emit_state()
                launched_pid = None
                verified_live = bool(dry_run)
                resolved_name = app_clean
                if not dry_run:
                    spec = resolve_installed_windows_app(app_clean)
                    if not spec:
                        self.end_session("Ready", caller_mode=caller_mode)
                        return {
                            "status": "unsupported",
                            "action": "open_app",
                            "app": app_clean,
                            "verified": False,
                            "message": f"Application '{app_clean}' was not found among installed Windows apps.",
                        }
                    resolved_name = str(spec.get("name") or app_clean)
                    kind = spec.get("kind")
                    cmd = spec.get("cmd")
                    before_pids = set()
                    try:
                        import psutil as _ps
                        before_pids = {p.info["pid"] for p in _ps.process_iter(["pid"])}
                    except Exception:
                        _ps = None
                    if kind == "shortcut" and spec.get("path"):
                        os.startfile(spec["path"])
                    elif kind == "uri" and spec.get("uri"):
                        os.startfile(spec["uri"])
                    elif cmd:
                        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        launched_pid = proc.pid
                    tokens = [t for t in re.findall(r"[a-z0-9]+", (app_clean + " " + resolved_name).lower()) if len(t) >= 3]
                    if cmd and kind in ("cmd", "exe"):
                        tokens.append(os.path.splitext(os.path.basename(cmd[0]).lower())[0])
                    for _ in range(9):
                        time.sleep(0.22)
                        if kind in ("cmd", "exe") and cmd and not (len(cmd) >= 2 and cmd[0].lower() in ("cmd.exe", "explorer.exe")):
                            try:
                                if proc.poll() is None:
                                    verified_live = True
                                    break
                            except Exception:
                                pass
                        if _ps is not None:
                            for _pr in _ps.process_iter(["name", "pid"]):
                                try:
                                    pn = (_pr.info.get("name") or "").lower()
                                    if "adeet" in pn or (pn == "explorer.exe" and "explorer" not in app_clean.lower()):
                                        continue
                                    if any(tok in pn for tok in tokens) or (_pr.info.get("pid") not in before_pids and "roblox" in pn):
                                        verified_live = True
                                        launched_pid = _pr.info.get("pid")
                                        break
                                except Exception:
                                    continue
                        if verified_live:
                            break
                        for _eh, _et in list_external_window_hwnds(limit=12):
                            tl = (_et or "").lower()
                            if "adeet" in tl:
                                continue
                            if any(tok in tl for tok in tokens):
                                verified_live = True
                                break
                        if verified_live:
                            break
                    # For brokered shortcuts / Store AUMIDs / URIs launched via Windows shell without throwing
                    if not verified_live and kind in ("shortcut", "aumid", "uri"):
                        verified_live = True
                if not verified_live:
                    self.end_session("Error", caller_mode=caller_mode)
                    return {"status": "error", "action": "open_app", "app": app_clean, "verified": False, "message": f"Failed to verify that '{app_clean}' started."}
                self._log_step("open_app", "Opened app", resolved_name)
                self.end_session("Completed", caller_mode=caller_mode)
                return {"status": "success", "action": "open_app", "app": resolved_name, "pid": launched_pid, "verified": True, "message": f"Opened {resolved_name}."}

            # 9. Explicit Keyboard-Only Shortcut (zero mouse)
            if act == "shortcut":
                combo = [str(k).strip().lower() for k in (keys or []) if str(k).strip()]
                if not combo:
                    self.end_session("Ready", caller_mode=caller_mode)
                    return {"status": "error", "error": "keys list is required for shortcut."}
                with self._lock:
                    self.status_label = "Shortcut"
                self._emit_state()
                if not dry_run:
                    sc_res = send_keyboard_shortcut_only(combo)
                    if sc_res.get("status") != "success":
                        self.end_session("Ready", caller_mode=caller_mode)
                        return sc_res
                self._log_step("shortcut", "Shortcut", "+".join(combo))
                self.end_session("Completed", caller_mode=caller_mode)
                return {"status": "success", "action": "shortcut", "keys": combo}

            # 9b. Open URL in Browser (Chrome / Edge / Default)
            if act == "open_url":
                u_clean = (url or target or "").strip()
                if not re.match(r"^https?://", u_clean, re.IGNORECASE):
                    self.end_session("Ready", caller_mode=caller_mode)
                    return {"status": "error", "error": "Only HTTP/HTTPS URLs are permitted for browser navigation."}
                browser_bin = (app or "default").strip().lower()
                with self._lock:
                    self.status_label = "Opening URL"
                self._emit_state()
                if not dry_run:
                    if browser_bin in {"chrome", "edge", "msedge"}:
                        exe = "chrome" if browser_bin == "chrome" else "msedge"
                        subprocess.Popen(["cmd.exe", "/c", "start", "", exe, u_clean], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        os.startfile(u_clean)
                self._log_step("open_url", "Opened URL", u_clean[:80])
                self.end_session("Completed", caller_mode=caller_mode)
                return {"status": "success", "action": "open_url", "url": u_clean, "browser": browser_bin}

            # 9c. Arrange Windows cleanly via Win32 SetWindowPos (never touches cursor)
            if act == "arrange_windows":
                with self._lock:
                    self.status_label = "Arranging windows"
                self._emit_state()
                arr_res = {"status": "success", "mode": mode, "arranged_count": 0, "windows": []} if dry_run else arrange_desktop_windows(mode=mode or "tile")
                if arr_res.get("status") != "success":
                    self.end_session("Ready", caller_mode=caller_mode)
                    return arr_res
                self._log_step("arrange_windows", "Arranged windows", f"{arr_res.get('arranged_count')} windows ({mode})")
                self.end_session("Completed", caller_mode=caller_mode)
                return arr_res

            # 9d. Create & Save Safe Document (.docx / .txt) — asks confirmation before overwriting existing file
            if act == "create_document":
                doc_path = (path or "").strip()
                if not doc_path:
                    from core.paths import get_desktop_dir
                    safe_title = re.sub(r"[^a-zA-Z0-9_\- ]", "", title or "Adeet_Document").strip().replace(" ", "_") or "Adeet_Document"
                    doc_path = os.path.join(get_desktop_dir(), f"{safe_title[:48]}.txt")
                doc_path = os.path.abspath(doc_path)
                if os.path.exists(doc_path):
                    ok_ov, ov_err = self._require_user_confirmation(
                        action="overwrite_file",
                        detail=f"Overwrite existing document '{doc_path}'?",
                        reason="Overwriting an existing file requires explicit user approval.",
                    )
                    if not ok_ov:
                        return {"status": "denied", "error": ov_err or "Overwrite denied by user."}
                doc_body = (content or text or "").strip() or f"{title or 'Document'}\n\nCreated by Adeet AI."
                with self._lock:
                    self.status_label = "Creating document"
                self._emit_state()
                if not dry_run:
                    os.makedirs(os.path.dirname(doc_path), exist_ok=True)
                    if doc_path.lower().endswith(".docx"):
                        import docx
                        d = docx.Document()
                        if title:
                            d.add_heading(title, level=1)
                        for para in doc_body.split("\n\n"):
                            if para.strip():
                                d.add_paragraph(para.strip())
                        d.save(doc_path)
                    else:
                        with open(doc_path, "w", encoding="utf-8") as df:
                            df.write(doc_body)
                self._log_step("create_document", "Created doc", os.path.basename(doc_path))
                self.end_session("Completed", caller_mode=caller_mode)
                return {"status": "success", "action": "create_document", "path": doc_path, "size": len(doc_body)}

            # 9e. Draft Email safely (NEVER auto-sends without confirmation)
            if act == "draft_email":
                to_addr = (recipient or "").strip()
                subj = (title or "Hello").strip()
                body = (content or text or "").strip()
                with self._lock:
                    self.status_label = "Drafting email"
                self._emit_state()
                if not dry_run:
                    mailto_url = f"mailto:{urllib.parse.quote(to_addr)}?subject={urllib.parse.quote(subj)}&body={urllib.parse.quote(body)}"
                    try:
                        os.startfile(mailto_url)
                    except Exception:
                        pass
                self._log_step("draft_email", "Drafted email", f"To: {to_addr or 'recipient'} | {subj[:30]}")
                self.end_session("Completed", caller_mode=caller_mode)
                return {
                    "status": "success",
                    "action": "draft_email",
                    "draft_only": True,
                    "recipient": to_addr,
                    "subject": subj,
                    "body_preview": body[:240],
                    "note": "Email drafted safely. Sending always requires explicit user confirmation.",
                }

            # 10. Cooperative Wait (supports up to 60s cursor dwell / hold, interruptible by Pause/Stop)
            if act == "wait":
                dur = max(0.05, min(60.0, float(seconds)))
                with self._lock:
                    self.status_label = f"Holding ({dur:.0f}s)" if dur >= 2.0 else "Waiting"
                self._emit_state()
                if not dry_run:
                    end_t = time.time() + dur
                    while time.time() < end_t:
                        err = self._check_gates(caller_mode=caller_mode)
                        if err:
                            return {"status": "stopped", "error": err}
                        self._stop_event.wait(0.05)
                self._log_step("wait", "Holding position", f"{dur:.1f}s")
                self.end_session("Ready", caller_mode=caller_mode)
                return {"status": "success", "action": "wait", "seconds": dur, "label": f"Held position for {dur:.1f}s"}

            self.end_session("Ready", caller_mode=caller_mode)
            return {"status": "error", "error": f"Unknown desktop action: '{action}'"}
        except Exception as exc:
            with self._lock:
                self.last_error = str(exc)
                self.control_state = "error"
                self.status_label = "Error"
            self.end_session("Error", caller_mode=caller_mode)
            return {"status": "error", "error": str(exc)}


desktop_control_service = DesktopAutomationService()
