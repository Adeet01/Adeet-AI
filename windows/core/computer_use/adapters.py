"""
Adeet Computer Use — Cross-Platform Desktop Adapters.
Full live Windows implementation using Windows UI Automation, Win32 foreground/window
management, local Windows OCR (winocr), and authorized on-demand PIL ImageGrab capture.
Includes structured adapter contracts for macOS and Linux.
"""

import ctypes
import hashlib
import os
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional

from core.desktop_pointer import desktop_control_service
from core.win_uia_backend import (
    SENSITIVE_TITLE_RE,
    inspect_window_elements,
    list_external_window_hwnds,
    resolve_ui_target,
)


class BaseDesktopAdapter:
    platform_name = "base"

    def is_supported_on_host(self) -> bool:
        return False

    def get_active_window(self) -> Dict[str, Any]:
        return {"status": "unsupported", "platform": self.platform_name}

    def list_windows(self) -> List[Dict[str, Any]]:
        return []

    def inspect_ui_tree(self, hwnd: Optional[int] = None, window_title: Optional[str] = None, limit: int = 120) -> Dict[str, Any]:
        return {"status": "unsupported", "elements": []}

    def resolve_target(self, query: str, hwnd: Optional[int] = None, window_title: Optional[str] = None) -> Dict[str, Any]:
        return {"status": "unsupported", "found": False}

    def capture_screen(self, authorized: bool = False, save_path: Optional[str] = None) -> Dict[str, Any]:
        return {"status": "unsupported"}

    def run_ocr_local(self, image_path: str) -> Dict[str, Any]:
        return {"status": "unsupported", "lines": []}

    def execute_action(self, **kwargs) -> Dict[str, Any]:
        return {"status": "unsupported", "message": f"{self.platform_name} adapter cannot run on host {sys.platform}."}


class WindowsDesktopAdapter(BaseDesktopAdapter):
    platform_name = "windows"
    INTERNAL_WINDOW_TITLES = (
        "Adeet AI Control Bar",
        "AdeetAI_VirtualCursor",
        "AdeetAI_StatusHUD",
        "AdeetAI_TargetHighlight",
        "AdeetAI_NumberBadges",
        "Adeet AI Desktop Assistant Overlay",
    )

    def is_supported_on_host(self) -> bool:
        return sys.platform.startswith("win")

    def get_active_window(self, exclude_self: bool = True) -> Dict[str, Any]:
        if not self.is_supported_on_host():
            return {"status": "unsupported", "platform": "windows"}
        try:
            u32 = ctypes.windll.user32
            hwnd = int(u32.GetForegroundWindow() or 0)
            def _read_win(h: int):
                t = ""
                rc_dict = {"left": 0, "top": 0, "right": 0, "bottom": 0, "width": 0, "height": 0}
                if not h:
                    return t, rc_dict
                ln = int(u32.GetWindowTextLengthW(h) or 0)
                if ln > 0:
                    buf = ctypes.create_unicode_buffer(ln + 2)
                    u32.GetWindowTextW(h, buf, ln + 1)
                    t = buf.value
                class RECT(ctypes.Structure):
                    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]
                rc = RECT()
                if u32.GetWindowRect(h, ctypes.byref(rc)):
                    rc_dict = {
                        "left": int(rc.left),
                        "top": int(rc.top),
                        "right": int(rc.right),
                        "bottom": int(rc.bottom),
                        "width": max(0, int(rc.right - rc.left)),
                        "height": max(0, int(rc.bottom - rc.top)),
                    }
                return t, rc_dict

            title, rect = _read_win(hwnd)
            if exclude_self and (not title or any(it.lower() in title.lower() for it in self.INTERNAL_WINDOW_TITLES)):
                for ext in (list_external_window_hwnds() or []):
                    eh = int(ext.get("hwnd") or 0)
                    et = str(ext.get("title") or "")
                    if eh and et and not any(it.lower() in et.lower() for it in self.INTERNAL_WINDOW_TITLES):
                        hwnd = eh
                        title, rect = _read_win(hwnd)
                        break

            sensitive = bool(SENSITIVE_TITLE_RE.search(title or ""))
            return {
                "status": "success",
                "platform": "windows",
                "hwnd": hwnd,
                "title": "[REDACTED_SENSITIVE_WINDOW]" if sensitive else title,
                "sensitive": sensitive,
                "rect": rect,
            }
        except Exception as exc:
            return {"status": "error", "message": str(exc)}

    def list_windows(self) -> List[Dict[str, Any]]:
        if not self.is_supported_on_host():
            return []
        try:
            wins = list_external_window_hwnds() or []
            out = []
            for w in wins[:30]:
                t = str(w.get("title") or "")
                sens = bool(SENSITIVE_TITLE_RE.search(t))
                out.append(
                    {
                        "hwnd": w.get("hwnd"),
                        "title": "[SENSITIVE_WINDOW]" if sens else t,
                        "sensitive": sens,
                    }
                )
            return out
        except Exception:
            return []

    def inspect_ui_tree(self, hwnd: Optional[int] = None, window_title: Optional[str] = None, limit: int = 120) -> Dict[str, Any]:
        if not self.is_supported_on_host():
            return {"status": "unsupported", "elements": []}
        try:
            aw = self.get_active_window(exclude_self=True)
            if aw.get("sensitive") and hwnd is None and not window_title:
                return {"status": "blocked", "code": "SENSITIVE_WINDOW_BLOCKED", "message": "Refused UI inspection on sensitive credential/password window.", "elements": []}
            target_hwnd = hwnd or aw.get("hwnd")
            res = inspect_window_elements(hwnd=target_hwnd, window_title=window_title, limit=limit)
            raw_els = res.get("elements") or []
            sanitized = []
            interactive_roles = {"Button", "Edit", "MenuItem", "TabItem", "Hyperlink", "CheckBox", "ComboBox", "ListItem", "SplitButton", "RadioButton", "Slider", "Menu", "ToolBar"}
            for el in raw_els:
                role = str(el.get("control_type") or el.get("role") or "")
                name = str(el.get("name") or "").strip()
                rect = el.get("rect") or {}
                cx = int(el.get("x") or rect.get("cx") or (int(rect.get("left") or 0) + int(rect.get("width") or 0) // 2) or 0)
                cy = int(el.get("y") or rect.get("cy") or (int(rect.get("top") or 0) + int(rect.get("height") or 0) // 2) or 0)
                rw = int(rect.get("width") or 0)
                rh = int(rect.get("height") or 0)
                if cx <= 0 and cy <= 0:
                    continue
                if role in ("Pane", "Window", "Document", "Group") and not name and rw > 500 and rh > 350:
                    continue
                is_pwd = bool(el.get("is_password") or "password" in name.lower())
                if is_pwd:
                    name = "[PASSWORD_FIELD]"
                sanitized.append(
                    {
                        "id": el.get("id") or el.get("runtime_id") or f"el_{len(sanitized)+1}",
                        "name": name[:140],
                        "role": role,
                        "x": cx,
                        "y": cy,
                        "rect": rect,
                        "hwnd": el.get("hwnd") or el.get("top_hwnd") or res.get("hwnd") or target_hwnd,
                        "is_password": is_pwd,
                        "interactive": role in interactive_roles,
                    }
                )
            interactive_only = [e for e in sanitized if e.get("interactive") and not e.get("is_password")]
            final_els = interactive_only if interactive_only else [e for e in sanitized if not e.get("is_password")]
            return {
                "status": "success",
                "hwnd": res.get("hwnd") or target_hwnd,
                "window_title": res.get("window_title") or aw.get("title"),
                "elements": final_els,
                "count": len(final_els),
            }
        except Exception as exc:
            return {"status": "error", "message": str(exc), "elements": []}

    def resolve_target(self, query: str, hwnd: Optional[int] = None, window_title: Optional[str] = None) -> Dict[str, Any]:
        if not self.is_supported_on_host():
            return {"status": "unsupported", "found": False}
        try:
            res = resolve_ui_target(query=query, hwnd=hwnd, window_title=window_title)
            return res if isinstance(res, dict) else {"status": "error", "found": False}
        except Exception as exc:
            return {"status": "error", "found": False, "message": str(exc)}

    def capture_screen(self, authorized: bool = False, save_path: Optional[str] = None) -> Dict[str, Any]:
        if not authorized:
            return {"status": "blocked", "code": "SCREEN_PERMISSION_REQUIRED", "message": "Screen capture is disabled. Enable screen capture permission first."}
        aw = self.get_active_window()
        if aw.get("sensitive"):
            return {"status": "blocked", "code": "SENSITIVE_WINDOW_BLOCKED", "message": "Paused capture: sensitive password/security window is in foreground."}
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab(all_screens=False)
            w, h = img.size
            fp = save_path or os.path.join(tempfile.gettempdir(), f"adeet_cu_{int(time.time()*1000)}.png")
            os.makedirs(os.path.dirname(os.path.abspath(fp)), exist_ok=True)
            img.save(fp, format="PNG")
            # Downsampled perceptual grid digest for fast change detection
            tiny = img.convert("L").resize((32, 18))
            digest = hashlib.sha256(tiny.tobytes()).hexdigest()
            return {
                "status": "success",
                "path": fp,
                "width": w,
                "height": h,
                "frame_hash": digest,
                "window": aw,
                "captured_at": time.time(),
            }
        except Exception as exc:
            return {"status": "error", "message": f"Screen capture failed: {exc}"}

    def run_ocr_local(self, image_path: str) -> Dict[str, Any]:
        if not image_path or not os.path.exists(image_path):
            return {"status": "error", "lines": [], "message": "Screenshot file not found."}
        try:
            import asyncio
            from PIL import Image
            import winocr

            img = Image.open(image_path)

            async def _recognize():
                return await winocr.recognize_pil(img, lang="en")

            loop = asyncio.new_event_loop()
            try:
                res = loop.run_until_complete(_recognize())
            finally:
                loop.close()

            lines_out = []
            for ln in (res.get("lines") or []) if isinstance(res, dict) else getattr(res, "lines", []) or []:
                txt = ln.get("text", "") if isinstance(ln, dict) else getattr(ln, "text", "")
                if str(txt).strip():
                    lines_out.append(str(txt).strip())
            full_text = "\n".join(lines_out)
            return {"status": "success", "engine": "windows_winocr_local", "lines": lines_out[:160], "text": full_text[:8000]}
        except Exception as exc:
            return {"status": "unavailable", "engine": "winocr", "lines": [], "message": f"Local OCR unavailable: {exc}"}

    def execute_action(self, **kwargs) -> Dict[str, Any]:
        # Ensure desktop control service is enabled strictly for this call
        prev_enabled = desktop_control_service.enabled
        try:
            if not prev_enabled:
                desktop_control_service.set_enabled(True)
            return desktop_control_service.execute_action(**kwargs)
        finally:
            if not prev_enabled:
                desktop_control_service.set_enabled(False)


class MacOSDesktopAdapter(BaseDesktopAdapter):
    platform_name = "macos"

    def is_supported_on_host(self) -> bool:
        return sys.platform == "darwin"

    def get_active_window(self) -> Dict[str, Any]:
        if not self.is_supported_on_host():
            return {"status": "unsupported_on_host", "platform": "macos", "host": sys.platform}
        return {"status": "adapter_ready", "platform": "macos", "backend": "NSWorkspace+AXUIElement"}


class LinuxDesktopAdapter(BaseDesktopAdapter):
    platform_name = "linux"

    def is_supported_on_host(self) -> bool:
        return sys.platform.startswith("linux")

    def get_active_window(self) -> Dict[str, Any]:
        if not self.is_supported_on_host():
            return {"status": "unsupported_on_host", "platform": "linux", "host": sys.platform}
        return {"status": "adapter_ready", "platform": "linux", "backend": "AT-SPI2+xdotool/portal"}
