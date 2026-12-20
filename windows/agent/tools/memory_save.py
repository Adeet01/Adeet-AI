"""
Tool: memory_save
Saves key facts, insights, or user preferences to persistent vector & DB memory.
"""

from typing import Dict, Any

TOOL_NAME = "memory_save"
TOOL_DESCRIPTION = "Persists an important fact, user preference, or project decision into long-term memory."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "fact": {"type": "string", "description": "Fact or preference to remember"}
    },
    "required": ["fact"]
}

def run(fact: str, **kwargs) -> Dict[str, Any]:
    if not fact or not fact.strip():
        return {"status": "error", "error": "Fact cannot be empty."}
    try:
        from core.memory_engine import MemoryEngine
        mem = MemoryEngine()
        res = mem.save_fact(fact.strip())
        return {
            "status": "success",
            "message": "Fact saved to persistent memory.",
            "fact": fact.strip()
        }
    except Exception as e:
        return {"status": "error", "error": f"Failed to save memory: {str(e)}"}
