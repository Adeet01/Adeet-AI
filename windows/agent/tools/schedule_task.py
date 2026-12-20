"""
Tool: schedule_task
Schedules tasks (run once, later, or repeating).
"""

import time
import threading
from typing import Dict, Any

TOOL_NAME = "schedule_task"
TOOL_DESCRIPTION = "Schedules a task to run once after a delay (seconds) or on a timer."
TOOL_RISK = "ask"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "task_name": {"type": "string", "description": "Short identifier or name for the task"},
        "delay_seconds": {"type": "number", "description": "Delay in seconds before running (e.g. 120 for 2 mins)"},
        "action": {"type": "string", "description": "Action description or payload to trigger"}
    },
    "required": ["task_name", "delay_seconds", "action"]
}

_SCHEDULED_TASKS = []

def run(task_name: str, delay_seconds: float, action: str, **kwargs) -> Dict[str, Any]:
    try:
        task_info = {
            "id": len(_SCHEDULED_TASKS) + 1,
            "name": task_name,
            "delay": delay_seconds,
            "action": action,
            "scheduled_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "status": "scheduled"
        }
        _SCHEDULED_TASKS.append(task_info)

        def _delayed_exec():
            time.sleep(delay_seconds)
            task_info["status"] = "executed"
            task_info["executed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            # Trigger notification
            try:
                from agent.tools.notify import run as notify_run
                notify_run(title=f"Task: {task_name}", message=action, voice=True)
            except Exception:
                pass

        threading.Thread(target=_delayed_exec, daemon=True).start()

        return {
            "status": "success",
            "message": f"Task '{task_name}' successfully scheduled to trigger in {delay_seconds} seconds.",
            "task": task_info
        }
    except Exception as e:
        return {"status": "error", "error": f"Failed to schedule task: {str(e)}"}
