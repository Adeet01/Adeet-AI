"""
Adeet Computer Use — OpenSky-inspired Safety & Visual Verification Guards.
- PreActionTargetGuard: verifies target still exists inside the expected window/coords before acting.
- NumberedOverlayRegistry: 20s-TTL numbered control overlays ('show numbers' / 'click <N>').
- ScreenChangeDetector: checks if a frame hash actually changed after an action.
- SensitiveActionClassifier: requires explicit user confirmation for sends, posts, deletes, payments, and unknown controls.
"""

import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple


SENSITIVE_UI_LABELS_RE = re.compile(
    r"\b(send|post|publish|tweet|submit|delete|remove|erase|trash|format|uninstall|"
    r"pay|checkout|buy|purchase|order|transfer|confirm payment|grant|allow access|revoke|"
    r"move|record|restart|shut down|run command|execute)\b",
    re.IGNORECASE,
)

CONSEQUENTIAL_VOICE_COMMAND_RE = re.compile(
    r"\b(send|buy|purchase|order|pay|checkout|delete|remove|erase|trash|move|record)\b",
    re.IGNORECASE,
)

SAFE_SHORTCUTS_RE = re.compile(
    r"^(?:tab|shift\+tab|escape|esc|left|right|up|down|home|end|pgup|pgdn|ctrl\+tab|ctrl\+shift\+tab|ctrl\+f|ctrl\+l|alt\+tab)$",
    re.IGNORECASE,
)


class NumberedOverlayRegistry:
    """Holds numbered foreground UI controls locally for 20 seconds (OpenSky pattern)."""

    def __init__(self, ttl_seconds: float = 20.0, max_items: int = 48):
        self.ttl_seconds = float(ttl_seconds)
        self.max_items = int(max_items)
        self._lock = threading.RLock()
        self._items_by_user: Dict[int, Dict[str, Any]] = {}

    def publish(self, user_id: int, hwnd: Optional[int], window_title: str, elements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        numbered: List[Dict[str, Any]] = []
        seen_pts = set()
        for el in elements:
            x = int(el.get("x") or 0)
            y = int(el.get("y") or 0)
            if x <= 0 and y <= 0:
                continue
            pt_key = (x // 10, y // 10)
            if pt_key in seen_pts:
                continue
            seen_pts.add(pt_key)
            idx = len(numbered) + 1
            numbered.append(
                {
                    "number": idx,
                    "id": el.get("id") or f"el_{idx}",
                    "name": str(el.get("name") or "")[:100],
                    "role": str(el.get("role") or "Control"),
                    "x": x,
                    "y": y,
                    "rect": el.get("rect") or {},
                    "hwnd": hwnd or el.get("hwnd"),
                    "window_title": window_title,
                }
            )
            if len(numbered) >= self.max_items:
                break
        with self._lock:
            self._items_by_user[int(user_id)] = {
                "created_at": time.time(),
                "hwnd": hwnd,
                "window_title": window_title,
                "items": numbered,
            }
        return numbered

    def clear(self, user_id: int):
        with self._lock:
            self._items_by_user.pop(int(user_id), None)

    def get_active(self, user_id: int) -> List[Dict[str, Any]]:
        with self._lock:
            rec = self._items_by_user.get(int(user_id))
            if not rec:
                return []
            if (time.time() - rec["created_at"]) > self.ttl_seconds:
                self._items_by_user.pop(int(user_id), None)
                return []
            return list(rec["items"])

    def resolve_number(self, user_id: int, number: int) -> Optional[Dict[str, Any]]:
        for item in self.get_active(user_id):
            if int(item["number"]) == int(number):
                return dict(item)
        return None


class PreActionTargetGuard:
    """Verifies target stability & foreground window focus right before sending desktop input."""

    def verify_target(
        self,
        expected_hwnd: Optional[int],
        current_active_window: Dict[str, Any],
        expected_xy: Tuple[int, int],
        fresh_resolve: Optional[Dict[str, Any]] = None,
        tolerance_px: int = 32,
    ) -> Tuple[bool, str]:
        if current_active_window.get("sensitive"):
            return False, "Paused: sensitive password or security dialog is active."
        cur_hwnd = current_active_window.get("hwnd")
        if expected_hwnd and cur_hwnd and int(expected_hwnd) != int(cur_hwnd):
            return False, "Paused: active window focus changed before action."
        if fresh_resolve and fresh_resolve.get("found"):
            fx = int(fresh_resolve.get("x") or 0)
            fy = int(fresh_resolve.get("y") or 0)
            ex, ey = expected_xy
            if ex > 0 and ey > 0 and (abs(fx - ex) > tolerance_px or abs(fy - ey) > tolerance_px):
                return False, "Paused: UI target moved significantly since preview."
        return True, "verified"


class ScreenChangeDetector:
    def __init__(self):
        self._last_hash_by_user: Dict[int, str] = {}
        self._lock = threading.RLock()

    def check_changed(self, user_id: int, frame_hash: str) -> Dict[str, Any]:
        with self._lock:
            prev = self._last_hash_by_user.get(int(user_id))
            self._last_hash_by_user[int(user_id)] = frame_hash
            changed = (prev is None) or (prev != frame_hash)
            return {"changed": changed, "previous_hash": prev or "", "current_hash": frame_hash}


def requires_action_confirmation(action: str, label: str = "", shortcut: str = "") -> Tuple[bool, str]:
    act = str(action or "").lower()
    lbl = str(label or "").strip()
    if act in ("type", "fill_form", "consequential_voice"):
        return True, f"Confirm action: '{lbl or act}'"
    if act == "shortcut":
        if SAFE_SHORTCUTS_RE.match(str(shortcut or "").strip()):
            return False, "safe_navigation_shortcut"
        return True, f"Confirm keyboard shortcut '{shortcut}'"
    if act in ("click", "click_number"):
        if not lbl or lbl == "Control":
            return True, "Target label is unknown; confirmation required."
        if SENSITIVE_UI_LABELS_RE.search(lbl):
            return True, f"Target '{lbl}' appears sensitive; confirmation required."
        return False, "safe_labeled_control"
    return False, "non_destructive"
