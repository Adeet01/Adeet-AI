"""
Adeet AI — Chat Mode Natural-Language Independent Cursor & Desktop Automation Executor
Handles natural references ("click that", "show me where to click", "explain this search box",
"point at the right button", "don't click, just show me", "enter hello into test input")
through the shared independent virtual cursor and Windows UI Automation engine.
"""

import json
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from core.desktop_pointer import (
    desktop_control_service,
    get_virtual_bounds,
    list_visible_windows,
)
from core.win_uia_backend import inspect_window_elements

DESKTOP_INTENT_PATTERNS = [
    r"\bopen\s+(?:notepad|calculator|calc|paint|mspaint|file\s+explorer|explorer|chrome|edge|browser|settings|word|vs\s*code|vscode|wordpad|snipping\s*tool|[a-z0-9_.\-]+\.exe)\b",
    r"\bopen\s+(?:that|this|the)\s+menu\b",
    r"\b(?:arrange|tile|cascade)\s+(?:these|the|all|my)?\s*windows?\b",
    r"\bplay\s+(?:my\s+)?(?:study\s+)?music\b",
    r"\b(?:write|draft|compose)\s+(?:an?\s+)?email\s+to\b",
    r"\b(?:create|write|make)\s+(?:a\s+)?(?:study\s+)?document\b",
    r"\b(?:take\s+(?:a\s+)?screenshot|capture\s+(?:the\s+)?screen|what(?:'s|\s+is)\s+on\s+(?:my\s+)?screen|explain\s+what\s+(?:is\s+)?visible|look\s+at\s+(?:my\s+)?screen)\b",
    r"\b(?:move|keep|hold|stay|leave|use)\s+(?:(?:your|the|ai)\s+)?(?:mouse|pointer|cursor)\b",
    r"\bcontrol\s+(?:the|my)\s+(?:desktop|screen|pc|computer)\b",
    r"\b(?:point\s+(?:at|to)|show\s+me\s+(?:where|what|the)|highlight\s+[a-z0-9_\"']+)\b",
    r"\b(?:explain(?:\s+me)?\s+(?:this|that|the|[a-z0-9_\"']+)|what\s+does\s+(?:this|that|[a-z0-9_\"']+)\s+(?:button|field|box|input|dropdown|menu|option|control)?\s*do)\b",
    r"\b(?:left[\s\-]?click|right[\s\-]?click|double[\s\-]?click|click\s+(?:at|on|the|this|that|it|[a-z0-9_\"']+))\b",
    r"\bselect\s+(?:this|that|the)\s+(?:option|item|dropdown|menu)\b",
    r"\bscroll\s+(?:up|down|through|to)\b",
    r"\b(?:enter|type)\s+[\"']?.+?[\"']?\s+(?:into|in|on)\b",
    r"\b(?:enter|type)\s+[\"'][^\"']+[\"']",
    r"\b(?:press|hit|send)\s+(?:ctrl|alt|win|shift|enter|tab|escape|esc)\b",
]
DESKTOP_INTENT_RE = re.compile("|".join(DESKTOP_INTENT_PATTERNS), re.IGNORECASE)
NON_EXEC_CODE_QUESTION_RE = re.compile(
    r"\b(write\s+(?:a\s+)?(?:python|js|code|script)|how\s+(?:do|to|does)|tutorial|example\s+code)\b",
    re.IGNORECASE,
)


def is_chat_desktop_intent(message: str) -> bool:
    txt = (message or "").strip()
    if not txt or NON_EXEC_CODE_QUESTION_RE.search(txt):
        return False
    return bool(DESKTOP_INTENT_RE.search(txt))


def _is_no_click_instruction(low: str) -> bool:
    return any(
        phrase in low
        for phrase in (
            "don't click",
            "do not click",
            "without clicking",
            "just show",
            "show me where",
            "explain ",
            "what does ",
            "point at",
            "point to",
            "highlight ",
            "move your cursor",
            "move cursor",
            "move the cursor",
            "move ai cursor",
        )
    )


def _extract_target_phrase(message: str) -> str:
    msg = (message or "").strip().rstrip("?.!")
    # Quoted typing phrasing: "enter hello into the test input" -> target is after "into/in/on"
    m_into = re.search(r"\b(?:into|in|on)\s+(?:the\s+)?(.+)$", msg, re.IGNORECASE)
    if m_into and any(k in msg.lower() for k in ("enter ", "type ")):
        return m_into.group(1).strip()

    # Strip leading verb phrase cleanly to isolate target descriptor
    cleaned = re.sub(
        r"^(?:please\s+)?(?:show\s+me\s+(?:where\s+to\s+click\s*(?:for|on|is)?|the)?|explain(?:\s+me)?|what\s+does|point\s+(?:at|to)|highlight|move\s+(?:your|the|ai)\s+(?:mouse|pointer|cursor)\s+(?:to|over|at)?|double[\s\-]?click|right[\s\-]?click|click(?:\s+on)?|open|select)\s*",
        "",
        msg,
        flags=re.IGNORECASE,
    ).strip()
    cleaned = re.sub(r"^(?:the|an?)\s+", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s+\bfor\s+\d+(?:\.\d+)?\s*(?:s|sec|secs|second|seconds)\b.*$", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r",?\s*(?:but\s+)?(?:don'?t|do\s+not)\s+click.*$", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s+do$", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s+is$", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned


def _zone_coords(low: str) -> Optional[tuple]:
    vx, vy, vw, vh = get_virtual_bounds()
    if any(k in low for k in ("top left", "top-left", "upper left")):
        return (vx + int(vw * 0.22), vy + int(vh * 0.22))
    if any(k in low for k in ("top right", "top-right", "upper right")):
        return (vx + int(vw * 0.78), vy + int(vh * 0.22))
    if any(k in low for k in ("bottom left", "bottom-left", "lower left")):
        return (vx + int(vw * 0.22), vy + int(vh * 0.78))
    if any(k in low for k in ("bottom right", "bottom-right", "lower right")):
        return (vx + int(vw * 0.78), vy + int(vh * 0.78))
    if "center" in low or "middle" in low:
        return (vx + vw // 2, vy + vh // 2)
    return None


def _parse_deterministic_steps(message: str) -> List[Dict[str, Any]]:
    """Parses unambiguous natural-language virtual cursor & UIA instructions reliably."""
    msg = (message or "").strip()
    low = msg.lower()
    steps: List[Dict[str, Any]] = []

    m_dur = re.search(r"\bfor\s+(\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)\b", low)
    hold_secs = min(60.0, max(0.2, float(m_dur.group(1)))) if m_dur else 0.0
    def _with_hold(step_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if hold_secs > 0 and step_list:
            step_list.append({"action": "wait", "seconds": hold_secs})
        return step_list

    no_click = _is_no_click_instruction(low)
    is_explain = ("explain" in low) or ("what does" in low)

    # 1. Explain target without clicking ("explain this search box", "explain that button", "what does this button do?")
    if is_explain:
        tgt = _extract_target_phrase(msg)
        steps.append({"action": "explain", "target": tgt})
        return _with_hold(steps)

    # Compound multi-action instructions (e.g. "Move mouse to 300 300 and type Hello") route to LLM planner
    if " and " in low and any(v in low for v in (" type ", " enter ", " scroll ", " press ", " click ")) and not no_click:
        return steps

    # 2. Coordinate move/point/highlight explicit ("move cursor to 300 400", "highlight 420 280, don't click", "move there to 400 300 for 10 seconds")
    m_coord = re.search(r"\b(double[\s\-]?click|right[\s\-]?click|click|highlight|point(?:\s+at|\s+to)?|move(?:\s+your|\s+the|\s+ai)?(?:\s+pointer|\s+mouse|\s+cursor)?(?:\s+there|\s+here|\s+to)?)\b[^0-9\n]*?(\d{1,4})\s*[, ]\s*(\d{1,4})", low)
    if m_coord:
        verb = m_coord.group(1)
        x, y = int(m_coord.group(2)), int(m_coord.group(3))
        if no_click or "highlight" in verb or "point" in verb or "move" in verb:
            act_c = "highlight" if "highlight" in verb else ("point" if ("point" in verb or no_click) else "move")
            steps.append({"action": act_c, "x": x, "y": y})
        elif "double" in verb:
            steps.append({"action": "double_click", "x": x, "y": y})
        elif "right" in verb:
            steps.append({"action": "right_click", "x": x, "y": y})
        else:
            steps.append({"action": "click", "x": x, "y": y})
        return _with_hold(steps)

    # 2b. Arrange windows ("arrange these windows" / "tile windows")
    if re.search(r"\b(?:arrange|tile|cascade)\s+(?:these|the|all|my)?\s*windows?\b", low):
        layout = "cascade" if "cascade" in low else "tile"
        steps.append({"action": "arrange_windows", "mode": layout})
        return steps

    # 2c. Open Chrome/Edge/browser & search or navigate
    m_bsearch = re.search(r"\bopen\s+(chrome|edge|browser)\s+and\s+(?:search(?:\s+for)?|look\s+up|google)\s+(.+)$", msg, re.IGNORECASE)
    if m_bsearch:
        br = m_bsearch.group(1).lower()
        q = urllib.parse.quote_plus(m_bsearch.group(2).strip().rstrip(".?!"))
        steps.append({"action": "open_url", "app": br if br != "browser" else "edge", "url": f"https://www.google.com/search?q={q}"})
        return steps

    m_url = re.search(r"\b(?:open|navigate\s+to|go\s+to)\b.*\b(https?://[^\s]+)", msg, re.IGNORECASE)
    if m_url:
        br = "chrome" if "chrome" in low else ("edge" if "edge" in low else "default")
        steps.append({"action": "open_url", "app": br, "url": m_url.group(1).rstrip(".,)")})
        return steps

    if re.search(r"\bplay\s+(?:my\s+)?(?:study\s+)?music\b", low):
        steps.append({"action": "open_url", "app": "default", "url": "https://www.youtube.com/results?search_query=study+music"})
        return steps

    # 2d. Create a document / study document
    m_doc = re.search(r"\b(?:create|write|make)\s+(?:a\s+)?(?:(study)\s+)?document(?:\s+(?:about|on|for)\s+(.+))?$", msg, re.IGNORECASE)
    if m_doc:
        topic = (m_doc.group(2) or ("Study Notes" if m_doc.group(1) else "Document")).strip().rstrip(".")
        steps.append({"action": "create_document", "title": topic, "content": f"# {topic}\n\nPrepared by Adeet AI Desktop Assistant.\n"})
        return steps

    # 2e. Draft an email safely (never sends without confirmation)
    m_mail = re.search(r"\b(?:write|draft|compose)\s+(?:an?\s+)?email\s+to\s+(.+?)(?:\s+(?:about|regarding|saying)\s+(.+))?$", msg, re.IGNORECASE)
    if m_mail:
        recip = m_mail.group(1).strip().rstrip(".")
        about = (m_mail.group(2) or "Quick Follow-up").strip().rstrip(".")
        steps.append({"action": "draft_email", "recipient": recip, "title": about[:60], "content": f"Dear {recip},\n\nRegarding: {about}\n\nBest regards,\nAdeet"})
        return steps

    # 2f. Keep / hold / stay cursor there for N seconds
    if re.search(r"\b(?:keep|hold|stay|leave)\s+(?:(?:your|the|ai)\s+)?(?:mouse|pointer|cursor)\b", low):
        dur = hold_secs if hold_secs > 0 else 5.0
        return [{"action": "wait", "seconds": dur}]

    # 3. Point / Show me where to click / Highlight only / Move cursor to target element or quadrant
    if no_click or re.search(r"\bmove\s+(?:(?:your|the|ai)\s+)?(?:mouse|pointer|cursor)\b", low):
        zc = _zone_coords(low)
        if zc:
            steps.append({"action": "move", "x": zc[0], "y": zc[1]})
            return _with_hold(steps)
        tgt = _extract_target_phrase(msg)
        act_name = "highlight" if "highlight" in low else ("move" if ("move " in low and "show" not in low) else "point")
        if not tgt and desktop_control_service.last_target:
            return _with_hold([{"action": act_name, "target": "that"}])
        if not tgt:
            # Generic "Show me where to click." -> let planner/vision inspect controls or resolve primary button cleanly
            return steps
        if tgt.lower() in {"there", "here"} and not desktop_control_service.last_target:
            vx, vy, vw, vh = get_virtual_bounds()
            steps.append({"action": "move", "x": vx + int(vw * 0.65), "y": vy + int(vh * 0.42)})
            return _with_hold(steps)
        steps.append({"action": act_name, "target": tgt})
        return _with_hold(steps)

    # 4. Text entry ("enter hello into the test input" / "type hello into search box")
    m_type = re.search(r"\b(?:enter|type)\s+[\"']([^\"']+)[\"'](?:\s+(?:into|in|on)\s+(?:the\s+)?(.+))?", msg, re.IGNORECASE)
    if not m_type:
        m_type = re.search(r"\b(?:enter|type)\s+(.+?)\s+(?:into|in|on)\s+(?:the\s+)?(.+)$", msg, re.IGNORECASE)
    if m_type:
        typed_val = m_type.group(1).strip()
        tgt = (m_type.group(2) or "input").strip().rstrip(".")
        if typed_val:
            steps.append({"action": "type_text", "text": typed_val, "target": tgt})
            return steps

    # 5. Open safe desktop app ("open notepad", "open file explorer", "open settings")
    m_open = re.search(
        r"\bopen\s+(notepad|calculator|calc|paint|mspaint|file\s+explorer|explorer|chrome|edge|browser|settings|word|vs\s*code|vscode|wordpad|snipping\s*tool)\b",
        low,
    )
    if m_open:
        steps.append({"action": "open_app", "app": m_open.group(1)})
        return steps

    # 6. Click / Select / Open menu by natural target ("click that", "click the blue test button", "open that menu", "select this option")
    m_click = re.search(r"\b(double[\s\-]?click|right[\s\-]?click|click|select|open)\b\s+(?:on\s+)?(?:the\s+)?(.+)$", msg, re.IGNORECASE)
    if m_click:
        verb = m_click.group(1).lower()
        tgt = m_click.group(2).strip().rstrip(".")
        act = "double_click" if "double" in verb else ("right_click" if "right" in verb else "click")
        steps.append({"action": act, "target": tgt})
        return steps

    # 7. Scroll ("scroll down" / "scroll up")
    m_scroll = re.search(r"\bscroll\s+(up|down)\b", low)
    if m_scroll:
        amt = 360 if m_scroll.group(1) == "up" else -360
        steps.append({"action": "scroll", "amount": amt})

    return steps


def _extract_json_plan(text: str) -> Optional[Dict[str, Any]]:
    if not text:
        return None
    for block in re.findall(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE):
        try:
            obj = json.loads(block.strip())
            if isinstance(obj, dict) and ("steps" in obj or "action" in obj):
                return obj
        except Exception:
            pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(text[start:end + 1])
            if isinstance(obj, dict) and ("steps" in obj or "action" in obj):
                return obj
        except Exception:
            pass
    return None


def execute_chat_desktop_task(
    message: str,
    ai_engine: Any,
    user: Dict[str, Any],
    history: Optional[List[Dict[str, str]]] = None,
    dry_run: bool = False,
    target_hwnd: Optional[int] = None,
    target_window_title: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes natural-language virtual cursor pointing, highlighting, explanation,
    clicking, typing, scrolling, or screenshot inspection in Chat mode through the shared service.
    """
    ok_lock, lock_err = desktop_control_service.acquire_mode_session("chat")
    if not ok_lock:
        return {
            "status": "busy",
            "reply": lock_err or "AI Virtual Cursor is busy.",
            "provider": "Shared Independent Virtual Cursor",
            "model": "arbitration",
            "desktop_actions": [],
            "desktop_control": desktop_control_service.get_state(),
        }

    executed_logs: List[Dict[str, Any]] = []
    try:
        low = (message or "").lower()
        wants_screenshot_only = any(
            k in low
            for k in (
                "take a screenshot",
                "capture screen",
                "what is on my screen",
                "what's on my screen",
                "explain what is visible",
                "look at my screen",
            )
        )

        # Capture visual context only when helpful/requested; avoid unnecessary screenshots if UIA deterministic action matches cleanly
        steps = _parse_deterministic_steps(message)
        inspected = inspect_window_elements(hwnd=target_hwnd, window_title=target_window_title)
        elements_summary = [
            {"name": e.get("name") or e.get("control_type"), "type": e.get("control_type"), "rect": e.get("rect")}
            for e in (inspected.get("elements") or [])[:20]
        ]

        if wants_screenshot_only:
            cap_res = desktop_control_service.execute_action("capture_screen", include_image=True, dry_run=dry_run, caller_mode="chat")
            if cap_res.get("status") in ("blocked", "denied", "stopped", "busy"):
                return {
                    "status": cap_res.get("status"),
                    "reply": cap_res.get("error") or "Screen capture blocked.",
                    "provider": "Shared Independent Virtual Cursor",
                    "model": "safety-gate",
                    "desktop_actions": [cap_res],
                    "desktop_control": desktop_control_service.get_state(),
                }
            executed_logs.append({"action": "capture_screen", "status": cap_res.get("status"), "detail": f"{cap_res.get('width', '?')}x{cap_res.get('height', '?')}"})
            wins = list_visible_windows(limit=12)
            win_summary = ", ".join(w["title"] for w in wins[:8] if w.get("title")) or "Desktop"
            ai_res = ai_engine.generate_response(
                f"User asked: {message}\nVisible windows: {win_summary}.\nVisible accessible controls in active window '{inspected.get('window_title', '')}': {json.dumps(elements_summary[:10])}.\nInspect the screenshot and explain what is visible.",
                history=history,
                images=[cap_res.get("image")] if cap_res.get("image") else None,
                mode="normal",
                current_user=user,
            )
            return {
                "status": ai_res.get("status", "success"),
                "reply": ai_res.get("reply", f"Screen captured ({cap_res.get('width')}x{cap_res.get('height')}). Visible windows: {win_summary}."),
                "provider": ai_res.get("provider", "Shared Desktop Vision"),
                "model": ai_res.get("model", "vision"),
                "desktop_actions": executed_logs,
                "desktop_control": desktop_control_service.get_state(),
            }

        # If deterministic parser did not match a concrete action, ask planner with accessible UI tree + screenshot
        if not steps:
            cap_res = desktop_control_service.execute_action("capture_screen", include_image=True, dry_run=dry_run, caller_mode="chat")
            vx, vy, vw, vh = get_virtual_bounds()
            planner_prompt = (
                "You control Adeet AI's INDEPENDENT virtual cursor (never moving the physical Windows cursor).\n"
                f"Virtual bounds: ({vx},{vy}) size={vw}x{vh}.\n"
                f"Active Window: '{inspected.get('window_title', '')}'.\n"
                f"Accessible controls: {json.dumps(elements_summary)}\n"
                f"Last pointed element: {desktop_control_service.get_state().get('last_target_name')}\n"
                f"User instruction: {message}\n\n"
                "Choose action(s) from: move, point, highlight, explain, click, double_click, scroll, type_text, shortcut, open_app, open_url, arrange_windows, create_document, draft_email.\n"
                "Rules: Use 'point' or 'explain' (never click) for show/explain/don't click requests. For emails use 'draft_email' (never send). If ambiguous, ask clarification.\n"
                "Respond ONLY with JSON: {\"summary\": \"...\", \"steps\": [{\"action\": \"...\", \"target\": \"...\", ...}]}."
            )
            plan_ai = ai_engine.generate_response(
                planner_prompt,
                history=None,
                images=[cap_res.get("image")] if cap_res.get("image") else None,
                mode="agent",
                current_user=user,
            )
            parsed = _extract_json_plan(plan_ai.get("reply", ""))
            if parsed:
                if isinstance(parsed.get("steps"), list):
                    steps = [s for s in parsed["steps"] if isinstance(s, dict)][:6]
                elif isinstance(parsed.get("action"), str):
                    steps = [parsed]
            if not steps:
                return {
                    "status": "clarification",
                    "reply": plan_ai.get("reply") or "Could you clarify which UI button or field you want Adeet AI to point at or interact with?",
                    "provider": "Shared Independent Virtual Cursor",
                    "model": "clarifier",
                    "desktop_actions": executed_logs,
                    "desktop_control": desktop_control_service.get_state(),
                }

        # Execute each step via shared independent virtual cursor service
        explanation_texts: List[str] = []
        for step in steps[:6]:
            act_name = str(step.get("action") or "")
            # Enrich natural-language documents and email drafts via AI before executing
            if not dry_run and act_name == "create_document" and len(str(step.get("content") or "")) < 90:
                doc_gen = ai_engine.generate_response(
                    f"Write clear, structured document notes in plain text for the user request: {message}",
                    history=None,
                    mode="normal",
                    current_user=user,
                )
                if doc_gen.get("reply"):
                    step["content"] = doc_gen["reply"].strip()
            elif not dry_run and act_name == "draft_email" and len(str(step.get("content") or "")) < 90:
                mail_gen = ai_engine.generate_response(
                    f"Draft a polite, concise email body (body only, no JSON) for: {message}",
                    history=None,
                    mode="normal",
                    current_user=user,
                )
                if mail_gen.get("reply"):
                    step["content"] = mail_gen["reply"].strip()

            res = desktop_control_service.execute_action(
                action=act_name,
                x=step.get("x"),
                y=step.get("y"),
                target=str(step.get("target") or ""),
                tooltip=str(step.get("tooltip") or ""),
                button=str(step.get("button") or "left"),
                text=str(step.get("text") or ""),
                app=str(step.get("app") or ""),
                url=str(step.get("url") or ""),
                path=str(step.get("path") or ""),
                title=str(step.get("title") or ""),
                content=str(step.get("content") or ""),
                recipient=str(step.get("recipient") or ""),
                mode=str(step.get("mode") or "tile"),
                keys=step.get("keys"),
                amount=int(step.get("amount", -300) or -300),
                seconds=float(step.get("seconds", 0.5) or 0.5),
                hwnd=step.get("hwnd") or target_hwnd,
                window_title=step.get("window_title") or target_window_title,
                require_confirm=bool(step.get("require_confirm", False)),
                dry_run=dry_run,
                caller_mode="chat",
            )
            el_name_log = (res.get("element") or {}).get("name") or res.get("label") or ""
            method_log = res.get("method") or ""
            combined_log = (
                f"{el_name_log} via {method_log}" if (el_name_log and method_log)
                else (el_name_log or method_log)
            )
            detail = (
                res.get("error")
                or res.get("message")
                or res.get("note")
                or res.get("path")
                or res.get("url")
                or combined_log
                or res.get("app")
                or f"({res.get('x')}, {res.get('y')})"
            )
            executed_logs.append({"action": act_name, "status": res.get("status"), "detail": detail})

            if res.get("status") == "ambiguous":
                cands = res.get("candidates") or []
                cand_str = ", ".join(f"`{c.get('name')} ({c.get('type')})`" for c in cands)
                return {
                    "status": "ambiguous",
                    "reply": f"{res.get('error')} Matching elements: {cand_str}. Which one should I target?",
                    "provider": "Shared Independent Virtual Cursor",
                    "model": "clarifier",
                    "desktop_actions": executed_logs,
                    "desktop_control": desktop_control_service.get_state(),
                }

            if res.get("status") == "unsupported_independent_input":
                return {
                    "status": "unsupported_independent_input",
                    "reply": res.get("error") or "Target application does not expose independent UI Automation input without moving the physical mouse.",
                    "provider": "Shared Independent Virtual Cursor",
                    "model": "uia-check",
                    "desktop_actions": executed_logs,
                    "desktop_control": desktop_control_service.get_state(),
                }

            if res.get("status") in ("stopped", "denied", "blocked", "busy", "error"):
                return {
                    "status": res.get("status"),
                    "reply": f"AI Virtual Cursor halted ({res.get('status')}): {res.get('error', 'Action stopped.')}",
                    "provider": "Shared Independent Virtual Cursor",
                    "model": "safety-gate",
                    "desktop_actions": executed_logs,
                    "desktop_control": desktop_control_service.get_state(),
                }

            # Wait-only step explanation when user says "Keep your cursor there for 10 seconds."
            if act_name == "wait":
                pass
            # Generate concise user-friendly explanation for Point/Explain instructions without clicking
            elif act_name in ("explain", "point", "highlight"):
                el = res.get("element") or {}
                el_label = el.get("name") or res.get("label") or "UI Element"
                el_type = el.get("control_type") or "Control"
                if act_name == "explain":
                    exp_res = ai_engine.generate_response(
                        f"In 2 simple sentences, explain what the Windows UI control '{el_label}' (type: {el_type}, window: '{inspected.get('window_title', '')}') does for the user. User asked: {message}",
                        history=None,
                        mode="normal",
                        current_user=user,
                    )
                    exp_txt = (exp_res.get("reply") or f"'{el_label}' is a {el_type} control in '{inspected.get('window_title', '')}'.").strip()
                    # Update tooltip cleanly with short explanation
                    desktop_control_service.execute_action(
                        action="highlight",
                        x=res.get("x"),
                        y=res.get("y"),
                        target=el_label,
                        tooltip=exp_txt[:95],
                        hwnd=target_hwnd,
                        window_title=target_window_title,
                        dry_run=dry_run,
                        caller_mode="chat",
                    )
                    explanation_texts.append(f"**{el_label}** ({el_type}) — highlighted at `({res.get('x')}, {res.get('y')})` (no click performed):\n\n{exp_txt}")
                else:
                    why_msg = f"Pointed Adeet AI's virtual cursor to **{el_label}** ({el_type}) at `({res.get('x')}, {res.get('y')})` and highlighted it without clicking. Your physical cursor remained untouched."
                    explanation_texts.append(why_msg)

        if explanation_texts:
            reply_txt = "\n\n".join(explanation_texts)
        else:
            step_lines = "\n".join(f"- **{s['action']}**: {s['status']} ({s['detail']})" for s in executed_logs)
            reply_txt = f"Completed independently with Adeet AI Virtual Cursor (physical mouse untouched):\n\n{step_lines}"

        return {
            "status": "success",
            "reply": reply_txt,
            "provider": "Shared Independent Virtual Cursor",
            "model": "uia-chat-executor",
            "desktop_actions": executed_logs,
            "desktop_control": desktop_control_service.get_state(),
            "work_done": {
                "title": "Independent Virtual Cursor Actions (Chat Mode)",
                "status": "completed",
                "filename": f"{len(executed_logs)} actions",
                "target": inspected.get("window_title") or "Desktop",
                "icon": "check",
                "steps": [{"title": f"{s['action']} — {s['detail']}", "status": "done"} for s in executed_logs],
                "actions": [],
            },
        }
    finally:
        desktop_control_service.release_mode_session("chat")
