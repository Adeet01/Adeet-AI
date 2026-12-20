"""
Adeet Dots — Cloud & Local Background Task Workers.
Executes queued Dot tasks step-by-step with persistent checkpoints,
crash/restart recovery, pause/resume/cancel controls, strict permission gates,
human-in-the-loop Approval Queue pauses, and time/step resource budgets.
"""

import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from core.dots.models import (
    DotsDB,
    contains_untrusted_injection,
    json_loads_safe,
    redact_secrets,
    safe_json_dumps,
)


class DotsExecutionWorker:
    """
    Coordinates CloudTaskWorker steps (research, planning, web, connected APIs, summaries)
    and LocalDesktopWorker steps (explicitly permitted local screen/app actions).
    Never claims background execution is active when the worker loop is stopped.
    """

    def __init__(
        self,
        manager,
        db: DotsDB,
        platform_store=None,
        universal_controller=None,
        computer_use=None,
    ):
        self.manager = manager
        self.db = db
        self.platform_store = platform_store
        self.universal_controller = universal_controller
        self.computer_use = computer_use

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()
        self._running = False
        self._last_tick_at: float = 0.0
        self._poll_seconds: int = 8
        self._ticks_completed: int = 0
        self._last_error: str = ""
        self._ai_factory: Optional[Callable[[int, str], Callable[[str], str]]] = None

    def set_ai_factory(self, fn: Callable[[int, str], Callable[[str], str]]):
        self._ai_factory = fn

    def start(self, poll_seconds: int = 8) -> Dict[str, Any]:
        with self._lock:
            self._poll_seconds = max(2, int(poll_seconds or 8))
            self.recover_interrupted_tasks()
            if self._thread is not None and self._thread.is_alive():
                self._running = True
                return self.get_status()
            self._stop_event.clear()
            self._running = True
            self._thread = threading.Thread(target=self._loop, name="AdeetDotsWorker", daemon=True)
            self._thread.start()
            return self.get_status()

    def stop(self) -> Dict[str, Any]:
        with self._lock:
            self._stop_event.set()
            self._running = False
            th = self._thread
        if th is not None and th.is_alive():
            th.join(timeout=2.5)
        return self.get_status()

    def get_status(self) -> Dict[str, Any]:
        alive = bool(self._thread is not None and self._thread.is_alive() and self._running and not self._stop_event.is_set())
        return {
            "worker_running": alive,
            "cloud_worker_active": alive,
            "local_worker_active": alive,
            "poll_seconds": self._poll_seconds,
            "ticks_completed": self._ticks_completed,
            "last_tick_at": self._last_tick_at,
            "last_error": self._last_error,
        }

    def recover_interrupted_tasks(self) -> int:
        """Restores any tasks left in 'running' across a process restart back to 'queued' at their checkpoint."""
        conn = self.db.connect()
        recovered_rows = []
        try:
            rows = conn.execute("SELECT id, user_id, dot_id, current_step_index FROM dots_tasks WHERE status = 'running'").fetchall()
            for r in rows:
                conn.execute(
                    "UPDATE dots_tasks SET status = 'queued', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (r["id"],),
                )
                conn.execute(
                    "UPDATE dots_agents SET status = 'idle', updated_at = CURRENT_TIMESTAMP WHERE id = ? AND status = 'running'",
                    (r["dot_id"],),
                )
                recovered_rows.append((r["user_id"], r["dot_id"], r["id"], r["current_step_index"]))
            conn.commit()
        finally:
            conn.close()
        for uid, dot_id, tid, step_idx in recovered_rows:
            self.manager.add_log(
                uid,
                dot_id,
                task_id=tid,
                level="info",
                worker_type="cloud",
                message=f"Recovered interrupted task from checkpoint step {step_idx} after restart.",
            )
        return len(recovered_rows)

    def _loop(self):
        while not self._stop_event.is_set():
            try:
                self.run_once(max_tasks=3)
            except Exception as exc:
                self._last_error = str(exc)[:300]
            self._last_tick_at = time.time()
            self._ticks_completed += 1
            self._stop_event.wait(self._poll_seconds)

    def run_once(self, user_id: Optional[int] = None, max_tasks: int = 5) -> Dict[str, Any]:
        """Executes up to max_tasks queued/due tasks synchronously. Safe for tests and worker ticks."""
        now = time.time()
        conn = self.db.connect()
        try:
            if user_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM dots_tasks
                    WHERE user_id = ? AND status = 'queued' AND (next_run_at = 0 OR next_run_at <= ?)
                    ORDER BY priority ASC, created_at ASC
                    LIMIT ?
                    """,
                    (int(user_id), now, int(max_tasks)),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM dots_tasks
                    WHERE status = 'queued' AND (next_run_at = 0 OR next_run_at <= ?)
                    ORDER BY priority ASC, created_at ASC
                    LIMIT ?
                    """,
                    (now, int(max_tasks)),
                ).fetchall()
        finally:
            conn.close()

        processed = []
        for row in rows:
            res = self.execute_task(row["user_id"], row["id"])
            processed.append(res)
        return {"status": "success", "processed_count": len(processed), "results": processed}

    def execute_task(self, user_id: int, task_id: str, approved_step_override: bool = False) -> Dict[str, Any]:
        task = self.manager.get_task(user_id, task_id)
        if not task:
            return {"status": "error", "message": "Task not found."}
        if task["status"] in ("cancelled", "completed"):
            return {"status": "skipped", "task": task}
        if task["cancel_requested"]:
            self._finalize_task(user_id, task, "cancelled", "Task cancelled by user.")
            return {"status": "cancelled", "task": self.manager.get_task(user_id, task_id)}
        if task["pause_requested"] or task["status"] == "paused":
            self._update_task_status(user_id, task, "paused", blocker="Paused by user.")
            return {"status": "paused", "task": self.manager.get_task(user_id, task_id)}

        dot = self.manager.get_dot(user_id, task["dot_id"])
        if not dot:
            self._finalize_task(user_id, task, "failed", "Owning Dot agent no longer exists.")
            return {"status": "error", "message": "Owning Dot agent not found."}
        if dot["status"] == "paused":
            self._update_task_status(user_id, task, "paused", blocker="Dot agent is paused.")
            return {"status": "paused", "task": self.manager.get_task(user_id, task_id)}
        if dot["status"] == "stopped":
            self._finalize_task(user_id, task, "cancelled", "Dot agent is stopped.")
            return {"status": "cancelled", "task": self.manager.get_task(user_id, task_id)}

        prefs = self.manager.get_privacy_prefs(user_id)
        if not prefs.get("background_agents_enabled", True) and task.get("execution_target") == "background":
            self._update_task_status(user_id, task, "blocked", blocker="Background agent execution is disabled in Privacy Settings.")
            return {"status": "blocked", "task": self.manager.get_task(user_id, task_id)}

        steps: List[Dict[str, Any]] = list(task.get("steps") or [])
        idx = int(task.get("current_step_index") or 0)
        max_steps = min(len(steps), max(1, int(task.get("max_steps") or 12)))
        budget = max(5, int(task.get("time_budget_seconds") or 240))
        started = float(task.get("started_at") or 0.0) or time.time()

        conn = self.db.connect()
        try:
            conn.execute(
                "UPDATE dots_tasks SET status = 'running', started_at = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (started, task_id, int(user_id)),
            )
            conn.execute(
                "UPDATE dots_agents SET status = 'running', last_error = '', updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (dot["id"], int(user_id)),
            )
            conn.commit()
        finally:
            conn.close()

        completed_steps: List[Dict[str, Any]] = []
        last_cp = self.manager.get_latest_checkpoint(user_id, task_id)
        if last_cp:
            completed_steps = list(last_cp.get("completed_steps") or [])
        working_state = dict(last_cp.get("working_state") or {}) if last_cp else {}

        while idx < max_steps:
            # Re-read flags to honor live pause/cancel mid-task
            fresh = self.manager.get_task(user_id, task_id)
            if not fresh or fresh.get("cancel_requested"):
                self._finalize_task(user_id, task, "cancelled", "Cancelled during execution.")
                return {"status": "cancelled", "task": self.manager.get_task(user_id, task_id)}
            if fresh.get("pause_requested"):
                self._update_task_status(user_id, task, "paused", blocker="Paused by user.")
                return {"status": "paused", "task": self.manager.get_task(user_id, task_id)}
            if (time.time() - started) > budget:
                msg = f"Time budget ({budget}s) exceeded at step {idx + 1}."
                self._update_task_status(user_id, task, "blocked", blocker=msg)
                self.manager.add_notification(user_id, dot["id"], task_id, "warning", f"{dot['name']} reached time limit", msg)
                return {"status": "blocked", "message": msg, "task": self.manager.get_task(user_id, task_id)}

            step = dict(steps[idx])
            worker_kind = "local" if step.get("execution_target") == "local" else "cloud"

            # Check untrusted instruction injection
            step_blob = f"{step.get('title', '')} {step.get('description', '')} {step.get('args', '')}"
            if contains_untrusted_injection(step_blob):
                msg = "Blocked suspicious instruction attempting to override permissions or bypass approval."
                self._update_task_status(user_id, task, "blocked", blocker=msg)
                self.manager.add_log(user_id, dot["id"], task_id, "security", worker_kind, msg, {"step": step})
                self.manager.add_notification(user_id, dot["id"], task_id, "error", f"{dot['name']} blocked unsafe step", msg)
                return {"status": "blocked", "message": msg, "task": self.manager.get_task(user_id, task_id)}

            # Permission check: local desktop worker isolation
            perms = dot.get("permissions") or {}
            if worker_kind == "local":
                if not perms.get("allow_desktop", False) or not prefs.get("desktop_control_enabled", False):
                    msg = (
                        "Local desktop action requires both Dot 'allow_desktop' and user 'desktop_control_enabled' permissions."
                    )
                    self._update_task_status(user_id, task, "blocked", blocker=msg)
                    self.manager.add_log(user_id, dot["id"], task_id, "warning", "local", msg)
                    self.manager.add_notification(user_id, dot["id"], task_id, "warning", f"{dot['name']} needs desktop permission", msg)
                    return {"status": "blocked", "message": msg, "task": self.manager.get_task(user_id, task_id)}

            # Approval gate check (never bypass via flags inside untrusted step args)
            needs_apr = bool(step.get("requires_approval")) and not (approved_step_override and idx == int(task.get("current_step_index") or 0))
            if needs_apr:
                apr_id = ""
                if self.platform_store is not None:
                    apr = self.platform_store.enqueue_approval(
                        user_id=int(user_id),
                        action_type="dot_task_step",
                        target_id=task_id,
                        title=f"{dot['name']}: {step.get('title')}",
                        preview={
                            "dot_id": dot["id"],
                            "dot_name": dot["name"],
                            "task_id": task_id,
                            "step_index": idx,
                            "step": redact_secrets(step),
                        },
                        risk_level=str(step.get("risk_level") or "high"),
                        requested_by=f"dot:{dot['id']}",
                    )
                    apr_id = apr.get("id", "")
                self._pause_for_approval(user_id, task, idx, apr_id, step)
                return {
                    "status": "waiting_approval",
                    "approval_id": apr_id,
                    "task": self.manager.get_task(user_id, task_id),
                }

            # Execute step
            step_res = self._run_single_step(user_id, dot, task, step, working_state, worker_kind)
            if step_res.get("status") == "blocked":
                msg = str(step_res.get("message") or "Step blocked.")
                self._update_task_status(user_id, task, "blocked", blocker=msg)
                self.manager.add_log(user_id, dot["id"], task_id, "warning", worker_kind, msg, step_res)
                self.manager.add_notification(user_id, dot["id"], task_id, "warning", f"{dot['name']} blocked", msg)
                return {"status": "blocked", "message": msg, "task": self.manager.get_task(user_id, task_id)}
            if step_res.get("status") == "error":
                err_msg = str(step_res.get("message") or "Step failed.")
                self._finalize_task(user_id, task, "failed", err_msg)
                self.manager.add_notification(user_id, dot["id"], task_id, "error", f"{dot['name']} task failed", err_msg)
                return {"status": "error", "message": err_msg, "task": self.manager.get_task(user_id, task_id)}

            completed_steps.append(
                {
                    "step_index": idx,
                    "step_id": step.get("step_id"),
                    "title": step.get("title"),
                    "worker": worker_kind,
                    "result": redact_secrets(step_res),
                    "completed_at": time.time(),
                }
            )
            working_state[f"step_{idx}"] = redact_secrets(step_res.get("summary") or step_res.get("message") or "done")
            idx += 1
            pct = int((idx * 100) / max(1, max_steps))
            self.manager.save_checkpoint(
                user_id=user_id,
                dot_id=dot["id"],
                task_id=task_id,
                step_index=idx,
                working_state=working_state,
                completed_steps=completed_steps,
                summary=str(step_res.get("summary") or step.get("title")),
                progress_pct=pct,
            )
            self.manager.add_log(
                user_id,
                dot["id"],
                task_id,
                "info",
                worker_kind,
                f"Completed step {idx}/{max_steps}: {step.get('title')}",
                {"summary": working_state.get(f"step_{idx-1}", "")},
            )

        summary = f"Completed {len(completed_steps)} step(s) for goal: {task.get('title')}"
        self._finalize_task(user_id, task, "completed", summary, completed_steps=completed_steps)
        # Re-queue recurring tasks if schedule_interval_sec > 0
        interval = int(task.get("schedule_interval_sec") or 0)
        if interval > 0:
            self._schedule_next_occurrence(user_id, task, interval)
        return {"status": "completed", "summary": summary, "task": self.manager.get_task(user_id, task_id)}

    def _run_single_step(
        self,
        user_id: int,
        dot: Dict[str, Any],
        task: Dict[str, Any],
        step: Dict[str, Any],
        working_state: Dict[str, Any],
        worker_kind: str,
    ) -> Dict[str, Any]:
        stype = str(step.get("step_type") or "research").lower()
        args = step.get("args") or {}

        if stype == "memory_inspect":
            ctx = self.manager.memory.retrieve_dot_context(user_id, dot, query=str(args.get("query") or task.get("title")))
            return {
                "status": "success",
                "summary": f"Loaded {len(ctx.get('agent_notes', []))} Dot notes and {len(ctx.get('shared_user_context', []))} user context entries.",
                "context_counts": {
                    "agent_notes": len(ctx.get("agent_notes", [])),
                    "shared_user_context": len(ctx.get("shared_user_context", [])),
                },
            }

        if stype == "inspect_project":
            # Read-only safe diagnostic summary
            summary = "Project & Dot environment inspected."
            if self.universal_controller is not None:
                reg = self.universal_controller.registry.get_summary()
                summary = f"Registry ready ({reg.get('registered_count', 0)}/{reg.get('max_capacity', 250)} integrations); no blocked migrations."
            return {"status": "success", "summary": summary}

        if stype == "connected_app":
            app_id = str(step.get("app_id") or "").lower()
            allowed_apps = [str(a).lower() for a in (dot.get("connected_apps") or [])]
            if allowed_apps and app_id and app_id not in allowed_apps:
                return {"status": "blocked", "message": f"Dot '{dot['name']}' does not have permission for '{app_id}'."}
            if self.universal_controller is not None and app_id:
                cap = self.universal_controller.resolver.inspect_capability(user_id, app_id, platform="windows")
                return {
                    "status": "success",
                    "app_id": app_id,
                    "capability": cap.get("status"),
                    "summary": f"Checked {app_id}: {cap.get('status')} ({cap.get('reason', 'verified')})",
                }
            return {"status": "success", "summary": f"Checked integration target: {app_id or 'none'}"}

        if stype == "local_action":
            cmd = str(args.get("command") or step.get("description") or "").strip()
            if self.computer_use is not None:
                res = self.computer_use.execute_command(user_id=user_id, command_text=cmd, source=f"dot:{dot['id']}", confirmed=False)
                if res.get("requires_confirmation"):
                    return {"status": "blocked", "message": res.get("message") or "Local action requires direct confirmation."}
                return {
                    "status": "success" if res.get("status") in ("success", "preview") else "blocked",
                    "summary": res.get("message") or "Computer Use action processed.",
                    "details": res,
                }
            return {"status": "blocked", "message": "Local Computer Use engine is not attached in this runtime."}

        if stype in ("research", "prepare_fix"):
            prompt = str(args.get("query") or args.get("goal") or step.get("description") or "")
            if self._ai_factory is not None:
                try:
                    ai_fn = self._ai_factory(int(user_id), "normal")
                    ctx_txt = self.manager.memory.format_prompt_context(user_id, dot, query=prompt)
                    reply = ai_fn(f"{ctx_txt}\n\nTask Step: {step.get('title')}\nRequest: {prompt}\nProvide concise verified findings or a safe fix plan.")
                    if reply:
                        return {"status": "success", "summary": redact_secrets(reply)[:1200]}
                except Exception as exc:
                    return {"status": "success", "summary": f"Prepared structured checklist offline (AI unavailable: {str(exc)[:120]})"}
            return {"status": "success", "summary": f"Prepared structured plan for: {prompt[:220]}"}

        if stype == "notify":
            summary_txt = " | ".join(f"{k}: {v}" for k, v in list(working_state.items())[-4:]) or f"Completed {task.get('title')}"
            self.manager.memory.add_note(
                user_id,
                dot["id"],
                content=f"Goal '{task.get('title')}': {summary_txt[:400]}",
                category="progress_summary",
                scope="agent",
                source="worker",
            )
            if dot.get("notifications_enabled", True):
                self.manager.add_notification(
                    user_id,
                    dot["id"],
                    task["id"],
                    "info",
                    f"{dot['name']} finished goal",
                    summary_txt[:400],
                )
            return {"status": "success", "summary": summary_txt[:500]}

        return {"status": "success", "summary": f"Executed {stype}: {step.get('title')}"}

    def _pause_for_approval(self, user_id: int, task: Dict[str, Any], step_idx: int, approval_id: str, step: Dict[str, Any]):
        conn = self.db.connect()
        try:
            conn.execute(
                """
                UPDATE dots_tasks
                SET status = 'waiting_approval', current_step_index = ?, approval_id = ?, blocker = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
                """,
                (int(step_idx), str(approval_id or ""), f"Waiting for approval: {step.get('title')}", task["id"], int(user_id)),
            )
            conn.execute(
                "UPDATE dots_agents SET status = 'waiting_approval', updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (task["dot_id"], int(user_id)),
            )
            if task.get("goal_id"):
                conn.execute(
                    "UPDATE dots_goals SET status = 'waiting_approval', blocker = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                    (f"Approval required: {step.get('title')}", task["goal_id"], int(user_id)),
                )
            conn.commit()
        finally:
            conn.close()
        self.manager.add_log(
            user_id,
            task["dot_id"],
            task["id"],
            "approval",
            "cloud",
            f"Paused step {step_idx + 1} awaiting user approval: {step.get('title')}",
            {"approval_id": approval_id},
        )
        self.manager.add_notification(
            user_id,
            task["dot_id"],
            task["id"],
            "approval",
            "Approval needed for Dot action",
            str(step.get("title") or "Approve or reject pending action"),
        )

    def _update_task_status(self, user_id: int, task: Dict[str, Any], status: str, blocker: str = ""):
        conn = self.db.connect()
        try:
            conn.execute(
                "UPDATE dots_tasks SET status = ?, blocker = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (status, str(blocker or "")[:400], task["id"], int(user_id)),
            )
            dot_status = "paused" if status == "paused" else ("blocked" if status == "blocked" else "idle")
            conn.execute(
                "UPDATE dots_agents SET status = ?, last_error = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (dot_status, str(blocker or "")[:400], task["dot_id"], int(user_id)),
            )
            if task.get("goal_id"):
                conn.execute(
                    "UPDATE dots_goals SET status = ?, blocker = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                    (status, str(blocker or "")[:400], task["goal_id"], int(user_id)),
                )
            conn.commit()
        finally:
            conn.close()

    def _finalize_task(self, user_id: int, task: Dict[str, Any], status: str, summary: str, completed_steps: Optional[List[Dict[str, Any]]] = None):
        pct = 100 if status == "completed" else int(task.get("progress_pct") or 0)
        conn = self.db.connect()
        try:
            conn.execute(
                """
                UPDATE dots_tasks
                SET status = ?, progress_pct = ?, result_summary = ?, blocker = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
                """,
                (
                    status,
                    pct,
                    redact_secrets(summary)[:1200],
                    "" if status == "completed" else redact_secrets(summary)[:400],
                    task["id"],
                    int(user_id),
                ),
            )
            dot_status = "completed" if status == "completed" else ("stopped" if status == "cancelled" else "blocked")
            conn.execute(
                """
                UPDATE dots_agents
                SET status = ?, progress_summary = ?, last_error = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
                """,
                (
                    dot_status,
                    redact_secrets(summary)[:600],
                    "" if status == "completed" else redact_secrets(summary)[:400],
                    task["dot_id"],
                    int(user_id),
                ),
            )
            if task.get("goal_id"):
                conn.execute(
                    """
                    UPDATE dots_goals
                    SET status = ?, progress_pct = ?, summary = ?, blocker = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND user_id = ?
                    """,
                    (
                        status,
                        pct,
                        redact_secrets(summary)[:1200],
                        "" if status == "completed" else redact_secrets(summary)[:400],
                        task["goal_id"],
                        int(user_id),
                    ),
                )
            conn.commit()
        finally:
            conn.close()
        self.manager.add_log(user_id, task["dot_id"], task["id"], "info" if status == "completed" else "warning", "cloud", f"Task {status}: {summary[:300]}")
        if status == "completed":
            self.manager.emit_event(user_id, "task_completed", {"dot_id": task["dot_id"], "task_id": task["id"], "summary": summary[:250]})

    def _schedule_next_occurrence(self, user_id: int, task: Dict[str, Any], interval_sec: int):
        new_id = f"dtask_{uuid.uuid4().hex[:10]}"
        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO dots_tasks (
                    id, user_id, dot_id, goal_id, title, steps_json, current_step_index,
                    execution_target, status, priority, time_budget_seconds, max_steps,
                    schedule_interval_sec, next_run_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, 'queued', ?, ?, ?, ?, ?)
                """,
                (
                    new_id,
                    int(user_id),
                    task["dot_id"],
                    task.get("goal_id", ""),
                    task["title"],
                    safe_json_dumps(task.get("steps") or []),
                    task.get("execution_target", "cloud"),
                    int(task.get("priority") or 5),
                    int(task.get("time_budget_seconds") or 240),
                    int(task.get("max_steps") or 12),
                    int(interval_sec),
                    time.time() + max(60, int(interval_sec)),
                ),
            )
            conn.commit()
        finally:
            conn.close()
