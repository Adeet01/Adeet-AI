"""
Tool: spawn_subagent
Allows the agent to spawn a focused helper agent for side research or testing.
"""

from typing import Dict, Any

TOOL_NAME = "spawn_subagent"
TOOL_DESCRIPTION = "Spawns a focused autonomous sub-agent to execute a targeted side task (e.g. testing or research) and return a concise summary."
TOOL_RISK = "ask"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "goal": {"type": "string", "description": "Focused sub-task goal for the helper agent"}
    },
    "required": ["goal"]
}

def run(goal: str, workspace_root: str = ".", **kwargs) -> Dict[str, Any]:
    from agent.subagent import spawn_subagent
    return spawn_subagent(goal, workspace_root=workspace_root)
