"""
Tool: list_directory
Lists files and subdirectories within workspace or Desktop with metadata.
"""

import os
from typing import Dict, Any
from agent.tools.base import resolve_safe_path, SecurityBoundaryError

TOOL_NAME = "list_directory"
TOOL_DESCRIPTION = "Lists contents of a directory in the workspace or Desktop with metadata."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "path": {"type": "string", "description": "Relative directory path (default: '.')", "default": "."}
    },
    "required": []
}

def run(path: str = ".", workspace_root: str = ".", **kwargs) -> Dict[str, Any]:
    try:
        target_path = "." if not path or str(path).strip() == "" else path
        abs_path = resolve_safe_path(target_path, workspace_root)
        
        if not os.path.exists(abs_path):
            return {"status": "error", "error": f"Directory not found: '{path}'"}
        if not os.path.isdir(abs_path):
            return {"status": "error", "error": f"Path is a file, not a directory: '{path}'"}

        entries = []
        ignored = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", "venv"}

        for item in os.listdir(abs_path):
            if item in ignored:
                continue
            item_full = os.path.join(abs_path, item)
            is_dir = os.path.isdir(item_full)
            size = os.path.getsize(item_full) if not is_dir else 0
            entries.append({
                "name": item,
                "is_dir": is_dir,
                "size_bytes": size
            })

        entries.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))

        return {
            "status": "success",
            "path": path,
            "entries": entries,
            "total_items": len(entries)
        }
    except SecurityBoundaryError as e:
        return {"status": "error", "error": str(e)}
    except Exception as e:
        return {"status": "error", "error": f"Failed to list directory: {str(e)}"}
