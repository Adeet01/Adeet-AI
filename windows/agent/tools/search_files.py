"""
Tool: search_files
Recursively searches for files matching a pattern or containing specific text.
Restricted to workspace and Desktop.
"""

import os
import re
from typing import Dict, Any, List
from agent.tools.base import resolve_safe_path, SecurityBoundaryError

TOOL_NAME = "search_files"
TOOL_DESCRIPTION = "Search files matching a filename glob or regex pattern within the workspace or Desktop."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "pattern": {"type": "string", "description": "Filename pattern or text regex to match"},
        "path": {"type": "string", "description": "Starting directory (default is workspace root)", "default": "."},
        "content_search": {"type": "boolean", "description": "If True, search inside file text instead of filename", "default": False}
    },
    "required": ["pattern"]
}

def run(pattern: str, path: str = ".", content_search: bool = False, workspace_root: str = ".") -> Dict[str, Any]:
    try:
        abs_root = resolve_safe_path(path, workspace_root)
        matches = []
        regex = re.compile(pattern, re.IGNORECASE)

        for root, dirs, files in os.walk(abs_root):
            dirs[:] = [d for d in dirs if d not in {".git", "__pycache__", "node_modules", ".pytest_cache"}]
            for f in files:
                full_p = os.path.join(root, f)
                rel_p = os.path.relpath(full_p, workspace_root).replace("\\", "/")
                
                if content_search:
                    try:
                        with open(full_p, "r", encoding="utf-8", errors="ignore") as fp:
                            for idx, line in enumerate(fp, 1):
                                if regex.search(line):
                                    matches.append({
                                        "file": rel_p,
                                        "line": idx,
                                        "snippet": line.strip()[:160]
                                    })
                                    if len(matches) >= 50:
                                        break
                    except Exception:
                        continue
                else:
                    if regex.search(f):
                        matches.append({
                            "file": rel_p,
                            "size_bytes": os.path.getsize(full_p)
                        })
                if len(matches) >= 50:
                    break
            if len(matches) >= 50:
                break

        return {
            "status": "success",
            "pattern": pattern,
            "count": len(matches),
            "matches": matches
        }
    except SecurityBoundaryError as e:
        return {"status": "error", "error": str(e)}
    except Exception as e:
        return {"status": "error", "error": f"Search failed: {str(e)}"}
