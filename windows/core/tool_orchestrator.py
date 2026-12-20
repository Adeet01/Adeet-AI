"""
Adeet AI — Tool Orchestration Registry & Routing Metadata
Centralizes provider ownership, input/output schemas, runtime availability,
timeouts, permissions, and honest failure policies across all Agent tools.
"""

from typing import Any, Dict, List


ORCHESTRATION_POLICY: Dict[str, Any] = {
    "routing_rules": [
        {
            "domain": "interactive_web_browser",
            "preferred_tool": "obscura_browser",
            "provider": "obscura-mcp",
            "fallback": "Explicit error reporting when Obscura runtime unavailable; never hallucinate page clicks.",
        },
        {
            "domain": "live_web_search",
            "preferred_tool": "search_web",
            "provider": "backend_search_engine",
            "fallback": "Honest provider failure error; never substitute outdated memory.",
        },
        {
            "domain": "connected_social_and_email_accounts",
            "preferred_tool": "official_oauth_apis",
            "provider": "gmail_youtube_instagram_reddit_apis",
            "fallback": "Prompt user to connect OAuth account in Studio; explicit confirmation before external post/send. Personal Instagram accounts block publishing cleanly.",
        },
        {
            "domain": "smart_home_control",
            "preferred_tool": "home_control_device / home_control_room",
            "provider": "home_assistant_rest_api",
            "fallback": "Verify Home Assistant connection and device state before confirming any device change.",
        },
        {
            "domain": "automation_center",
            "preferred_tool": "automation_create / automation_update",
            "provider": "platform_automation_engine",
            "fallback": "Enqueue agent-proposed or disruptive automations into Approval Center before activation.",
        },
        {
            "domain": "workspace_code_and_files",
            "preferred_tool": "read_file / edit_file / write_file / run_command / run_python",
            "provider": "local_execution_service",
            "fallback": "Inspect project first, preserve working code, verify after edits.",
        },
    ],
    "tool_metadata": {
        "obscura_browser": {
            "provider": "obscura-mcp",
            "timeout_seconds": 35,
            "permissions": "isolated_session_per_user",
            "output_schema": {
                "type": "object",
                "properties": {
                    "status": {"type": "string"},
                    "action": {"type": "string"},
                    "tool_used": {"type": "string"},
                    "url": {"type": "string"},
                    "snapshot_generation": {"type": "integer"},
                    "text": {"type": "string"},
                    "requires_confirmation": {"type": "boolean"},
                    "diagnostics": {"type": "object"},
                },
            },
            "error_handling": "Refresh stale snapshots; inspect console/network logs; pause on CAPTCHA or auth screens.",
        },
        "search_web": {
            "provider": "backend_search_engine",
            "timeout_seconds": 15,
            "permissions": "network_outbound_search",
            "output_schema": {
                "type": "object",
                "properties": {
                    "status": {"type": "string"},
                    "query": {"type": "string"},
                    "results_count": {"type": "integer"},
                    "results": {"type": "array"},
                    "provider_errors": {"type": "array"},
                },
            },
            "error_handling": "Report honest provider/network errors when live search returns no results due to errors.",
        },
        "fetch_url": {
            "provider": "backend_http_client",
            "timeout_seconds": 15,
            "permissions": "network_outbound_http",
            "output_schema": {
                "type": "object",
                "properties": {
                    "status": {"type": "string"},
                    "url": {"type": "string"},
                    "content": {"type": "string"},
                    "truncated": {"type": "boolean"},
                },
            },
            "error_handling": "Return explicit HTTP/connection error without inventing page contents.",
        },
    },
}


def check_tool_availability(tool_name: str, tool_meta: Dict[str, Any]) -> Dict[str, Any]:
    if tool_name == "obscura_browser":
        try:
            from core.obscura_mcp import get_obscura_status
            st = get_obscura_status()
            return {
                "available": bool(st.get("installed")),
                "reason": "" if st.get("installed") else "Obscura executable not installed on this host.",
                "details": st,
            }
        except Exception as e:
            return {"available": False, "reason": str(e)}
    return {"available": True, "reason": ""}


def build_orchestrated_tool_catalog(registry: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    tools_out: List[Dict[str, Any]] = []
    meta_map = ORCHESTRATION_POLICY["tool_metadata"]
    try:
        from core.command_engine import UNIFIED_TOOLS
    except Exception:
        UNIFIED_TOOLS = {}
    merged = dict(registry or {})
    for uname, umeta in UNIFIED_TOOLS.items():
        if uname not in merged:
            merged[uname] = {
                "description": umeta.get("description", ""),
                "risk": umeta.get("risk", "low"),
                "schema": umeta.get("schema", {}),
                "requires_confirmation": umeta.get("requires_confirmation", False),
            }
    for name, entry in sorted(merged.items()):
        ext = meta_map.get(name, {})
        avail = check_tool_availability(name, entry)
        tools_out.append({
            "name": name,
            "description": entry.get("description", ""),
            "risk": entry.get("risk", "safe"),
            "provider": ext.get("provider", "local_execution_service"),
            "timeout_seconds": ext.get("timeout_seconds", 30),
            "permissions": ext.get("permissions", "standard_agent_policy"),
            "available": bool(avail.get("available", True)),
            "availability_note": avail.get("reason", ""),
            "input_schema": entry.get("schema", {}),
            "output_schema": ext.get("output_schema", {"type": "object", "properties": {"status": {"type": "string"}}}),
            "error_handling": ext.get("error_handling", "Return explicit error payload without masking failures."),
        })
    return {
        "status": "success",
        "count": len(tools_out),
        "routing_rules": ORCHESTRATION_POLICY["routing_rules"],
        "tools": tools_out,
    }
