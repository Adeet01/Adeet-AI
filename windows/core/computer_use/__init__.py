"""
Adeet Computer Use — Skydive + OpenSky-Inspired Screen-Aware Desktop Control Engine.
Privacy-first architecture:
- Uses local UI Automation + local Windows OCR BEFORE sending screenshots to any external AI.
- Supports numbered UI control badges ('show numbers', 'click 3'), visual element preview/highlight,
  focus/target-shift verification, restricted command execution, and instant Stop interrupt.
"""

import re
import sys
import threading
from typing import Any, Dict, List, Optional

from core.computer_use.adapters import (
    LinuxDesktopAdapter,
    MacOSDesktopAdapter,
    WindowsDesktopAdapter,
)
from core.computer_use.guard import (
    CONSEQUENTIAL_VOICE_COMMAND_RE,
    NumberedOverlayRegistry,
    PreActionTargetGuard,
    ScreenChangeDetector,
    requires_action_confirmation,
)
from core.desktop_pointer import (
    ADMIN_OR_CONSEQUENTIAL_APPS,
    SAFE_DESKTOP_APPS,
    desktop_control_service,
    resolve_installed_windows_app,
)
from core.dots.models import contains_untrusted_injection
from core.platform_store import redact_secrets


class AdeetComputerUseEngine:
    def __init__(self, dots_manager=None, platform_store=None):
        self.dots_manager = dots_manager
        self.platform_store = platform_store
        self.win = WindowsDesktopAdapter()
        self.mac = MacOSDesktopAdapter()
        self.linux = LinuxDesktopAdapter()
        self.numbers = NumberedOverlayRegistry(ttl_seconds=20.0, max_items=48)
        self.guard = PreActionTargetGuard()
        self.change_detector = ScreenChangeDetector()
        self._lock = threading.RLock()
        self._active_sessions: Dict[int, Dict[str, Any]] = {}

    def get_host_adapter(self):
        if sys.platform.startswith("win"):
            return self.win
        if sys.platform == "darwin":
            return self.mac
        return self.linux

    def get_adapter_matrix(self) -> Dict[str, Any]:
        return {
            "host_platform": sys.platform,
            "adapters": {
                "windows": {"supported_on_host": self.win.is_supported_on_host(), "capabilities": ["uia_tree", "win32_messages", "winocr_local", "imagegrab", "virtual_overlay"]},
                "macos": {"supported_on_host": self.mac.is_supported_on_host(), "capabilities": ["ax_tree_adapter", "screencapture_adapter"]},
                "linux": {"supported_on_host": self.linux.is_supported_on_host(), "capabilities": ["atspi_adapter", "xdotool_adapter"]},
            },
        }

    def get_indicator_state(self, user_id: int) -> Dict[str, Any]:
        prefs = self.dots_manager.get_privacy_prefs(user_id) if self.dots_manager else {}
        with self._lock:
            sess = dict(self._active_sessions.get(int(user_id)) or {})
        dp_state = desktop_control_service.get_state()
        return {
            "desktop_control_enabled": bool(prefs.get("desktop_control_enabled", True)),
            "screen_capture_enabled": bool(prefs.get("screen_capture_enabled", False)),
            "share_ui_tree_to_cloud": bool(prefs.get("share_ui_tree_to_cloud", False)),
            "local_stt_only": bool(prefs.get("local_stt_only", True)),
            "capturing_now": bool(sess.get("capturing_now", False)),
            "active_task": sess.get("active_task") or "",
            "privacy_disclosure": (
                "Screen OCR and UI Automation run locally on this PC. Cloud AI receives screenshots ONLY if you enable screen sharing or request cloud vision."
                if not prefs.get("share_ui_tree_to_cloud", False)
                else "Cloud UI context sharing is enabled in Settings."
            ),
            "numbered_controls_active": len(self.numbers.get_active(user_id)),
            "pointer_state": {
                "control_state": dp_state.get("control_state"),
                "status_label": dp_state.get("status_label"),
                "x": dp_state.get("x"),
                "y": dp_state.get("y"),
            },
        }

    def _is_desktop_enabled(self, user_id: int) -> bool:
        if not self.dots_manager:
            return False
        return bool(self.dots_manager.get_privacy_prefs(user_id).get("desktop_control_enabled", True))

    def _is_screen_enabled(self, user_id: int) -> bool:
        if not self.dots_manager:
            return False
        return bool(self.dots_manager.get_privacy_prefs(user_id).get("screen_capture_enabled", False))

    def stop_all(self, user_id: int) -> Dict[str, Any]:
        self.numbers.clear(user_id)
        desktop_control_service.clear_numbers_overlay()
        desktop_control_service.stop()
        with self._lock:
            self._active_sessions.pop(int(user_id), None)
        return {"status": "stopped", "message": "Adeet Computer Use stopped immediately."}

    def inspect_screen_context(self, user_id: int, include_screenshot: bool = False, run_ocr: bool = True) -> Dict[str, Any]:
        if not self._is_desktop_enabled(user_id):
            return {"status": "blocked", "code": "DESKTOP_CONTROL_DISABLED", "message": "Desktop Computer Use is disabled in Privacy Settings."}
        adapter = self.get_host_adapter()
        aw = adapter.get_active_window()
        if aw.get("sensitive"):
            return {"status": "blocked", "code": "SENSITIVE_WINDOW_BLOCKED", "message": "Active window is a protected security/password window."}

        ui_tree = adapter.inspect_ui_tree(hwnd=aw.get("hwnd"), limit=90)
        out: Dict[str, Any] = {
            "status": "success",
            "local_only": True,
            "active_window": aw,
            "ui_elements": ui_tree.get("elements") or [],
            "ui_count": ui_tree.get("count", 0),
        }
        if include_screenshot or (run_ocr and len(out["ui_elements"]) == 0):
            if not self._is_screen_enabled(user_id):
                out["screen_capture"] = {"status": "disabled", "message": "Screen capture permission is off; using local UI Automation only."}
            else:
                with self._lock:
                    self._active_sessions[int(user_id)] = {"capturing_now": True, "active_task": "Inspecting active screen"}
                try:
                    cap = adapter.capture_screen(authorized=True)
                    if cap.get("status") == "success":
                        diff = self.change_detector.check_changed(user_id, cap["frame_hash"])
                        cap["screen_changed"] = diff["changed"]
                        if run_ocr:
                            ocr = adapter.run_ocr_local(cap["path"])
                            cap["ocr_text"] = redact_secrets(ocr.get("text") or "")
                            cap["ocr_lines"] = ocr.get("lines") or []
                            cap["ocr_engine"] = ocr.get("engine")
                    out["screen_capture"] = cap
                finally:
                    with self._lock:
                        self._active_sessions.pop(int(user_id), None)
        return out

    def show_numbers(self, user_id: int) -> Dict[str, Any]:
        if not self._is_desktop_enabled(user_id):
            return {"status": "blocked", "code": "DESKTOP_CONTROL_DISABLED", "message": "Enable Desktop Control in Privacy Settings first."}
        adapter = self.get_host_adapter()
        aw = adapter.get_active_window()
        tree = adapter.inspect_ui_tree(hwnd=aw.get("hwnd"), limit=90)
        if tree.get("status") == "blocked":
            return tree
        if tree.get("status") == "error":
            return tree
        numbered = self.numbers.publish(user_id, tree.get("hwnd") or aw.get("hwnd"), tree.get("window_title") or aw.get("title") or "", tree.get("elements") or [])
        if not numbered:
            desktop_control_service.clear_numbers_overlay()
            return {
                "status": "uncertain",
                "action": "show_numbers",
                "window_title": tree.get("window_title") or aw.get("title") or "",
                "controls": [],
                "message": f"No interactive controls exposed by '{tree.get('window_title') or aw.get('title') or 'active window'}'.",
            }
        desktop_control_service.show_numbers_overlay(numbered)
        return {
            "status": "success",
            "action": "show_numbers",
            "ttl_seconds": 20,
            "window_title": tree.get("window_title") or aw.get("title") or "",
            "controls": numbered,
            "message": f"Labeled {len(numbered)} controls on '{tree.get('window_title') or aw.get('title') or 'active window'}' (20s). Say 'click <number>' to act.",
        }

    def execute_command(
        self,
        user_id: int,
        command_text: str,
        source: str = "control_bar",
        confirmed: bool = False,
        form_data: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        raw = str(command_text or "").strip()
        if not raw:
            return {"status": "error", "message": "Command text is empty."}
        if contains_untrusted_injection(raw):
            return {"status": "blocked", "code": "UNTRUSTED_INJECTION_BLOCKED", "message": "Blocked unsafe instruction pattern."}

        low = raw.lower()
        # Immediate Stop works even if desktop control is being disabled
        if low in ("stop", "stop what you're doing", "stop now", "cancel", "abort"):
            return self.stop_all(user_id)

        if not self._is_desktop_enabled(user_id):
            return {
                "status": "blocked",
                "code": "DESKTOP_CONTROL_DISABLED",
                "message": "Desktop Control is turned off in Settings. Enable 'Desktop Control' in Settings to allow screen and window actions.",
            }

        # A brand-new explicit Computer Use command after a completed Stop starts cleanly (respecting explicit Pause).
        if (
            desktop_control_service.stopped
            and not desktop_control_service.paused
            and not desktop_control_service.stopping
            and not desktop_control_service.running
        ):
            desktop_control_service.resume()

        adapter = self.get_host_adapter()

        if re.match(r"^(?:show\s+(?:the\s+)?numbers|number\s+controls|show\s+badges)$", low):
            return self.show_numbers(user_id)
        if re.match(r"^(?:hide\s+(?:the\s+)?numbers|clear\s+numbers)$", low):
            self.numbers.clear(user_id)
            desktop_control_service.clear_numbers_overlay()
            desktop_control_service.clear_highlight()
            return {"status": "success", "action": "hide_numbers", "message": "Cleared numbered controls."}
        if low in ("draw mode", "start drawing", "draw"):
            desktop_control_service.set_cursor_visual_state("drawing", label="Drawing", visible=True)
            return {"status": "success", "action": "draw_mode", "message": "Draw mode is on. Circle something on screen and ask about it."}
        if low in ("clear drawings", "clear overlay", "hide drawings"):
            desktop_control_service.overlay_clear()
            return {"status": "success", "action": "clear_drawings", "message": "Drawings cleared."}
        if low == "pause":
            desktop_control_service.pause()
            return {"status": "paused", "action": "pause", "message": "Paused. Say 'resume' to continue."}
        if low in ("resume", "continue"):
            desktop_control_service.resume()
            return {"status": "success", "action": "resume", "message": "Resumed."}

        # Click by number (`click 3`, `click number 3`)
        m_num = re.match(r"^click\s+(?:number\s+)?(\d{1,2})$", low)
        if m_num:
            num = int(m_num.group(1))
            item = self.numbers.resolve_number(user_id, num)
            if not item:
                # Refresh active window numbers automatically so stale/expired numbers recover cleanly when visible
                refreshed = self.show_numbers(user_id)
                return {
                    "status": "uncertain",
                    "message": f"Number {num} was not active or expired (20s limit). Refreshed controls ({len(refreshed.get('controls') or [])} found) — pick a current number.",
                    "controls": refreshed.get("controls") or [],
                }
            return self._click_verified_target(user_id, item, confirmed=confirmed, source=source)

        # Open application (`open chrome`, `open roblox`, `open my vs code project`, `open notepad`)
        m_open = re.match(r"^(?:open|launch|start)\s+(?:my\s+)?(.+?)(?:\s+project)?$", low)
        if m_open:
            app_q = m_open.group(1).strip()
            if app_q.startswith(("http://", "https://", "www.")) or any(tok in app_q for tok in (" and ", " in browser", " website", " url")):
                return {"status": "unsupported", "message": f"'{app_q}' appears to be a web or multi-step target rather than a local desktop app."}
            app_key = "vscode" if ("vs code" in app_q or "vscode" in app_q) else app_q
            if app_key in ADMIN_OR_CONSEQUENTIAL_APPS and not confirmed:
                return self._queue_confirmation(
                    user_id,
                    "open_app",
                    app_key,
                    {"app": app_key},
                    f"Opening administrative tool '{app_key}' requires confirmation.",
                    source,
                )
            if app_key in SAFE_DESKTOP_APPS or app_key in ("chrome", "msedge", "edge", "vscode", "code", "notepad", "calc", "calculator", "explorer"):
                target_app = "vscode" if app_key == "code" else app_key
                return adapter.execute_action(action="open_app", app=target_app, caller_mode="computer_use")
            if resolve_installed_windows_app(app_q) is not None:
                return adapter.execute_action(action="open_app", app=app_q, caller_mode="computer_use")
            return {"status": "unsupported", "code": "APP_NOT_FOUND_LOCAL", "message": f"Application '{app_q}' was not found among installed Windows apps."}

        # Scroll (`scroll down`, `scroll up`)
        if re.match(r"^scroll\s+(up|down)$", low):
            direction = "up" if "up" in low else "down"
            amt = 360 if direction == "up" else -360
            return adapter.execute_action(action="scroll", amount=amt, caller_mode="computer_use")

        # Switch tab
        if "switch tab" in low or "next tab" in low:
            return adapter.execute_action(action="shortcut", keys=["ctrl", "tab"], caller_mode="computer_use")

        # Keyboard shortcut allowlisted
        m_key = re.match(r"^(?:press|shortcut)\s+([a-z0-9+]+)$", low)
        if m_key:
            combo_str = m_key.group(1)
            need_c, why = requires_action_confirmation("shortcut", shortcut=combo_str)
            if need_c and not confirmed:
                return self._queue_confirmation(user_id, "shortcut", combo_str, {"keys": combo_str.split("+")}, why, source)
            return adapter.execute_action(action="shortcut", keys=combo_str.split("+"), caller_mode="computer_use")

        # Screenshot / screen read
        if any(k in low for k in ("screenshot", "read screen", "what is on my screen", "what's on my screen")):
            return self.inspect_screen_context(user_id, include_screenshot=True, run_ocr=True)

        # Find / Point / Highlight target without clicking (`find the download button`, `point to the save button`, `show me where the button is`)
        m_find = re.match(r"^(?:find|locate|point\s+to|highlight|show\s+me\s+where)\s+(?:the\s+)?(.+?)(?:\s+is)?$", low)
        if m_find:
            target_q = m_find.group(1).strip()
            res = adapter.resolve_target(target_q)
            if res.get("found"):
                x, y = int(res.get("x") or 0), int(res.get("y") or 0)
                rect = res.get("rect") or {}
                if rect:
                    desktop_control_service.highlight_rect(
                        rect.get("left", x - 40),
                        rect.get("top", y - 18),
                        rect.get("width", 80),
                        rect.get("height", 36),
                        label=f"Target: {res.get('name') or target_q}",
                    )
                return {
                    "status": "preview",
                    "action": "highlight_target",
                    "found": True,
                    "target": {
                        "name": res.get("name"),
                        "role": res.get("control_type"),
                        "x": x,
                        "y": y,
                        "rect": rect,
                        "hwnd": res.get("hwnd"),
                    },
                    "message": f"Located '{res.get('name') or target_q}' at ({x}, {y}) via local UI Automation.",
                }
            # Fallback to local screen OCR if UIA missed custom-drawn controls
            ctx = self.inspect_screen_context(user_id, include_screenshot=False, run_ocr=True)
            return {
                "status": "uncertain",
                "found": False,
                "message": f"Could not uniquely locate '{target_q}' via UI Automation. Run 'show numbers' or inspect OCR context before acting.",
                "active_window": ctx.get("active_window"),
            }

        # Click target (`click the search field`, `click the selected button`)
        m_click = re.match(r"^click\s+(?:the\s+)?(.+)$", low)
        if m_click:
            target_q = m_click.group(1).strip()
            res = adapter.resolve_target(target_q)
            if not res.get("found"):
                return {
                    "status": "uncertain",
                    "found": False,
                    "message": f"Target '{target_q}' is uncertain on screen. Showing numbered controls or asking you rather than clicking blindly.",
                }
            item = {
                "name": res.get("name") or target_q,
                "role": res.get("control_type") or "Control",
                "x": int(res.get("x") or 0),
                "y": int(res.get("y") or 0),
                "hwnd": res.get("hwnd"),
                "rect": res.get("rect") or {},
            }
            return self._click_verified_target(user_id, item, confirmed=confirmed, source=source)

        # Fill form using explicitly provided user data
        if "fill" in low and "form" in low:
            if not form_data:
                return {"status": "needs_input", "message": "Provide structured field values (`form_data`) before filling a form."}
            if not confirmed:
                return self._queue_confirmation(
                    user_id,
                    "fill_form",
                    "Fill form fields",
                    {"fields": list(form_data.keys())},
                    "Confirm filling form fields with your provided values.",
                    source,
                )
            filled = []
            for k, v in form_data.items():
                t = adapter.resolve_target(k)
                if t.get("found"):
                    adapter.execute_action(action="type", target=k, text=str(v), hwnd=t.get("hwnd"), caller_mode="computer_use")
                    filled.append(k)
            return {"status": "success", "action": "fill_form", "filled_fields": filled}

        # Type text (`type hello world`)
        m_type = re.match(r"^type\s+(.+)$", raw, re.IGNORECASE)
        if m_type:
            txt = m_type.group(1)
            if not confirmed:
                return self._queue_confirmation(user_id, "type", "Focused control", {"text_preview": redact_secrets(txt)[:160]}, "Confirm typing text into the active window.", source)
            return adapter.execute_action(action="type", text=txt, caller_mode="computer_use")

        if CONSEQUENTIAL_VOICE_COMMAND_RE.search(low) and not confirmed:
            return self._queue_confirmation(
                user_id,
                "consequential_voice",
                raw[:80],
                {"command": redact_secrets(raw)[:120]},
                f"This action ({raw}) sends, buys, deletes, pays, moves, or records. Allow before proceeding?",
                source,
            )

        return {
            "status": "unsupported",
            "message": f"Command '{raw}' did not match a permitted Computer Use action. Try 'open chrome', 'show numbers', 'find the search button', or 'scroll down'.",
        }

    def _click_verified_target(self, user_id: int, item: Dict[str, Any], confirmed: bool, source: str) -> Dict[str, Any]:
        if item.get("is_password") or item.get("name") == "[PASSWORD_FIELD]":
            return {"status": "blocked", "code": "SENSITIVE_PASSWORD_FIELD", "message": "Never interact with password fields."}
        adapter = self.get_host_adapter()
        need_c, why = requires_action_confirmation("click", label=str(item.get("name") or ""))
        if need_c and not confirmed:
            return self._queue_confirmation(user_id, "click", str(item.get("name") or "Control"), item, why, source)

        # Pre-action target & focus guard
        aw = adapter.get_active_window()
        fresh = adapter.resolve_target(str(item.get("name") or ""), hwnd=item.get("hwnd")) if item.get("name") else None
        ok, msg = self.guard.verify_target(item.get("hwnd"), aw, (int(item.get("x") or 0), int(item.get("y") or 0)), fresh_resolve=fresh)
        if not ok:
            return {"status": "paused", "message": msg}

        self.numbers.clear(user_id)
        desktop_control_service.clear_numbers_overlay()
        return adapter.execute_action(
            action="click",
            x=int(item.get("x") or 0),
            y=int(item.get("y") or 0),
            target=str(item.get("name") or ""),
            hwnd=item.get("hwnd"),
            caller_mode="computer_use",
        )

    def _queue_confirmation(self, user_id: int, action: str, title: str, preview: Dict[str, Any], reason: str, source: str) -> Dict[str, Any]:
        apr_id = ""
        if self.platform_store is not None:
            apr = self.platform_store.enqueue_approval(
                user_id=int(user_id),
                action_type="computer_use_action",
                target_id=action,
                title=f"Computer Use: {action} ({title})",
                preview={"action": action, "target": title, "details": redact_secrets(preview), "reason": reason},
                risk_level="medium",
                requested_by=source,
            )
            apr_id = apr.get("id", "")
        return {
            "status": "requires_confirmation",
            "requires_confirmation": True,
            "approval_id": apr_id,
            "action": action,
            "preview": redact_secrets(preview),
            "message": reason,
        }
