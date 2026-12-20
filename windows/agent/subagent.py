"""
Subagent spawner module.
Allows the primary agent to spawn a focused sub-agent for side tasks (research, testing, linting)
and receives back only its concise summary.
"""

from typing import Dict, Any, Optional

def spawn_subagent(goal: str, workspace_root: str, ai_engine=None, max_steps: int = 15) -> Dict[str, Any]:
    """
    Launches an isolated subagent with a focused goal.
    Returns the final synthesized summary.
    """
    from agent.loop import AgentLoop
    sub = AgentLoop(workspace_root=workspace_root, ai_engine=ai_engine, max_steps=max_steps)
    res = sub.run(f"[SUB-AGENT TASK]: {goal}")
    return {
        "status": res.get("status", "completed"),
        "subagent_goal": goal,
        "summary": res.get("summary", ""),
        "steps_used": res.get("step_count", 0)
    }
