"""
Tool: git_inspector
Inspects repository branch, status, diff summary, recent commits, or prepares a commit
with explicit user confirmation.
"""

from typing import Any, Dict
from core.dev_tools import get_git_summary, prepare_commit

TOOL_NAME = "git_inspector"
TOOL_DESCRIPTION = "Inspect Git branch, changed files, diff stats, recent commits, or prepare a confirmed commit."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "action": {"type": "string", "description": "status or commit_prep"},
        "directory": {"type": "string", "description": "Repository root (defaults to workspace)"},
        "message": {"type": "string", "description": "Commit message when preparing commit"},
        "confirmed": {"type": "boolean", "description": "Must be true after explicit approval to execute commit"},
    },
    "required": ["action"],
}


def run(action: str = "status", directory: str = "", message: str = "", confirmed: bool = False, workspace_root: str = ".", **kwargs) -> Dict[str, Any]:
    target = directory.strip() or workspace_root
    act = (action or "status").strip().lower()
    if act == "commit_prep":
        return prepare_commit(target, message=message, confirmed=bool(confirmed))
    return get_git_summary(target)
