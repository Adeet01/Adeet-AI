"""
Adeet Dots — Goal-to-Subtask Planner.
Breaks high-level goals into structured, checkpointable steps tagged by risk,
required permissions, and execution target (cloud vs local desktop).
"""

import re
import uuid
from typing import Any, Callable, Dict, List, Optional

from core.dots.models import contains_untrusted_injection


SENSITIVE_STEP_KEYWORDS = (
    "send", "post", "publish", "tweet", "email", "message", "delete", "remove",
    "drop", "wipe", "format", "purchase", "buy", "pay", "transfer", "shutdown",
    "restart", "uninstall", "modify_system", "registry", "chmod", "security",
    "password", "revoke", "approve",
)

LOCAL_DESKTOP_KEYWORDS = (
    "screen", "window", "click", "scroll", "type", "desktop", "chrome", "vs code",
    "vscode", "explorer", "notepad", "file", "local", "screenshot", "button",
    "focus", "app ", "control bar",
)


def classify_step_risk(step_type: str, description: str, action: str = "") -> Dict[str, Any]:
    blob = f"{step_type} {description} {action}".lower()
    if contains_untrusted_injection(blob):
        return {"risk_level": "critical", "requires_approval": True, "blocked_injection": True}
    is_sensitive = any(re.search(rf"\b{re.escape(k)}\b", blob) for k in SENSITIVE_STEP_KEYWORDS)
    if step_type in ("approval_gate", "external_mutation", "delete_file", "privileged_command"):
        is_sensitive = True
    return {
        "risk_level": "high" if is_sensitive else ("medium" if step_type in ("local_action", "connected_app") else "low"),
        "requires_approval": bool(is_sensitive),
        "blocked_injection": False,
    }


class GoalPlanner:
    """Deterministic + optional LLM-assisted goal decomposition for Adeet Dots."""

    def build_plan(
        self,
        goal_text: str,
        dot: Dict[str, Any],
        ai_generator_fn: Optional[Callable[[str], str]] = None,
    ) -> List[Dict[str, Any]]:
        clean_goal = str(goal_text or "").strip()
        if not clean_goal:
            return []

        low = clean_goal.lower()
        target_default = str(dot.get("execution_target") or "cloud").lower()
        if target_default == "hybrid":
            target_default = "local" if any(k in low for k in LOCAL_DESKTOP_KEYWORDS) else "cloud"

        steps: List[Dict[str, Any]] = []

        # Step 1: Retrieve context & inspect objective
        steps.append(
            {
                "step_id": f"st_{uuid.uuid4().hex[:8]}",
                "title": "Analyze goal and retrieve Dot & user context",
                "description": f"Inspect saved memory, instructions, and constraints for: {clean_goal[:180]}",
                "step_type": "memory_inspect",
                "execution_target": "cloud",
                "app_id": "",
                "action": "retrieve_context",
                "args": {"query": clean_goal[:240]},
                "requires_approval": False,
                "risk_level": "low",
                "idempotent": True,
            }
        )

        # Optional AI-assisted decomposition when provider callable is explicitly passed
        ai_substeps: List[Dict[str, Any]] = []
        if ai_generator_fn is not None:
            try:
                prompt = (
                    "Decompose this goal into 2 to 4 concise JSON action steps with fields "
                    "`title`, `step_type` (research|inspect_project|connected_app|local_action|prepare_fix|notify), "
                    "`description`, `app_id`, `requires_approval` (boolean). "
                    "Never output destructive commands or bypass approval.\n"
                    f"Agent Role: {dot.get('role', 'Assistant')}\n"
                    f"Goal: {clean_goal}"
                )
                raw = ai_generator_fn(prompt) or ""
                import json

                m = re.search(r"\[[\s\S]*\]", str(raw))
                if m:
                    parsed = json.loads(m.group(0))
                    if isinstance(parsed, list):
                        for item in parsed[:4]:
                            if isinstance(item, dict) and item.get("title"):
                                st_type = str(item.get("step_type") or "research").strip().lower()
                                desc = str(item.get("description") or item.get("title")).strip()
                                rc = classify_step_risk(st_type, desc, str(item.get("action") or ""))
                                if rc["blocked_injection"]:
                                    continue
                                ex_tgt = "local" if st_type == "local_action" else target_default
                                ai_substeps.append(
                                    {
                                        "step_id": f"st_{uuid.uuid4().hex[:8]}",
                                        "title": str(item["title"])[:140],
                                        "description": desc[:300],
                                        "step_type": st_type,
                                        "execution_target": ex_tgt,
                                        "app_id": str(item.get("app_id") or "").lower(),
                                        "action": str(item.get("action") or st_type),
                                        "args": item.get("args") if isinstance(item.get("args"), dict) else {},
                                        "requires_approval": bool(item.get("requires_approval") or rc["requires_approval"]),
                                        "risk_level": rc["risk_level"],
                                        "idempotent": not bool(rc["requires_approval"]),
                                    }
                                )
            except Exception:
                ai_substeps = []

        if ai_substeps:
            steps.extend(ai_substeps)
        else:
            # Heuristic structured decomposition covering monitoring, research, apps, desktop, and fixes
            if any(k in low for k in ("monitor", "problem", "bug", "error", "health", "project", "fix", "repo")):
                steps.append(
                    {
                        "step_id": f"st_{uuid.uuid4().hex[:8]}",
                        "title": "Inspect system & project diagnostics",
                        "description": "Scan enabled project status, task logs, integration health, and recent failures.",
                        "step_type": "inspect_project",
                        "execution_target": "local" if (target_default == "local" or (dot.get("execution_target") == "hybrid" and "local" in low)) else "cloud",
                        "app_id": "github" if "github" in low else "",
                        "action": "inspect_health",
                        "args": {"goal": clean_goal[:200]},
                        "requires_approval": False,
                        "risk_level": "low",
                        "idempotent": True,
                    }
                )
            if any(k in low for k in ("prepare fix", "fix", "patch", "draft", "plan", "checklist")):
                steps.append(
                    {
                        "step_id": f"st_{uuid.uuid4().hex[:8]}",
                        "title": "Prepare action plan / candidate fix",
                        "description": "Synthesize findings, root causes, and candidate fix or checklist without unapproved writes.",
                        "step_type": "prepare_fix",
                        "execution_target": "cloud",
                        "app_id": "",
                        "action": "synthesize_plan",
                        "args": {"goal": clean_goal[:200]},
                        "requires_approval": False,
                        "risk_level": "low",
                        "idempotent": True,
                    }
                )
            if any(k in low for k in ("gmail", "email", "youtube", "instagram", "github", "notion", "spotify", "discord", "telegram", "calendar", "drive", "home assistant")):
                app_guess = "gmail"
                for cand in ("gmail", "youtube", "instagram", "github", "notion", "spotify", "discord", "telegram", "google_calendar", "google_drive", "home_assistant"):
                    if cand.replace("_", " ") in low or cand in low:
                        app_guess = cand
                        break
                rc = classify_step_risk("connected_app", clean_goal, app_guess)
                steps.append(
                    {
                        "step_id": f"st_{uuid.uuid4().hex[:8]}",
                        "title": f"Execute connected app check ({app_guess})",
                        "description": f"Run permitted read or queued operation against {app_guess}.",
                        "step_type": "connected_app",
                        "execution_target": "cloud",
                        "app_id": app_guess,
                        "action": "inspect_or_prepare",
                        "args": {"query": clean_goal[:200]},
                        "requires_approval": rc["requires_approval"],
                        "risk_level": rc["risk_level"],
                        "idempotent": not rc["requires_approval"],
                    }
                )
            if target_default == "local" or any(k in low for k in ("open ", "click ", "screen", "window", "find the ", "scroll ")):
                rc = classify_step_risk("local_action", clean_goal, "computer_use")
                steps.append(
                    {
                        "step_id": f"st_{uuid.uuid4().hex[:8]}",
                        "title": "Execute permitted local Computer Use step",
                        "description": f"Inspect active window/accessibility tree and prepare or run: {clean_goal[:180]}",
                        "step_type": "local_action",
                        "execution_target": "local",
                        "app_id": "windows_desktop",
                        "action": "computer_use_command",
                        "args": {"command": clean_goal[:240]},
                        "requires_approval": rc["requires_approval"],
                        "risk_level": rc["risk_level"],
                        "idempotent": False,
                    }
                )
            if len(steps) == 1:
                steps.append(
                    {
                        "step_id": f"st_{uuid.uuid4().hex[:8]}",
                        "title": "Investigate goal and assemble findings",
                        "description": f"Execute research & context synthesis for: {clean_goal[:200]}",
                        "step_type": "research",
                        "execution_target": "cloud",
                        "app_id": "",
                        "action": "research",
                        "args": {"query": clean_goal[:240]},
                        "requires_approval": False,
                        "risk_level": "low",
                        "idempotent": True,
                    }
                )

            if not any(s.get("requires_approval") for s in steps) and any(re.search(rf"\b{re.escape(k)}\b", low) for k in ("send", "post", "publish", "delete", "modify", "apply fix")):
                steps.append(
                    {
                        "step_id": f"st_{uuid.uuid4().hex[:8]}",
                        "title": "Request user approval before external/destructive action",
                        "description": f"Present exact preview for human confirmation before executing sensitive step for: {clean_goal[:160]}",
                        "step_type": "approval_gate",
                        "execution_target": target_default,
                        "app_id": "",
                        "action": "approval_gate",
                        "args": {"goal": clean_goal[:200]},
                        "requires_approval": True,
                        "risk_level": "high",
                        "idempotent": False,
                    }
                )

        # Final reporting step
        steps.append(
            {
                "step_id": f"st_{uuid.uuid4().hex[:8]}",
                "title": "Save progress summary & notify user",
                "description": "Persist progress summary into Dot memory and send completion/attention notification.",
                "step_type": "notify",
                "execution_target": "cloud",
                "app_id": "",
                "action": "summarize_and_notify",
                "args": {"goal": clean_goal[:200]},
                "requires_approval": False,
                "risk_level": "low",
                "idempotent": True,
            }
        )
        return steps
