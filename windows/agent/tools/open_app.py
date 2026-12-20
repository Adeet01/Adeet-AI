"""
Tool: open_app
Launches a desktop application by name or path.
"""

from typing import Dict, Any
import subprocess
import shutil

TOOL_NAME = "open_app"
TOOL_DESCRIPTION = "Launches an application executable or known system app (e.g. 'notepad', 'calc', 'chrome')."
TOOL_RISK = "ask"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "app_name": {"type": "string", "description": "Application name or command (e.g. 'notepad', 'calc', 'code')"}
    },
    "required": ["app_name"]
}

def run(app_name: str, **kwargs) -> Dict[str, Any]:
    try:
        clean = app_name.strip()
        proc = subprocess.Popen(clean, shell=True)
        return {
            "status": "success",
            "app_name": clean,
            "pid": proc.pid
        }
    except Exception as e:
        return {"status": "error", "error": f"Failed to open '{app_name}': {str(e)}"}
