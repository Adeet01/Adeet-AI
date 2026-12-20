"""
Tool: memory_search
Searches persistent RAG memory for previously saved facts, chats, or notes.
"""

from typing import Dict, Any, List

TOOL_NAME = "memory_search"
TOOL_DESCRIPTION = "Performs semantic search over notes, past chats, and persistent memory."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "query": {"type": "string", "description": "Search query terms"}
    },
    "required": ["query"]
}

def run(query: str, **kwargs) -> Dict[str, Any]:
    if not query or not query.strip():
        return {"status": "error", "error": "Query cannot be empty."}
    try:
        from core.memory_engine import MemoryEngine
        mem = MemoryEngine()
        hits = mem.search(query.strip())
        return {
            "status": "success",
            "query": query,
            "results": hits
        }
    except Exception as e:
        return {"status": "error", "error": f"Memory search failed: {str(e)}"}
