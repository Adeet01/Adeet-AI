"""
Tool: edit_file
Performs exact text replace inside an existing file safely.
"""

import os
from typing import Dict, Any
from agent.tools.base import resolve_safe_path, SecurityBoundaryError

TOOL_NAME = "edit_file"
TOOL_DESCRIPTION = "Replaces a specific text snippet (old_text) with new_text in an existing file."
TOOL_RISK = "ask"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "path": {"type": "string", "description": "Relative path to file"},
        "old_text": {"type": "string", "description": "Exact text substring to replace"},
        "new_text": {"type": "string", "description": "New replacement text"}
    },
    "required": ["path", "old_text", "new_text"]
}

def run(path: str, old_text: str, new_text: str, replace_all: bool = False, skip_syntax_check: bool = False, workspace_root: str = ".", **kwargs) -> Dict[str, Any]:
    try:
        from core.execution_service import execution_service
        return execution_service.execute_tool(
            "edit_file",
            {
                "path": path,
                "old_text": old_text,
                "new_text": new_text,
                "replace_all": replace_all,
                "skip_syntax_check": skip_syntax_check,
            },
            workspace_root=workspace_root,
        )
    except Exception as e:
        return {"status": "error", "error": f"Failed to edit file: {str(e)}"}
