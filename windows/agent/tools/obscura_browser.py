"""
Tool: obscura_browser
Real browser automation powered by Obscura MCP (typerobot/obscura v0.2.9+).
Supports isolated per-user sessions, real MCP tool discovery, snapshot freshness,
diagnostics inspection, security-gate pauses, and structured web workflows.
"""

from typing import Any, Dict, Optional
from core.obscura_mcp import (
    get_obscura_status,
    obscura_session_manager,
    run_structured_browser_workflow,
)

TOOL_NAME = "obscura_browser"
TOOL_DESCRIPTION = (
    "Control a real isolated Obscura browser via MCP for navigating, inspecting DOM/links, "
    "clicking elements, filling forms, scrolling, managing tabs, checking console/network diagnostics, "
    "and running multi-step web workflows (e.g., YouTube search/Shorts verification)."
)
TOOL_RISK = "safe"

ACTION_TO_MCP_TOOL = {
    "navigate": "browser_navigate",
    "snapshot": "browser_snapshot",
    "markdown": "browser_markdown",
    "links": "browser_links",
    "extract": "browser_extract",
    "interactive_elements": "browser_interactive_elements",
    "detect_forms": "browser_detect_forms",
    "click": "browser_click",
    "fill": "browser_fill",
    "fill_form": "browser_fill_form",
    "type": "browser_type",
    "press_key": "browser_press_key",
    "scroll": "browser_scroll",
    "wait_for": "browser_wait_for",
    "wait_for_text": "browser_wait_for_text",
    "screenshot": "browser_screenshot",
    "tab_new": "browser_tab_new",
    "tab_list": "browser_tab_list",
    "tab_switch": "browser_tab_switch",
    "tab_close": "browser_tab_close",
    "console_messages": "browser_console_messages",
    "network_requests": "browser_network_requests",
    "close": "browser_close",
}

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "action": {
            "type": "string",
            "description": (
                "One of: discover, navigate, snapshot, markdown, links, extract, "
                "interactive_elements, detect_forms, click, fill, fill_form, type, "
                "press_key, scroll, wait_for, wait_for_text, screenshot, tab_new, "
                "tab_list, tab_switch, tab_close, console_messages, network_requests, "
                "workflow, close."
            ),
        },
        "arguments": {
            "type": "object",
            "description": "Arguments forwarded directly to the discovered Obscura MCP tool (e.g., {'url': '...'}, {'ref': 'e1'}, {'text': '...'}).",
        },
        "url": {"type": "string", "description": "Convenience URL when action is navigate/tab_new/workflow."},
        "ref": {"type": "string", "description": "Element reference ID from fresh browser_snapshot/browser_interactive_elements."},
        "selector": {"type": "string", "description": "CSS selector if ref is not provided."},
        "text": {"type": "string", "description": "Text input for fill/type/wait_for_text."},
        "task": {"type": "string", "description": "Structured multi-step workflow goal when action is 'workflow'."},
        "owner_key": {"type": "string", "description": "Isolated user session key (set automatically by backend/agent)."},
        "timeout": {"type": "number", "description": "Per-action timeout in seconds (default 30)."},
    },
    "required": ["action"],
}

_MUTATING_UI_ACTIONS = {"click", "fill", "fill_form", "type", "press_key"}


def _confirm_external_post_guard(action: str, kwargs: Dict[str, Any], args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if bool(kwargs.get("confirmed") or args.get("confirmed")):
        return None
    intent_text = f"{kwargs.get('intent', '')} {args.get('text', '')} {args.get('label', '')}".lower()
    if action in ("click", "fill", "type") and any(w in intent_text for w in ("submit comment", "post comment", "publish review", "place order")):
        return {
            "status": "confirmation_required",
            "requires_confirmation": True,
            "action": action,
            "message": "External submission/comment requires explicit user review and confirmation first.",
        }
    return None


def run(
    action: str = "discover",
    arguments: Optional[Dict[str, Any]] = None,
    url: str = "",
    ref: str = "",
    selector: str = "",
    text: str = "",
    task: str = "",
    owner_key: str = "agent_default",
    timeout: float = 30.0,
    close_after: bool = False,
    **kwargs,
) -> Dict[str, Any]:
    act = (action or "").strip().lower()
    args = dict(arguments or {})
    if url and "url" not in args:
        args["url"] = url
    if ref and "ref" not in args:
        args["ref"] = ref
    if selector and "selector" not in args:
        args["selector"] = selector
    if text and "text" not in args:
        args["text"] = text
    for extra_k in ("direction", "amount", "key", "tabId", "limit", "max_chars", "waitUntil", "value", "fields"):
        if extra_k in kwargs and extra_k not in args:
            args[extra_k] = kwargs[extra_k]

    status_info = get_obscura_status()
    if not status_info.get("installed"):
        return {
            "status": "error",
            "code": "OBSCURA_NOT_INSTALLED",
            "error": "Obscura runtime is not installed or could not be located on this host.",
            "status_info": status_info,
        }

    if act == "discover":
        client = obscura_session_manager.get_or_create_session(owner_key)
        hc = client.health_check()
        return {
            "status": "success" if hc.get("healthy") else "error",
            "action": "discover",
            "owner_key": owner_key,
            "health": hc,
            "discovered_tools": sorted(list(client.discovered_tools.keys())),
            "tool_count": len(client.discovered_tools),
        }

    if act == "close":
        obscura_session_manager.close_session(owner_key)
        return {"status": "success", "action": "close", "owner_key": owner_key, "message": "Isolated Obscura session closed."}

    if act == "workflow":
        goal = task or kwargs.get("goal") or url
        if not goal:
            return {"status": "error", "error": "Provide 'task' (or 'url') for structured browser workflow."}
        return run_structured_browser_workflow(
            task=goal,
            start_url=url,
            owner_key=owner_key,
            close_after=bool(close_after),
        )

    guard = _confirm_external_post_guard(act, kwargs, args)
    if guard is not None:
        return guard

    mcp_tool = ACTION_TO_MCP_TOOL.get(act)
    if not mcp_tool and act.startswith("browser_"):
        mcp_tool = act
    if not mcp_tool:
        return {
            "status": "error",
            "error": f"Unsupported obscura_browser action '{action}'. Valid actions: {sorted(list(ACTION_TO_MCP_TOOL.keys()) + ['discover', 'workflow'])}",
        }

    client = obscura_session_manager.get_or_create_session(owner_key)
    hc = client.health_check()
    if not hc.get("healthy"):
        return {
            "status": "error",
            "code": "OBSCURA_UNHEALTHY",
            "error": f"Obscura MCP server failed health check: {hc}",
        }

    if mcp_tool not in client.discovered_tools:
        return {
            "status": "error",
            "code": "OBSCURA_TOOL_NOT_EXPOSED",
            "error": f"MCP tool '{mcp_tool}' is not exposed by this Obscura server build.",
            "available_tools": sorted(list(client.discovered_tools.keys())),
        }

    # Ensure a fresh snapshot exists if a mutating UI action is called before inspecting elements
    if act in _MUTATING_UI_ACTIONS and client.snapshot_generation == 0 and "browser_snapshot" in client.discovered_tools:
        client.call_tool("browser_snapshot", {"max_chars": 4000}, timeout=float(timeout))

    res = client.call_tool(mcp_tool, args, timeout=float(timeout))
    res["action"] = act
    res["owner_key"] = owner_key

    if res.get("status") == "error":
        res["diagnostics"] = client.inspect_diagnostics()
    elif act in _MUTATING_UI_ACTIONS and "browser_snapshot" in client.discovered_tools:
        # Refresh snapshot immediately after mutation so subsequent steps never rely on stale refs
        fresh = client.call_tool("browser_snapshot", {"max_chars": 4000}, timeout=float(timeout))
        res["fresh_snapshot_generation"] = fresh.get("snapshot_generation")
        res["fresh_snapshot_excerpt"] = (fresh.get("text") or "")[:1200]
        if fresh.get("status") == "paused_security_gate":
            return fresh

    if close_after:
        obscura_session_manager.close_session(owner_key)

    return res
