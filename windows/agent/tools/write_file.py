"""
Tool: write_file
Creates or overwrites a file safely within workspace or Desktop.
Routes through unified ExecutionService.
"""

from typing import Dict, Any

TOOL_NAME = "write_file"
TOOL_DESCRIPTION = "Creates a new file or updates an existing file safely on Desktop or workspace with atomic write and verification."
TOOL_RISK = "ask"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "path": {"type": "string", "description": "Relative or Desktop path to file (e.g. 'Desktop/login.html' or 'notes.txt')"},
        "content": {"type": "string", "description": "Full text content to write"},
        "overwrite": {"type": "boolean", "description": "Set to true to explicitly allow replacing an existing file"}
    },
    "required": ["path", "content"]
}

def run(path: str, content: str, overwrite: bool = False, workspace_root: str = ".", **kwargs) -> Dict[str, Any]:
    try:
        from core.execution_service import execution_service
        return execution_service.execute_tool(
            "write_file",
            {"path": path, "content": content, "overwrite": overwrite},
            workspace_root=workspace_root,
        )
    except Exception as e:
        return {"status": "error", "error": f"Failed to write file: {str(e)}"}
