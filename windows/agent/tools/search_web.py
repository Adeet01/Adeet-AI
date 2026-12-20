"""
Tool: search_web
Queries live web intelligence using AdeetAI's AdvancedSearchEngine.
"""

from typing import Dict, Any
from core.web_search import AdvancedSearchEngine

TOOL_NAME = "search_web"
TOOL_DESCRIPTION = "Performs a live web search for fresh real-time facts or documentation."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "query": {"type": "string", "description": "Search query terms"}
    },
    "required": ["query"]
}

def run(query: str, max_results: int = 5, **kwargs) -> Dict[str, Any]:
    if not query or not query.strip():
        return {"status": "error", "error": "Query cannot be empty."}

    try:
        engine = AdvancedSearchEngine()
        hits = engine.search(query.strip(), max_results=max_results, force_refresh=True)
        errs = getattr(engine, "_provider_errors", []) or []
        if not hits and errs:
            err_msg = "; ".join(f"{e.get('provider')}: {e.get('error')}" if isinstance(e, dict) else str(e) for e in errs)
            return {
                "status": "error",
                "query": query,
                "error": f"Live search failed across providers: {err_msg}",
                "provider_errors": errs,
                "results_count": 0,
                "results": []
            }
        return {
            "status": "success",
            "query": query,
            "results_count": len(hits),
            "results": hits,
            "provider_errors": errs
        }
    except Exception as e:
        return {"status": "error", "error": f"Web search failed: {str(e)}", "results": []}
