"""
Tool: run_command
Executes a terminal/shell command with timeout and size limit.
Routes through unified ExecutionService.
"""

from typing import Dict, Any

TOOL_NAME = "run_command"
TOOL_DESCRIPTION = "Executes a shell command in the workspace or Desktop directory and returns stdout/stderr."
TOOL_RISK = "ask"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "command": {"type": "string", "description": "Shell command to run"},
        "timeout": {"type": "integer", "description": "Timeout in seconds (default: 30)", "default": 30},
        "cwd": {"type": "string", "description": "Optional working directory", "default": "."}
    },
    "required": ["command"]
}

def run(command: str, workspace_root: str = ".", timeout: int = 30, cwd: str = ".", **kwargs) -> Dict[str, Any]:
    try:
        from core.execution_service import execution_service
        return execution_service.execute_tool(
            "run_command",
            {"command": command, "timeout": timeout, "cwd": cwd},
            workspace_root=workspace_root,
        )
    except Exception as e:
        return {"status": "error", "error": f"Failed to execute command: {str(e)}"}
