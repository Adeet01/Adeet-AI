"""
Tool: read_file
Reads file contents safely within the workspace boundary or Desktop with line range support.
"""

import os
from typing import Dict, Any
from agent.tools.base import resolve_safe_path, SecurityBoundaryError

TOOL_NAME = "read_file"
TOOL_DESCRIPTION = "Reads text from a file within the workspace or Desktop with optional line ranges."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "path": {"type": "string", "description": "Relative path to file"},
        "start_line": {"type": "integer", "description": "Optional starting line number (1-indexed)", "default": 1},
        "end_line": {"type": "integer", "description": "Optional ending line number (-1 for all)", "default": -1}
    },
    "required": ["path"]
}

def run(path: str, workspace_root: str = ".", start_line: int = 1, end_line: int = -1, **kwargs) -> Dict[str, Any]:
    try:
        abs_path = resolve_safe_path(path, workspace_root)
        if not os.path.exists(abs_path):
            return {"status": "error", "error": f"File not found: '{path}'"}
        if os.path.isdir(abs_path):
            return {"status": "error", "error": f"Path is a directory, not a file: '{path}'"}

        with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()

        total = len(lines)
        start_idx = max(1, int(start_line)) - 1
        if end_line == -1 or int(end_line) > total:
            end_idx = total
        else:
            end_idx = max(start_idx, int(end_line))

        selected = lines[start_idx:end_idx]
        return {
            "status": "success",
            "path": path,
            "content": "".join(selected),
            "total_lines": total,
            "start_line": start_idx + 1,
            "end_line": end_idx
        }
    except SecurityBoundaryError as e:
        return {"status": "error", "error": str(e)}
    except Exception as e:
        return {"status": "error", "error": f"Failed to read file: {str(e)}"}
