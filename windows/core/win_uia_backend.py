"""
Adeet AI — Independent Windows UI Automation (UIA) & Window-Message Accessibility Backend
Enumerates visible UI controls, resolves natural-language targets (by name, role, or position),
and performs independent Invoke / Value / Scroll / SetFocus / WM_CHAR / BM_CLICK interactions
WITHOUT ever moving or altering the user's physical mouse cursor.
"""

import ctypes
from ctypes import wintypes
import re
import time
from typing import Any, Dict, List, Optional, Tuple


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


CLSID_CUIAutomation = GUID(0xFF48DBA4, 0x60EF, 0x4201, (ctypes.c_ubyte * 8)(0xAA, 0x87, 0x54, 0x10, 0x3E, 0xEF, 0x59, 0x4E))
IID_IUIAutomation = GUID(0x30CBE57D, 0xD9D0, 0x452A, (ctypes.c_ubyte * 8)(0xAB, 0x13, 0x7A, 0xC5, 0xAC, 0x48, 0x25, 0xEE))
IID_IInvoke = GUID(0xFB377FBE, 0x8EA6, 0x46D5, (ctypes.c_ubyte * 8)(0x9C, 0x73, 0x64, 0x99, 0x64, 0x2D, 0x30, 0x59))
IID_IValue = GUID(0xA94CD8B1, 0x0844, 0x4CD6, (ctypes.c_ubyte * 8)(0x9D, 0x2D, 0x64, 0x05, 0x37, 0xAB, 0x39, 0xE9))
IID_IScroll = GUID(0xB38B8077, 0x1FC3, 0x42A5, (ctypes.c_ubyte * 8)(0x8C, 0xAE, 0xD4, 0x0C, 0x22, 0x15, 0x05, 0x5A))
IID_IExpandCollapse = GUID(0x619BE086, 0x1F4E, 0x4EE4, (ctypes.c_ubyte * 8)(0xBA, 0xFA, 0x21, 0x01, 0x28, 0x73, 0x87, 0x30))
IID_ISelectionItem = GUID(0xA8EFA66A, 0x0FDA, 0x421A, (ctypes.c_ubyte * 8)(0x91, 0x94, 0x38, 0x02, 0x1F, 0x35, 0x78, 0xEA))
IID_IToggle = GUID(0x94CF8058, 0x9B8D, 0x4AB9, (ctypes.c_ubyte * 8)(0x8B, 0xFD, 0x4C, 0xD0, 0xA3, 0x3C, 0x8C, 0x70))

UIA_INVOKE_PATTERN = 10000
UIA_VALUE_PATTERN = 10002
UIA_SCROLL_PATTERN = 10004
UIA_EXPAND_COLLAPSE_PATTERN = 10005
UIA_SELECTION_ITEM_PATTERN = 10010
UIA_TOGGLE_PATTERN = 10015

CONTROL_TYPE_NAMES: Dict[int, str] = {
    50000: "Button",
    50001: "Calendar",
    50002: "CheckBox",
    50003: "ComboBox",
    50004: "Edit",
    50005: "Hyperlink",
    50006: "Image",
    50007: "ListItem",
    50008: "List",
    50009: "Menu",
    50010: "MenuBar",
    50011: "MenuItem",
    50012: "ProgressBar",
    50013: "RadioButton",
    50014: "ScrollBar",
    50015: "Slider",
    50016: "Spinner",
    50017: "StatusBar",
    50018: "Tab",
    50019: "TabItem",
    50020: "Text",
    50021: "ToolBar",
    50022: "ToolTip",
    50023: "Tree",
    50024: "TreeItem",
    50025: "Custom",
    50026: "Group",
    50027: "Thumb",
    50028: "DataGrid",
    50029: "DataItem",
    50030: "Document",
    50031: "SplitButton",
    50032: "Window",
    50033: "Pane",
}

SENSITIVE_TITLE_RE = re.compile(
    r"(windows security|credential manager|uac|user account control|password|passkey|"
    r"1password|bitwarden|keepass|lastpass|dashlane|sign in to|two-factor|otp\b|authenticator)",
    re.IGNORECASE,
)

WM_CHAR = 0x0102
WM_KEYDOWN = 0x0100
WM_SETTEXT = 0x000C
WM_VSCROLL = 0x0115
BM_CLICK = 0x00F5
VK_NEXT = 0x22
VK_PRIOR = 0x21
SB_LINEUP = 0
SB_LINEDOWN = 1
SB_PAGEUP = 2
SB_PAGEDOWN = 3

ole32 = ctypes.windll.ole32
oleaut32 = ctypes.windll.oleaut32
u32 = ctypes.windll.user32

oleaut32.SysAllocString.argtypes = [ctypes.c_wchar_p]
oleaut32.SysAllocString.restype = ctypes.c_void_p
oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]
oleaut32.SysFreeString.restype = None


def _vcall(obj_ptr: ctypes.c_void_p, idx: int, restype: Any, *argtypes: Any):
    vtbl = ctypes.cast(obj_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[idx])
    return lambda *args: fn(obj_ptr, *args)


def _release(ptr: Optional[ctypes.c_void_p]) -> None:
    if ptr and getattr(ptr, "value", None):
        try:
            _vcall(ptr, 2, ctypes.c_ulong)()
        except Exception:
            pass


def _create_uia() -> Optional[ctypes.c_void_p]:
    try:
        # 0 = COINIT_MULTITHREADED
        ole32.CoInitializeEx(None, 0)
    except Exception:
        pass
    uia = ctypes.c_void_p()
    hr = ole32.CoCreateInstance(
        ctypes.byref(CLSID_CUIAutomation),
        None,
        1 | 4,
        ctypes.byref(IID_IUIAutomation),
        ctypes.byref(uia),
    )
    return uia if hr == 0 and uia.value else None


def _get_window_title(hwnd: int) -> str:
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(512)
    u32.GetWindowTextW(hwnd, buf, 512)
    return (buf.value or "").strip()


def _enum_child_hwnds(parent_hwnd: int) -> List[Dict[str, Any]]:
    children: List[Dict[str, Any]] = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(chwnd: int, _lp: int) -> bool:
        if not u32.IsWindowVisible(chwnd):
            return True
        cls_buf = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(chwnd, cls_buf, 128)
        title = _get_window_title(chwnd)
        rect = wintypes.RECT()
        if u32.GetWindowRect(chwnd, ctypes.byref(rect)):
            w = int(rect.right - rect.left)
            h = int(rect.bottom - rect.top)
            if w > 4 and h > 4:
                children.append({
                    "hwnd": int(chwnd),
                    "class_name": cls_buf.value or "",
                    "name": title,
                    "rect": {
                        "left": int(rect.left),
                        "top": int(rect.top),
                        "right": int(rect.right),
                        "bottom": int(rect.bottom),
                        "width": w,
                        "height": h,
                        "cx": int((rect.left + rect.right) // 2),
                        "cy": int((rect.top + rect.bottom) // 2),
                    },
                })
        return len(children) < 80

    u32.EnumChildWindows(parent_hwnd, EnumProc(_cb), 0)
    return children


_IGNORED_SHELL_TITLES = {
    "Program Manager",
    "Windows Input Experience",
    "Default IME",
    "MSCTFIME UI",
    "NVIDIA GeForce Overlay",
}


def _is_adeet_window(title: str) -> bool:
    t = (title or "").strip()
    return t.startswith("AdeetAI_") or t.startswith("Adeet AI")


def list_external_window_hwnds(limit: int = 8) -> List[Tuple[int, str]]:
    """Lists visible non-minimized external app windows in top-to-bottom Z-order, excluding Adeet AI & sensitive windows."""
    results: List[Tuple[int, str]] = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(top_h: int, _lp: int) -> bool:
        if not u32.IsWindowVisible(top_h) or u32.IsIconic(top_h):
            return True
        t = _get_window_title(top_h)
        if not t or _is_adeet_window(t) or t in _IGNORED_SHELL_TITLES or SENSITIVE_TITLE_RE.search(t):
            return True
        r = wintypes.RECT()
        if u32.GetWindowRect(top_h, ctypes.byref(r)):
            if (r.right - r.left) >= 140 and (r.bottom - r.top) >= 90:
                results.append((int(top_h), t))
        return len(results) < limit

    u32.EnumWindows(EnumProc(_cb), 0)
    return results


def _pick_target_hwnd(window_title: Optional[str] = None, hwnd: Optional[int] = None) -> int:
    if hwnd:
        return int(hwnd)
    ext = list_external_window_hwnds(limit=12)
    if window_title:
        needle = window_title.strip().lower()
        for top_h, t in ext:
            if needle in t.lower():
                return top_h
        # Token fallback match if caller gave approximate app title
        w_toks = [tok for tok in re.findall(r"[a-z0-9]+", needle) if len(tok) > 2]
        for top_h, t in ext:
            tl = t.lower()
            if w_toks and any(tok in tl for tok in w_toks):
                return top_h

    # If the foreground window is an ordinary external app (not Adeet AI itself), use it
    fg = u32.GetForegroundWindow()
    if fg:
        t = _get_window_title(fg)
        if t and not _is_adeet_window(t) and t not in _IGNORED_SHELL_TITLES and not SENSITIVE_TITLE_RE.search(t):
            return int(fg)

    # Otherwise user is typing inside Adeet AI or no foreground -> target top external window!
    if ext:
        return ext[0][0]
    return 0


def inspect_window_elements(
    hwnd: Optional[int] = None,
    window_title: Optional[str] = None,
    limit: int = 220,
) -> Dict[str, Any]:
    """
    Enumerates visible UI controls inside the target window using Windows UI Automation
    plus native child HWND inspection. Ignores Adeet AI's own overlay & sensitive windows.
    Never moves the physical mouse cursor.
    """
    target_hwnd = _pick_target_hwnd(window_title=window_title, hwnd=hwnd)
    if not target_hwnd:
        return {"status": "error", "error": "No accessible ordinary target window found.", "elements": []}

    title = _get_window_title(target_hwnd)
    if SENSITIVE_TITLE_RE.search(title):
        return {"status": "blocked", "error": f"Blocked inspection of sensitive window '{title}'.", "elements": []}

    elements: List[Dict[str, Any]] = []
    uia = _create_uia()
    if uia:
        root_el = ctypes.c_void_p()
        cond = ctypes.c_void_p()
        arr = ctypes.c_void_p()
        try:
            hr_el = _vcall(uia, 6, ctypes.c_long, wintypes.HWND, ctypes.POINTER(ctypes.c_void_p))(target_hwnd, ctypes.byref(root_el))
            hr_c = _vcall(uia, 21, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(cond))
            if hr_el == 0 and root_el.value and hr_c == 0 and cond.value:
                hr_f = _vcall(root_el, 6, ctypes.c_long, ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(4, cond, ctypes.byref(arr))
                if hr_f == 0 and arr.value:
                    cnt = ctypes.c_int(0)
                    _vcall(arr, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_int))(ctypes.byref(cnt))
                    for idx in range(min(cnt.value, limit)):
                        item = ctypes.c_void_p()
                        if _vcall(arr, 4, ctypes.c_long, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(idx, ctypes.byref(item)) != 0 or not item.value:
                            continue
                        try:
                            ct = ctypes.c_int(0)
                            bstr_name = ctypes.c_void_p()
                            rect = wintypes.RECT()
                            nat_h = wintypes.HWND(0)
                            _vcall(item, 21, ctypes.c_long, ctypes.POINTER(ctypes.c_int))(ctypes.byref(ct))
                            _vcall(item, 23, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(bstr_name))
                            _vcall(item, 43, ctypes.c_long, ctypes.POINTER(wintypes.RECT))(ctypes.byref(rect))
                            try:
                                _vcall(item, 38, ctypes.c_long, ctypes.POINTER(wintypes.HWND))(ctypes.byref(nat_h))
                            except Exception:
                                nat_h = wintypes.HWND(0)
                            name = ctypes.wstring_at(bstr_name.value) if bstr_name.value else ""
                            if bstr_name.value:
                                oleaut32.SysFreeString(bstr_name)

                            w = int(rect.right - rect.left)
                            h = int(rect.bottom - rect.top)
                            ct_val = int(ct.value)
                            # Skip titlebar Chrome noise unless named meaningfully
                            if ct_val in (50010, 50037) and not name:
                                continue
                            if w <= 2 or h <= 2:
                                continue
                            elements.append({
                                "index": idx,
                                "name": name.strip(),
                                "control_type_id": ct_val,
                                "control_type": CONTROL_TYPE_NAMES.get(ct_val, f"Type_{ct_val}"),
                                "native_hwnd": int(nat_h.value) if nat_h.value else 0,
                                "top_hwnd": target_hwnd,
                                "rect": {
                                    "left": int(rect.left),
                                    "top": int(rect.top),
                                    "right": int(rect.right),
                                    "bottom": int(rect.bottom),
                                    "width": w,
                                    "height": h,
                                    "cx": int((rect.left + rect.right) // 2),
                                    "cy": int((rect.top + rect.bottom) // 2),
                                },
                            })
                        finally:
                            _release(item)
        finally:
            _release(arr)
            _release(cond)
            _release(root_el)
            _release(uia)

    # Supplement with Win32 child controls (native Edit/Button/ComboBox HWNDs)
    child_list = _enum_child_hwnds(target_hwnd)
    existing_rects = {(e["rect"]["cx"] // 8, e["rect"]["cy"] // 8) for e in elements}
    for ch in child_list:
        r = ch["rect"]
        cls_low = (ch.get("class_name") or "").lower()
        key = (r["cx"] // 8, r["cy"] // 8)
        # Attach native_hwnd to matching UIA element when coordinates overlap
        matched = False
        for el in elements:
            er = el["rect"]
            if abs(er["cx"] - r["cx"]) <= 12 and abs(er["cy"] - r["cy"]) <= 12:
                if not el.get("native_hwnd"):
                    el["native_hwnd"] = ch["hwnd"]
                if not el.get("class_name"):
                    el["class_name"] = ch.get("class_name", "")
                matched = True
        if not matched and key not in existing_rects:
            ctype = "Button" if "button" in cls_low else ("Edit" if "edit" in cls_low else ("ComboBox" if "combo" in cls_low else "Control"))
            elements.append({
                "index": -1,
                "name": ch.get("name", ""),
                "control_type_id": 50000 if ctype == "Button" else (50004 if ctype == "Edit" else 50025),
                "control_type": ctype,
                "native_hwnd": ch["hwnd"],
                "top_hwnd": target_hwnd,
                "class_name": ch.get("class_name", ""),
                "rect": r,
            })

    return {
        "status": "success",
        "hwnd": target_hwnd,
        "window_title": title,
        "elements": elements,
    }


def _score_element(el: Dict[str, Any], query: str, win_rect: Optional[Dict[str, int]] = None) -> float:
    q = (query or "").strip().lower()
    if not q:
        return 0.0
    name = (el.get("name") or "").lower()
    ctype = (el.get("control_type") or "").lower()
    rect = el.get("rect") or {}

    if name in {"minimize", "maximize", "close", "system"} and not any(w in q for w in ("minimize", "maximize", "close")):
        return -50.0

    score = 0.0
    tokens = [tok for tok in re.findall(r"[a-z0-9]+", q) if tok not in {"the", "a", "an", "on", "at", "in", "to", "into", "me", "my", "please", "just", "click", "explain", "show", "point", "select", "enter", "type"}]
    if name and q == name:
        score += 100.0
    elif name and any(w in name for w in tokens if len(w) > 1):
        matched_cnt = sum(1 for w in tokens if w in name)
        score += 30.0 + matched_cnt * 18.0
        if matched_cnt == len(tokens) and tokens:
            score += 25.0

    # Role matching (prefer Edit over ComboBox/Scrollable multi-line panel when typing into an input box)
    h_px = int(rect.get("height", 0) or 0)
    if any(k in q for k in ("button", "btn", "submit")) and ctype == "button":
        score += 16.0
    if any(k in q for k in ("input", "field", "box", "search", "text", "selected")) and ctype in {"edit", "document"}:
        score += 18.0
        if 12 <= h_px <= 72:
            score += 10.0  # Single-line text box vs multi-line scrollable text area
        if any(w in name for w in ("scroll", "panel", "log")) and not any(w in q for w in ("scroll", "panel", "log")):
            score -= 10.0
    if any(k in q for k in ("dropdown", "combo", "select")) and ctype in {"combobox", "menuitem", "list"}:
        score += 18.0
    if any(k in q for k in ("scroll", "area", "list", "log", "panel")) and ctype in {"document", "list", "pane", "edit"}:
        score += 16.0
        if h_px > 80:
            score += 6.0

    # Positional cues inside parent window bounds
    if win_rect and rect:
        mid_x = (win_rect.get("left", 0) + win_rect.get("right", 1000)) / 2.0
        mid_y = (win_rect.get("top", 0) + win_rect.get("bottom", 700)) / 2.0
        if ("right" in q) and rect.get("cx", 0) >= mid_x:
            score += 22.0
        elif ("left" in q) and rect.get("cx", 0) <= mid_x:
            score += 22.0
        if ("top" in q or "upper" in q) and rect.get("cy", 0) <= mid_y:
            score += 16.0
        elif ("bottom" in q or "lower" in q) and rect.get("cy", 0) >= mid_y:
            score += 16.0

    return score


def resolve_ui_target(
    query: str,
    hwnd: Optional[int] = None,
    window_title: Optional[str] = None,
) -> Dict[str, Any]:
    """Finds a matching accessible UI element or reports ambiguity clearly."""
    inspected = inspect_window_elements(hwnd=hwnd, window_title=window_title)
    if inspected.get("status") != "success":
        return inspected

    elements = inspected.get("elements") or []
    if not elements:
        return {
            "status": "not_found",
            "error": f"No accessible UI controls exposed in window '{inspected.get('window_title')}'.",
            "window_title": inspected.get("window_title"),
        }

    # Compute overall bounding frame
    lefts = [e["rect"]["left"] for e in elements]
    rights = [e["rect"]["right"] for e in elements]
    tops = [e["rect"]["top"] for e in elements]
    bottoms = [e["rect"]["bottom"] for e in elements]
    win_rect = {"left": min(lefts), "right": max(rights), "top": min(tops), "bottom": max(bottoms)}

    scored = [(round(_score_element(e, query, win_rect), 2), e) for e in elements]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    best_score, best_el = scored[0]

    if best_score < 16.0:
        return {
            "status": "ambiguous",
            "error": f"Could not confidently match '{query}' in '{inspected.get('window_title')}'.",
            "candidates": [{"name": e.get("name") or e.get("control_type"), "type": e.get("control_type"), "rect": e.get("rect")} for _, e in scored[:5]],
            "window_title": inspected.get("window_title"),
        }

    # Ambiguity check if two distinct non-header controls tie cleanly without a unique exact match
    if len(scored) > 1 and (best_score - scored[1][0]) <= 2.0:
        best_exact = (best_el.get("name") or "").strip().lower() == (query or "").strip().lower()
        second_exact = (scored[1][1].get("name") or "").strip().lower() == (query or "").strip().lower()
        if not best_exact or second_exact:
            return {
                "status": "ambiguous",
                "error": f"Multiple controls match '{query}'. Please clarify which one you want.",
                "candidates": [{"name": e.get("name") or e.get("control_type"), "type": e.get("control_type"), "rect": e.get("rect")} for _, e in scored[:3]],
                "window_title": inspected.get("window_title"),
            }

    return {
        "status": "success",
        "element": best_el,
        "confidence": best_score,
        "window_title": inspected.get("window_title"),
        "hwnd": inspected.get("hwnd"),
    }


def resolve_ui_element_at_point(
    x: int,
    y: int,
    hwnd: Optional[int] = None,
    window_title: Optional[str] = None,
    preferred_types: Optional[set] = None,
) -> Dict[str, Any]:
    """Resolves the innermost accessible UI element at screen coordinates (x, y) cleanly."""
    candidate_hwnds: List[int] = []
    if hwnd:
        candidate_hwnds.append(int(hwnd))
    elif window_title:
        insp = inspect_window_elements(window_title=window_title)
        if insp.get("status") == "success" and insp.get("hwnd"):
            candidate_hwnds.append(int(insp["hwnd"]))
    else:
        for h_item, _ in list_external_window_hwnds(limit=6):
            candidate_hwnds.append(int(h_item))

    interactive_types = {"button", "edit", "document", "combobox", "menuitem", "checkbox", "radiobutton", "hyperlink", "listitem", "tabitem"}
    pref_low = {p.lower() for p in preferred_types} if preferred_types else set()
    matches: List[Tuple[int, int, Dict[str, Any], Dict[str, Any]]] = []

    for h_val in candidate_hwnds:
        insp = inspect_window_elements(hwnd=h_val)
        if insp.get("status") != "success":
            continue
        for el in insp.get("elements") or []:
            nm = (el.get("name") or "").strip().lower()
            if nm in {"minimize", "maximize", "close", "system"}:
                continue
            r = el.get("rect") or {}
            if r.get("left", 0) <= x <= r.get("right", -1) and r.get("top", 0) <= y <= r.get("bottom", -1):
                ct = (el.get("control_type") or "").lower()
                area = max(1, int(r.get("width", 1)) * int(r.get("height", 1)))
                tier = 0 if (pref_low and ct in pref_low) else (1 if ct in interactive_types else 2)
                matches.append((tier, area, el, insp))
        if matches:
            break

    if not matches:
        return {"status": "not_found", "error": f"No accessible UI element at ({x}, {y})."}

    matches.sort(key=lambda item: (item[0], item[1]))
    _, _, best_el, best_insp = matches[0]
    return {
        "status": "success",
        "element": best_el,
        "confidence": 90.0,
        "window_title": best_insp.get("window_title"),
        "hwnd": best_insp.get("hwnd"),
    }


def _find_uia_item_by_index(top_hwnd: int, index: int, target_name: str, target_ct: int):
    """Creates a live MTA UIA handle + item pointer corresponding to the element."""
    uia = _create_uia()
    if not uia:
        return None, None
    root_el = ctypes.c_void_p()
    cond = ctypes.c_void_p()
    arr = ctypes.c_void_p()
    try:
        if _vcall(uia, 6, ctypes.c_long, wintypes.HWND, ctypes.POINTER(ctypes.c_void_p))(top_hwnd, ctypes.byref(root_el)) != 0:
            _release(uia)
            return None, None
        if _vcall(uia, 21, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(cond)) != 0:
            _release(root_el)
            _release(uia)
            return None, None
        if _vcall(root_el, 6, ctypes.c_long, ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(4, cond, ctypes.byref(arr)) != 0 or not arr.value:
            _release(cond)
            _release(root_el)
            _release(uia)
            return None, None
        cnt = ctypes.c_int(0)
        _vcall(arr, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_int))(ctypes.byref(cnt))
        found_item = None
        if 0 <= index < cnt.value:
            cand = ctypes.c_void_p()
            if _vcall(arr, 4, ctypes.c_long, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(index, ctypes.byref(cand)) == 0 and cand.value:
                ct_c = ctypes.c_int(0)
                b_c = ctypes.c_void_p()
                _vcall(cand, 21, ctypes.c_long, ctypes.POINTER(ctypes.c_int))(ctypes.byref(ct_c))
                _vcall(cand, 23, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(b_c))
                nm_c = ctypes.wstring_at(b_c.value) if b_c.value else ""
                if b_c.value:
                    oleaut32.SysFreeString(b_c)
                if (not target_ct or ct_c.value == target_ct) and (not target_name or nm_c.strip() == target_name.strip()):
                    found_item = cand
                else:
                    _release(cand)
        if not found_item:
            for idx in range(cnt.value):
                cand = ctypes.c_void_p()
                if _vcall(arr, 4, ctypes.c_long, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(idx, ctypes.byref(cand)) != 0 or not cand.value:
                    continue
                ct = ctypes.c_int(0)
                bstr = ctypes.c_void_p()
                _vcall(cand, 21, ctypes.c_long, ctypes.POINTER(ctypes.c_int))(ctypes.byref(ct))
                _vcall(cand, 23, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(bstr))
                nm = ctypes.wstring_at(bstr.value) if bstr.value else ""
                if bstr.value:
                    oleaut32.SysFreeString(bstr)
                if (not target_ct or ct.value == target_ct) and nm.strip() == target_name.strip():
                    found_item = cand
                    break
                _release(cand)
        return uia, found_item
    finally:
        _release(arr)
        _release(cond)
        _release(root_el)


def invoke_accessible_element(element: Dict[str, Any]) -> Dict[str, Any]:
    """
    Independently activates a UI control (Button, Link, MenuItem, ComboBox, CheckBox, Tab)
    using UIA Invoke/Toggle/ExpandCollapse/SelectionItem or BM_CLICK. NEVER moves the physical mouse.
    """
    top_hwnd = int(element.get("top_hwnd") or 0)
    nat_hwnd = int(element.get("native_hwnd") or 0)
    idx = int(element.get("index", -1))
    name = element.get("name", "")
    ct = int(element.get("control_type_id", 0))

    uia, item = _find_uia_item_by_index(top_hwnd, idx, name, ct) if top_hwnd else (None, None)
    try:
        if item and item.value:
            # 1. InvokePattern
            pat = ctypes.c_void_p()
            if _vcall(item, 14, ctypes.c_long, ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(UIA_INVOKE_PATTERN, ctypes.byref(IID_IInvoke), ctypes.byref(pat)) == 0 and pat.value:
                hr = _vcall(pat, 3, ctypes.c_long)()
                _release(pat)
                if hr == 0:
                    time.sleep(0.05)
                    return {"status": "success", "method": "UIA_Invoke"}
            # 2. ExpandCollapsePattern (Dropdowns/Menus)
            pat_ec = ctypes.c_void_p()
            if _vcall(item, 14, ctypes.c_long, ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(UIA_EXPAND_COLLAPSE_PATTERN, ctypes.byref(IID_IExpandCollapse), ctypes.byref(pat_ec)) == 0 and pat_ec.value:
                hr = _vcall(pat_ec, 3, ctypes.c_long)()  # Expand()
                _release(pat_ec)
                if hr == 0:
                    return {"status": "success", "method": "UIA_Expand"}
            # 3. TogglePattern (CheckBoxes)
            pat_tg = ctypes.c_void_p()
            if _vcall(item, 14, ctypes.c_long, ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(UIA_TOGGLE_PATTERN, ctypes.byref(IID_IToggle), ctypes.byref(pat_tg)) == 0 and pat_tg.value:
                hr = _vcall(pat_tg, 3, ctypes.c_long)()
                _release(pat_tg)
                if hr == 0:
                    return {"status": "success", "method": "UIA_Toggle"}
            # 4. SelectionItemPattern (Tabs/ListItems)
            pat_sel = ctypes.c_void_p()
            if _vcall(item, 14, ctypes.c_long, ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(UIA_SELECTION_ITEM_PATTERN, ctypes.byref(IID_ISelectionItem), ctypes.byref(pat_sel)) == 0 and pat_sel.value:
                hr = _vcall(pat_sel, 3, ctypes.c_long)()
                _release(pat_sel)
                if hr == 0:
                    return {"status": "success", "method": "UIA_Select"}
    finally:
        _release(item)
        _release(uia)

    # 5. Native Win32 BM_CLICK fallback (still zero physical mouse movement!)
    if nat_hwnd and "button" in (element.get("control_type") or "").lower():
        u32.PostMessageW(nat_hwnd, BM_CLICK, 0, 0)
        time.sleep(0.05)
        return {"status": "success", "method": "Win32_BM_CLICK"}

    return {
        "status": "unsupported_independent_input",
        "error": (
            f"Control '{name or element.get('control_type')}' does not expose independent UI Automation "
            "or accessible activation. Adeet AI pointed to it without touching your physical mouse."
        ),
    }


def type_into_accessible_element(element: Dict[str, Any], text: str) -> Dict[str, Any]:
    """
    Independently enters text into an accessible Edit/Document/Input element via
    UIA ValuePattern::SetValue, native HWND WM_CHAR, or UIA SetFocus + Unicode keyboard messages.
    NEVER moves or uses the user's physical mouse cursor.
    """
    top_hwnd = int(element.get("top_hwnd") or 0)
    nat_hwnd = int(element.get("native_hwnd") or 0)
    idx = int(element.get("index", -1))
    name = element.get("name", "")
    ct = int(element.get("control_type_id", 0))

    # 1. Try UIA ValuePattern::SetValue first (works cleanly on WPF/UWP/Win32/Browser UIA inputs)
    uia, item = _find_uia_item_by_index(top_hwnd, idx, name, ct) if top_hwnd else (None, None)
    focus_ok = False
    try:
        if item and item.value:
            pat_val = ctypes.c_void_p()
            if _vcall(item, 14, ctypes.c_long, ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(UIA_VALUE_PATTERN, ctypes.byref(IID_IValue), ctypes.byref(pat_val)) == 0 and pat_val.value:
                vb = oleaut32.SysAllocString(text)
                hr_v = _vcall(pat_val, 3, ctypes.c_long, ctypes.c_void_p)(vb)
                oleaut32.SysFreeString(vb)
                _release(pat_val)
                if hr_v == 0:
                    return {"status": "success", "method": "UIA_SetValue"}
            # Focus element independently via UIA SetFocus()
            if _vcall(item, 3, ctypes.c_long)() == 0:
                focus_ok = True
    finally:
        _release(item)
        _release(uia)

    cls_name = (element.get("class_name") or "").strip()
    is_modern_xaml_edit = cls_name in {"RichEditD2DPT", "Windows.UI.Input.InputSite.WindowClass"} or "microsoft.ui." in cls_name.lower()

    # 2. Native child HWND WM_CHAR posting (works on Win32 Edit/Qt widgets, zero mouse!)
    if nat_hwnd and nat_hwnd != top_hwnd and not is_modern_xaml_edit:
        for ch in text:
            u32.PostMessageW(nat_hwnd, WM_CHAR, ord(ch), 1)
        return {"status": "success", "method": "Win32_Child_WM_CHAR"}

    # 3. Direct UIA SetFocus + Unicode keyboard-only injection for Win11 Notepad/Browser/UWP controls
    if top_hwnd and focus_ok:
        time.sleep(0.04)
        sent = _send_keyboard_unicode_only(text)
        if sent > 0:
            return {"status": "success", "method": "UIA_SetFocus_Keyboard"}
        if not is_modern_xaml_edit:
            for ch in text:
                u32.PostMessageW(top_hwnd, WM_CHAR, ord(ch), 1)
            return {"status": "success", "method": "UIA_SetFocus_WM_CHAR"}

    return {
        "status": "unsupported_independent_input",
        "error": (
            f"Target '{name or element.get('control_type')}' ({cls_name or 'UIA'}) could not accept independent text entry "
            "in the current desktop state without moving your physical cursor."
        ),
    }


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KB_UNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("pad", ctypes.c_ubyte * 32)]


class _KB_EVENT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _KB_UNION)]


def _send_keyboard_unicode_only(text: str) -> int:
    """Sends keyboard-only Unicode events (INPUT_KEYBOARD=1); NEVER touches physical cursor."""
    if not text:
        return 0
    evs = []
    for ch in text:
        code = ord(ch)
        if ch == "\n":
            evs.append(_KB_EVENT(1, _KB_UNION(ki=_KEYBDINPUT(0x0D, 0, 0, 0, 0))))
            evs.append(_KB_EVENT(1, _KB_UNION(ki=_KEYBDINPUT(0x0D, 0, 0x0002, 0, 0))))
        else:
            evs.append(_KB_EVENT(1, _KB_UNION(ki=_KEYBDINPUT(0, code, 0x0004, 0, 0))))
            evs.append(_KB_EVENT(1, _KB_UNION(ki=_KEYBDINPUT(0, code, 0x0006, 0, 0))))
    arr = (_KB_EVENT * len(evs))(*evs)
    return int(u32.SendInput(len(evs), arr, ctypes.sizeof(_KB_EVENT)))


_VK_MAP = {
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "f4": 0x73, "f5": 0x74,
}


def send_keyboard_shortcut_only(keys: List[str]) -> Dict[str, Any]:
    """Dispatches keyboard-only shortcut via SendInput(INPUT_KEYBOARD=1); never touches physical mouse."""
    vks = []
    for k in keys or []:
        kl = str(k).strip().lower()
        if kl in _VK_MAP:
            vks.append(_VK_MAP[kl])
        elif len(kl) == 1 and kl.isalnum():
            vks.append(ord(kl.upper()))
    if not vks:
        return {"status": "error", "error": "No valid keys supplied."}
    evs = [_KB_EVENT(1, _KB_UNION(ki=_KEYBDINPUT(vk, 0, 0, 0, 0))) for vk in vks]
    evs += [_KB_EVENT(1, _KB_UNION(ki=_KEYBDINPUT(vk, 0, 0x0002, 0, 0))) for vk in reversed(vks)]
    arr = (_KB_EVENT * len(evs))(*evs)
    sent = int(u32.SendInput(len(evs), arr, ctypes.sizeof(_KB_EVENT)))
    if sent > 0:
        return {"status": "success", "method": "Keyboard_Shortcut"}
    return {
        "status": "unsupported_independent_input",
        "error": "OS keyboard dispatch unavailable in the current locked/background desktop session.",
    }


def arrange_desktop_windows(mode: str = "tile", max_windows: int = 4) -> Dict[str, Any]:
    """Arranges visible non-sensitive desktop windows cleanly via SetWindowPos without moving the cursor."""
    wins: List[Tuple[int, str]] = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: int, _lp: int) -> bool:
        if not u32.IsWindowVisible(hwnd) or u32.IsIconic(hwnd):
            return True
        t = _get_window_title(hwnd)
        if not t or SENSITIVE_TITLE_RE.search(t):
            return True
        if t.startswith("AdeetAI_") or t in {"Program Manager", "Windows Input Experience"}:
            return True
        r = wintypes.RECT()
        if u32.GetWindowRect(hwnd, ctypes.byref(r)):
            if (r.right - r.left) >= 220 and (r.bottom - r.top) >= 160:
                wins.append((int(hwnd), t))
        return True

    u32.EnumWindows(EnumProc(_cb), 0)
    targets = wins[:max(1, min(max_windows, len(wins)))]
    if not targets:
        return {"status": "error", "error": "No visible desktop windows found to arrange."}

    wa = wintypes.RECT()
    u32.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0)  # SPI_GETWORKAREA
    wx, wy = int(wa.left), int(wa.top)
    ww, wh = max(800, int(wa.right - wa.left)), max(500, int(wa.bottom - wa.top))

    arranged: List[Dict[str, Any]] = []
    n = len(targets)
    if (mode or "").lower() == "cascade":
        cw, ch = int(ww * 0.72), int(wh * 0.75)
        for i, (hw, title) in enumerate(targets):
            u32.ShowWindow(hw, 9)  # SW_RESTORE
            px, py = wx + 32 * i, wy + 28 * i
            u32.SetWindowPos(hw, 0, px, py, cw, ch, 0x0004)  # SWP_NOZORDER
            arranged.append({"hwnd": hw, "title": title, "rect": [px, py, cw, ch]})
    else:
        cols = 2 if n >= 2 else 1
        rows = (n + 1) // 2 if cols == 2 else 1
        col_w = ww // cols
        row_h = wh // rows
        for i, (hw, title) in enumerate(targets):
            c = i % cols
            r_idx = i // cols
            px, py = wx + c * col_w, wy + r_idx * row_h
            u32.ShowWindow(hw, 9)
            u32.SetWindowPos(hw, 0, px, py, col_w, row_h, 0x0004)
            arranged.append({"hwnd": hw, "title": title, "rect": [px, py, col_w, row_h]})

    return {"status": "success", "mode": mode, "arranged_count": len(arranged), "windows": arranged}


def scroll_accessible_element(element: Optional[Dict[str, Any]], amount: int = -300, hwnd: Optional[int] = None) -> Dict[str, Any]:
    """
    Independently scrolls an accessible container or window using UIA ScrollPattern or
    WM_VSCROLL / VK_NEXT window messages. NEVER moves or uses the user's physical mouse cursor.
    """
    target_top = int((element or {}).get("top_hwnd") or _pick_target_hwnd(hwnd=hwnd) or 0)
    nat_hwnd = int((element or {}).get("native_hwnd") or 0)
    scrolling_down = int(amount) < 0

    if element and target_top:
        uia, item = _find_uia_item_by_index(target_top, int(element.get("index", -1)), element.get("name", ""), int(element.get("control_type_id", 0)))
        try:
            if item and item.value:
                pat_sc = ctypes.c_void_p()
                if _vcall(item, 14, ctypes.c_long, ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(UIA_SCROLL_PATTERN, ctypes.byref(IID_IScroll), ctypes.byref(pat_sc)) == 0 and pat_sc.value:
                    # ScrollAmount: NoAmount=2, LargeIncrement=1, LargeDecrement=0
                    vert_amt = 1 if scrolling_down else 0
                    hr_s = _vcall(pat_sc, 3, ctypes.c_long, ctypes.c_int, ctypes.c_int)(2, vert_amt)
                    _release(pat_sc)
                    if hr_s == 0:
                        return {"status": "success", "method": "UIA_Scroll"}
                _vcall(item, 3, ctypes.c_long)()  # SetFocus for message scroll fallback
        finally:
            _release(item)
            _release(uia)

    msg_hwnd = nat_hwnd or target_top
    if msg_hwnd:
        sb_cmd = SB_PAGEDOWN if scrolling_down else SB_PAGEUP
        u32.PostMessageW(msg_hwnd, WM_VSCROLL, sb_cmd, 0)
        vk = VK_NEXT if scrolling_down else VK_PRIOR
        u32.PostMessageW(msg_hwnd, WM_KEYDOWN, vk, 0)
        return {"status": "success", "method": "Win32_WM_VSCROLL"}

    return {
        "status": "unsupported_independent_input",
        "error": "No scrollable accessible target window available for independent scrolling.",
    }
