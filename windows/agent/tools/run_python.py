"""
Tool: run_python
Executes quick Python calculation or logic snippets in a sandboxed runner.
"""

from typing import Dict, Any

TOOL_NAME = "run_python"
TOOL_DESCRIPTION = "Executes quick Python code in a safe sandbox, capturing output and variables."
TOOL_RISK = "ask"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "code": {"type": "string", "description": "Python code snippet to execute"}
    },
    "required": ["code"]
}

def run(code: str, **kwargs) -> Dict[str, Any]:
    if not code or not code.strip():
        return {"status": "error", "error": "Code cannot be empty."}
    try:
        from core.sandbox_runner import SandboxRunner
        runner = SandboxRunner()
        res = runner.execute_code("python", code.strip())
        ok = (res.get("status") == "success") and (res.get("exit_code", 1) == 0)
        out = {
            "status": "success" if ok else res.get("status", "failed"),
            "success": ok,
            "stdout": res.get("stdout", ""),
            "stderr": res.get("stderr", ""),
            "exit_code": res.get("exit_code", 0),
        }
        if not ok and out["stderr"]:
            out["error"] = out["stderr"]
        return out
    except Exception as e:
        return {"status": "error", "success": False, "error": f"Python execution failed: {str(e)}"}
