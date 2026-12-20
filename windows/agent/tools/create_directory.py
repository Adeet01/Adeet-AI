"""
Tool: create_directory
Creates a new directory safely within workspace or Windows Desktop.
"""

import os
from typing import Dict, Any
from agent.tools.base import resolve_safe_path, SecurityBoundaryError

TOOL_NAME = "create_directory"
TOOL_DESCRIPTION = "Creates a new folder safely within the workspace or Desktop directory."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "path": {"type": "string", "description": "Relative or Desktop path for new directory"}
    },
    "required": ["path"]
}

def run(path: str, workspace_root: str = ".", **kwargs) -> Dict[str, Any]:
    try:
        from core.execution_service import execution_service
        return execution_service.execute_tool("create_directory", {"path": path})
    except Exception as e:
        return {"status": "error", "error": f"Failed to create directory: {str(e)}"}
