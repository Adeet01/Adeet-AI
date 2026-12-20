"""
Adeet Dots — Personal Proactive AI Agents Coordinator.
Unified facade for Dot profiles, goal planning, persistent task queues,
checkpoints, per-Dot memory, rules/delegation, privacy settings, and worker orchestration.
"""

import uuid
from typing import Any, Callable, Dict, List, Optional

from core.dots.memory_bridge import DotMemoryBridge
from core.dots.models import (
    DEFAULT_PRIVACY_PREFS,
    DOT_TEMPLATES,
    DotsDB,
    json_loads_safe,
    redact_secrets,
    safe_json_dumps,
)
from core.dots.planner import GoalPlanner
from core.dots.rules_engine import DotRulesEngine
from core.dots.worker import DotsExecutionWorker


class AdeetDotsManager:
    def __init__(
        self,
        db_path: Optional[str] = None,
        platform_store=None,
        universal_memory=None,
        universal_controller=None,
        computer_use=None,
    ):
        self.db = DotsDB(db_path=db_path)
        self.platform_store = platform_store
        self.memory = DotMemoryBridge(self.db, universal_memory=universal_memory)
        self.planner = GoalPlanner()
        self.rules = DotRulesEngine(self.db, platform_store=platform_store)
        self.worker = DotsExecutionWorker(
            manager=self,
            db=self.db,
            platform_store=platform_store,
            universal_controller=universal_controller,
            computer_use=computer_use,
        )

    def attach_computer_use(self, computer_use):
        self.worker.computer_use = computer_use

    def set_ai_factory(self, fn: Callable[[int, str], Callable[[str], str]]):
        self.worker.set_ai_factory(fn)

    def list_templates(self) -> List[Dict[str, Any]]:
        return [dict(t) for t in DOT_TEMPLATES]

    # ── Privacy & First-Run Preferences ──
    def get_privacy_prefs(self, user_id: int) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            row = conn.execute(
                "SELECT prefs_json, first_run_completed FROM dots_privacy_prefs WHERE user_id = ?",
                (int(user_id),),
            ).fetchone()
            merged = dict(DEFAULT_PRIVACY_PREFS)
            first_run = False
            if row:
                merged.update(json_loads_safe(row["prefs_json"], {}))
                first_run = bool(row["first_run_completed"])
            merged["first_run_completed"] = first_run
            return merged
        finally:
            conn.close()

    def update_privacy_prefs(self, user_id: int, patch: Dict[str, Any]) -> Dict[str, Any]:
        cur = self.get_privacy_prefs(user_id)
        for key in DEFAULT_PRIVACY_PREFS:
            if key in patch:
                if isinstance(DEFAULT_PRIVACY_PREFS[key], bool):
                    cur[key] = bool(patch[key])
                elif isinstance(DEFAULT_PRIVACY_PREFS[key], int):
                    try:
                        cur[key] = int(patch[key])
                    except Exception:
                        cur[key] = DEFAULT_PRIVACY_PREFS[key]
                else:
                    raw_s = "" if patch[key] is None else str(patch[key])
                    cur[key] = (raw_s if key == "voice_microphone" else (raw_s or str(DEFAULT_PRIVACY_PREFS[key])))[:80]
        first_run = bool(patch.get("first_run_completed", cur.get("first_run_completed", False)))
        clean_store = {k: cur[k] for k in DEFAULT_PRIVACY_PREFS}
        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO dots_privacy_prefs (user_id, prefs_json, first_run_completed, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(user_id) DO UPDATE SET
                    prefs_json = excluded.prefs_json,
                    first_run_completed = excluded.first_run_completed,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (int(user_id), safe_json_dumps(clean_store), 1 if first_run else 0),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get_privacy_prefs(user_id)

    # ── Dot Profiles CRUD ──
    def create_dot(self, user_id: int, spec: Dict[str, Any]) -> Dict[str, Any]:
        tpl_id = str(spec.get("template_id") or "").strip().lower()
        tpl = next((t for t in DOT_TEMPLATES if t["template_id"] == tpl_id), None)
        base = dict(tpl) if tpl else {}

        name = redact_secrets(str(spec.get("name") or base.get("name") or "").strip())[:100]
        if not name:
            return {"status": "error", "message": "Dot name is required."}

        did = f"dot_{uuid.uuid4().hex[:10]}"
        avatar = str(spec.get("avatar") or base.get("avatar") or "🤖")[:16]
        role = redact_secrets(str(spec.get("role") or base.get("role") or "Personal Assistant"))[:160]
        personality = redact_secrets(str(spec.get("personality") or base.get("personality") or "Helpful, precise, privacy-conscious."))[:400]
        instructions = redact_secrets(str(spec.get("instructions") or base.get("instructions") or ""))[:2000]
        responsibilities = spec.get("responsibilities") if isinstance(spec.get("responsibilities"), list) else list(base.get("responsibilities") or [])
        connected_apps = spec.get("connected_apps") if isinstance(spec.get("connected_apps"), list) else list(base.get("connected_apps") or [])
        perms = dict(base.get("permissions") or {
            "allow_web": True,
            "allow_connected_apps": True,
            "allow_desktop": False,
            "allow_notifications": True,
            "allow_delegation": False,
            "auto_approve_safe": True,
            "max_steps": 12,
            "time_budget_seconds": 240,
        })
        if isinstance(spec.get("permissions"), dict):
            for k, v in spec["permissions"].items():
                if k in perms:
                    perms[k] = v

        memory_scope = str(spec.get("memory_scope") or "isolated").lower()
        if memory_scope not in ("isolated", "project", "shared_user"):
            memory_scope = "isolated"
        exec_target = str(spec.get("execution_target") or base.get("execution_target") or "cloud").lower()
        if exec_target not in ("cloud", "local", "hybrid"):
            exec_target = "cloud"
        notif = 1 if spec.get("notifications_enabled", True) else 0

        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO dots_agents (
                    id, user_id, name, avatar, role, personality, instructions,
                    responsibilities_json, connected_apps_json, permissions_json,
                    custom_rules_json, memory_scope, execution_target, status, notifications_enabled
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'idle', ?)
                """,
                (
                    did,
                    int(user_id),
                    name,
                    avatar,
                    role,
                    personality,
                    instructions,
                    safe_json_dumps(responsibilities[:20]),
                    safe_json_dumps([str(a).lower() for a in connected_apps[:30]]),
                    safe_json_dumps(perms),
                    safe_json_dumps(spec.get("custom_rules") or []),
                    memory_scope,
                    exec_target,
                    notif,
                ),
            )
            conn.commit()
        finally:
            conn.close()

        self.add_log(user_id, did, level="info", worker_type="cloud", message=f"Created Dot '{name}' ({exec_target}).")
        return {"status": "success", "dot": self.get_dot(user_id, did)}

    def get_dot(self, user_id: int, dot_id: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM dots_agents WHERE user_id = ? AND id = ?", (int(user_id), str(dot_id))).fetchone()
            return self._dot_row(row) if row else None
        finally:
            conn.close()

    def list_dots(self, user_id: int) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute("SELECT * FROM dots_agents WHERE user_id = ? ORDER BY updated_at DESC, created_at DESC", (int(user_id),)).fetchall()
            return [self._dot_row(r) for r in rows]
        finally:
            conn.close()

    def update_dot(self, user_id: int, dot_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        dot = self.get_dot(user_id, dot_id)
        if not dot:
            return {"status": "error", "message": "Dot not found."}
        # Note: block external/self permission elevation unless caller is direct user endpoint
        fields = []
        vals: List[Any] = []
        for col, key, limit in (
            ("name", "name", 100),
            ("avatar", "avatar", 16),
            ("role", "role", 160),
            ("personality", "personality", 400),
            ("instructions", "instructions", 2000),
        ):
            if key in patch:
                fields.append(f"{col} = ?")
                vals.append(redact_secrets(str(patch[key] or "").strip())[:limit])
        if "responsibilities" in patch and isinstance(patch["responsibilities"], list):
            fields.append("responsibilities_json = ?")
            vals.append(safe_json_dumps(patch["responsibilities"][:20]))
        if "connected_apps" in patch and isinstance(patch["connected_apps"], list):
            fields.append("connected_apps_json = ?")
            vals.append(safe_json_dumps([str(a).lower() for a in patch["connected_apps"][:30]]))
        if "permissions" in patch and isinstance(patch["permissions"], dict) and not patch.get("_from_agent_self"):
            merged = dict(dot["permissions"])
            for k, v in patch["permissions"].items():
                if k in merged:
                    merged[k] = v
            fields.append("permissions_json = ?")
            vals.append(safe_json_dumps(merged))
        if "memory_scope" in patch and patch["memory_scope"] in ("isolated", "project", "shared_user"):
            fields.append("memory_scope = ?")
            vals.append(patch["memory_scope"])
        if "execution_target" in patch and patch["execution_target"] in ("cloud", "local", "hybrid"):
            fields.append("execution_target = ?")
            vals.append(patch["execution_target"])
        if "notifications_enabled" in patch:
            fields.append("notifications_enabled = ?")
            vals.append(1 if patch["notifications_enabled"] else 0)
        if not fields:
            return {"status": "success", "dot": dot}
        fields.append("updated_at = CURRENT_TIMESTAMP")
        vals.extend([int(user_id), str(dot_id)])
        conn = self.db.connect()
        try:
            conn.execute(f"UPDATE dots_agents SET {', '.join(fields)} WHERE user_id = ? AND id = ?", tuple(vals))
            conn.commit()
        finally:
            conn.close()
        return {"status": "success", "dot": self.get_dot(user_id, dot_id)}

    def delete_dot(self, user_id: int, dot_id: str) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            cur = conn.execute("DELETE FROM dots_agents WHERE user_id = ? AND id = ?", (int(user_id), str(dot_id)))
            conn.execute("DELETE FROM dots_tasks WHERE user_id = ? AND dot_id = ?", (int(user_id), str(dot_id)))
            conn.execute("DELETE FROM dots_goals WHERE user_id = ? AND dot_id = ?", (int(user_id), str(dot_id)))
            conn.execute("DELETE FROM dots_memory_notes WHERE user_id = ? AND dot_id = ?", (int(user_id), str(dot_id)))
            conn.commit()
            if cur.rowcount == 0:
                return {"status": "error", "message": "Dot not found."}
        finally:
            conn.close()
        return {"status": "success", "deleted_id": dot_id}

    def control_dot(self, user_id: int, dot_id: str, action: str) -> Dict[str, Any]:
        dot = self.get_dot(user_id, dot_id)
        if not dot:
            return {"status": "error", "message": "Dot not found."}
        act = str(action or "").strip().lower()
        conn = self.db.connect()
        try:
            if act == "pause":
                conn.execute("UPDATE dots_agents SET status = 'paused', updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?", (int(user_id), dot_id))
                conn.execute("UPDATE dots_tasks SET pause_requested = 1, status = CASE WHEN status IN ('queued','running') THEN 'paused' ELSE status END, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND dot_id = ? AND status IN ('queued','running')", (int(user_id), dot_id))
            elif act == "resume":
                conn.execute("UPDATE dots_agents SET status = 'idle', updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?", (int(user_id), dot_id))
                conn.execute("UPDATE dots_tasks SET pause_requested = 0, status = CASE WHEN status = 'paused' THEN 'queued' ELSE status END, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND dot_id = ? AND status = 'paused'", (int(user_id), dot_id))
            elif act == "stop":
                conn.execute("UPDATE dots_agents SET status = 'stopped', updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?", (int(user_id), dot_id))
                conn.execute("UPDATE dots_tasks SET cancel_requested = 1, status = CASE WHEN status IN ('queued','running','paused','waiting_approval') THEN 'cancelled' ELSE status END, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND dot_id = ? AND status IN ('queued','running','paused','waiting_approval')", (int(user_id), dot_id))
            else:
                return {"status": "error", "message": f"Unsupported control action '{act}'."}
            conn.commit()
        finally:
            conn.close()
        self.add_log(user_id, dot_id, level="info", worker_type="cloud", message=f"Dot control action applied: {act}")
        return {"status": "success", "dot": self.get_dot(user_id, dot_id)}

    # ── Goals, Tasks & Checkpoints ──
    def assign_goal(
        self,
        user_id: int,
        dot_id: str,
        goal_text: str,
        auto_run: bool = False,
        schedule_interval_sec: int = 0,
        ai_generator_fn: Optional[Callable[[str], str]] = None,
    ) -> Dict[str, Any]:
        dot = self.get_dot(user_id, dot_id)
        if not dot:
            return {"status": "error", "message": "Dot not found."}
        clean_goal = redact_secrets(str(goal_text or "").strip())
        if not clean_goal:
            return {"status": "error", "message": "Goal description is required."}

        steps = self.planner.build_plan(clean_goal, dot, ai_generator_fn=ai_generator_fn)
        gid = f"dgoal_{uuid.uuid4().hex[:10]}"
        tid = f"dtask_{uuid.uuid4().hex[:10]}"
        perms = dot.get("permissions") or {}

        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO dots_goals (id, user_id, dot_id, goal_text, plan_json, status, progress_pct)
                VALUES (?, ?, ?, ?, ?, 'queued', 0)
                """,
                (gid, int(user_id), dot_id, clean_goal[:1000], safe_json_dumps(steps)),
            )
            conn.execute(
                """
                INSERT INTO dots_tasks (
                    id, user_id, dot_id, goal_id, title, steps_json, current_step_index,
                    execution_target, status, priority, time_budget_seconds, max_steps,
                    schedule_interval_sec, next_run_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, 'queued', 5, ?, ?, ?, 0)
                """,
                (
                    tid,
                    int(user_id),
                    dot_id,
                    gid,
                    clean_goal[:180],
                    safe_json_dumps(steps),
                    dot.get("execution_target") or "cloud",
                    int(perms.get("time_budget_seconds") or 240),
                    int(perms.get("max_steps") or 12),
                    int(schedule_interval_sec or 0),
                ),
            )
            conn.execute(
                "UPDATE dots_agents SET active_goal_id = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?",
                (gid, int(user_id), dot_id),
            )
            conn.commit()
        finally:
            conn.close()

        self.save_checkpoint(user_id, dot_id, tid, 0, {"goal": clean_goal}, [], "Plan created", 0)
        self.add_log(user_id, dot_id, tid, "info", "cloud", f"Planned {len(steps)} steps for goal: {clean_goal[:140]}")

        exec_res = None
        if auto_run:
            exec_res = self.worker.execute_task(user_id, tid)

        return {
            "status": "success",
            "goal": self.get_goal(user_id, gid),
            "task": self.get_task(user_id, tid),
            "execution": exec_res,
        }

    def get_goal(self, user_id: int, goal_id: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM dots_goals WHERE user_id = ? AND id = ?", (int(user_id), str(goal_id))).fetchone()
            if not row:
                return None
            return {
                "id": row["id"],
                "dot_id": row["dot_id"],
                "goal_text": row["goal_text"],
                "plan": json_loads_safe(row["plan_json"], []),
                "status": row["status"],
                "progress_pct": row["progress_pct"],
                "summary": row["summary"],
                "blocker": row["blocker"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        finally:
            conn.close()

    def get_task(self, user_id: int, task_id: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM dots_tasks WHERE user_id = ? AND id = ?", (int(user_id), str(task_id))).fetchone()
            return self._task_row(row) if row else None
        finally:
            conn.close()

    def list_tasks(self, user_id: int, dot_id: Optional[str] = None, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            clauses = ["user_id = ?"]
            args: List[Any] = [int(user_id)]
            if dot_id:
                clauses.append("dot_id = ?")
                args.append(str(dot_id))
            if status:
                clauses.append("status = ?")
                args.append(str(status))
            args.append(max(1, min(200, int(limit or 50))))
            rows = conn.execute(
                f"SELECT * FROM dots_tasks WHERE {' AND '.join(clauses)} ORDER BY updated_at DESC, created_at DESC LIMIT ?",
                tuple(args),
            ).fetchall()
            return [self._task_row(r) for r in rows]
        finally:
            conn.close()

    def control_task(self, user_id: int, task_id: str, action: str) -> Dict[str, Any]:
        task = self.get_task(user_id, task_id)
        if not task:
            return {"status": "error", "message": "Task not found."}
        act = str(action or "").strip().lower()
        conn = self.db.connect()
        try:
            if act == "pause":
                conn.execute("UPDATE dots_tasks SET pause_requested = 1, status = 'paused', updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?", (int(user_id), task_id))
            elif act == "resume":
                conn.execute("UPDATE dots_tasks SET pause_requested = 0, status = 'queued', updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?", (int(user_id), task_id))
            elif act == "cancel":
                conn.execute("UPDATE dots_tasks SET cancel_requested = 1, status = 'cancelled', updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?", (int(user_id), task_id))
            elif act == "run_now":
                conn.execute("UPDATE dots_tasks SET pause_requested = 0, status = 'queued', next_run_at = 0, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?", (int(user_id), task_id))
            else:
                return {"status": "error", "message": f"Unsupported task control '{act}'."}
            conn.commit()
        finally:
            conn.close()
        if act == "run_now":
            return self.worker.execute_task(user_id, task_id)
        return {"status": "success", "task": self.get_task(user_id, task_id)}

    def handle_task_approval_decision(self, user_id: int, task_id: str, approved: bool, edited_step: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        task = self.get_task(user_id, task_id)
        if not task:
            return {"status": "error", "message": "Task not found."}
        if not approved:
            self.worker._finalize_task(user_id, task, "cancelled", "User rejected pending action in Approval Queue.")
            return {"status": "rejected", "task": self.get_task(user_id, task_id)}
        if isinstance(edited_step, dict):
            steps = list(task.get("steps") or [])
            idx = int(task.get("current_step_index") or 0)
            if 0 <= idx < len(steps):
                steps[idx].update({k: v for k, v in edited_step.items() if k in ("title", "description", "args")})
                conn = self.db.connect()
                try:
                    conn.execute("UPDATE dots_tasks SET steps_json = ? WHERE user_id = ? AND id = ?", (safe_json_dumps(steps), int(user_id), task_id))
                    conn.commit()
                finally:
                    conn.close()
        conn = self.db.connect()
        try:
            conn.execute("UPDATE dots_tasks SET status = 'queued', blocker = '', updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?", (int(user_id), task_id))
            conn.commit()
        finally:
            conn.close()
        return self.worker.execute_task(user_id, task_id, approved_step_override=True)

    def save_checkpoint(
        self,
        user_id: int,
        dot_id: str,
        task_id: str,
        step_index: int,
        working_state: Dict[str, Any],
        completed_steps: List[Dict[str, Any]],
        summary: str,
        progress_pct: int,
    ) -> str:
        cid = f"dcp_{uuid.uuid4().hex[:10]}"
        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO dots_checkpoints (id, user_id, dot_id, task_id, step_index, working_state_json, completed_steps_json, summary)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    int(user_id),
                    str(dot_id),
                    str(task_id),
                    int(step_index),
                    safe_json_dumps(working_state),
                    safe_json_dumps(completed_steps),
                    redact_secrets(summary)[:500],
                ),
            )
            conn.execute(
                "UPDATE dots_tasks SET current_step_index = ?, progress_pct = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (int(step_index), int(progress_pct), str(task_id), int(user_id)),
            )
            conn.commit()
        finally:
            conn.close()
        return cid

    def get_latest_checkpoint(self, user_id: int, task_id: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute(
                "SELECT * FROM dots_checkpoints WHERE user_id = ? AND task_id = ? ORDER BY rowid DESC LIMIT 1",
                (int(user_id), str(task_id)),
            ).fetchone()
            if not row:
                return None
            return {
                "id": row["id"],
                "task_id": row["task_id"],
                "step_index": row["step_index"],
                "working_state": json_loads_safe(row["working_state_json"], {}),
                "completed_steps": json_loads_safe(row["completed_steps_json"], []),
                "summary": row["summary"],
                "created_at": row["created_at"],
            }
        finally:
            conn.close()

    # ── Agent-to-Agent Delegation & Event Emission ──
    def delegate_task(self, user_id: int, from_dot_id: str, to_dot_id: str, objective: str, auto_run: bool = False) -> Dict[str, Any]:
        src = self.get_dot(user_id, from_dot_id)
        dst = self.get_dot(user_id, to_dot_id)
        if not src or not dst:
            return {"status": "error", "message": "Source or target Dot not found."}
        if not (src.get("permissions") or {}).get("allow_delegation", False):
            return {"status": "blocked", "message": f"Dot '{src['name']}' is not permitted to delegate tasks."}
        res = self.assign_goal(user_id, to_dot_id, f"[Delegated by {src['name']}] {objective}", auto_run=auto_run)
        if res.get("status") != "success":
            return res
        del_id = f"ddel_{uuid.uuid4().hex[:10]}"
        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO dots_delegations (id, user_id, from_dot_id, to_dot_id, objective, child_task_id, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (del_id, int(user_id), from_dot_id, to_dot_id, redact_secrets(objective)[:400], res["task"]["id"], res["task"]["status"]),
            )
            conn.commit()
        finally:
            conn.close()
        return {"status": "success", "delegation_id": del_id, "task": res["task"]}

    def emit_event(self, user_id: int, event_name: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        matched = self.rules.match_event_rules(user_id, event_name, payload)
        triggered = []
        for rule in matched:
            target_dot_id = rule.get("dot_id")
            if not target_dot_id:
                dots = self.list_dots(user_id)
                target_dot_id = dots[0]["id"] if dots else ""
            if not target_dot_id:
                continue
            actions = rule.get("actions") or []
            desc = f"Rule '{rule['name']}' triggered by event '{event_name}'."
            res = self.assign_goal(user_id, target_dot_id, desc, auto_run=False)
            self.rules.mark_rule_run(user_id, rule["id"], "queued" if res.get("status") == "success" else "error")
            triggered.append({"rule_id": rule["id"], "task_id": (res.get("task") or {}).get("id")})
        return {"status": "success", "event": event_name, "triggered": triggered}

    # ── Logs & Notifications ──
    def add_log(self, user_id: int, dot_id: str, task_id: str = "", level: str = "info", worker_type: str = "cloud", message: str = "", details: Any = None):
        lid = f"dlog_{uuid.uuid4().hex[:10]}"
        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO dots_logs (id, user_id, dot_id, task_id, level, worker_type, message, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (lid, int(user_id), str(dot_id), str(task_id or ""), str(level or "info"), str(worker_type or "cloud"), redact_secrets(message)[:500], safe_json_dumps(details or {})),
            )
            conn.commit()
        finally:
            conn.close()

    def list_logs(self, user_id: int, dot_id: Optional[str] = None, limit: int = 80) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            if dot_id:
                rows = conn.execute(
                    "SELECT * FROM dots_logs WHERE user_id = ? AND dot_id = ? ORDER BY rowid DESC LIMIT ?",
                    (int(user_id), str(dot_id), int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM dots_logs WHERE user_id = ? ORDER BY rowid DESC LIMIT ?",
                    (int(user_id), int(limit)),
                ).fetchall()
            return [
                {
                    "id": r["id"],
                    "dot_id": r["dot_id"],
                    "task_id": r["task_id"],
                    "level": r["level"],
                    "worker_type": r["worker_type"],
                    "message": r["message"],
                    "details": json_loads_safe(r["details_json"], {}),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]
        finally:
            conn.close()

    def add_notification(self, user_id: int, dot_id: str, task_id: str, kind: str, title: str, body: str):
        nid = f"dnot_{uuid.uuid4().hex[:10]}"
        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO dots_notifications (id, user_id, dot_id, task_id, kind, title, body, read_flag)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (nid, int(user_id), str(dot_id), str(task_id or ""), str(kind or "info"), redact_secrets(title)[:160], redact_secrets(body)[:500]),
            )
            conn.commit()
        finally:
            conn.close()

    def list_notifications(self, user_id: int, unread_only: bool = False, limit: int = 40) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            q = "SELECT * FROM dots_notifications WHERE user_id = ?"
            if unread_only:
                q += " AND read_flag = 0"
            q += " ORDER BY rowid DESC LIMIT ?"
            rows = conn.execute(q, (int(user_id), int(limit))).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def mark_notification_read(self, user_id: int, notif_id: str) -> bool:
        conn = self.db.connect()
        try:
            cur = conn.execute("UPDATE dots_notifications SET read_flag = 1 WHERE user_id = ? AND id = ?", (int(user_id), str(notif_id)))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def get_dashboard_snapshot(self, user_id: int) -> Dict[str, Any]:
        dots = self.list_dots(user_id)
        tasks = self.list_tasks(user_id, limit=60)
        approvals = self.platform_store.list_approvals(int(user_id), status="pending") if self.platform_store else []
        return {
            "status": "success",
            "dots": dots,
            "templates": self.list_templates(),
            "tasks": tasks,
            "pending_approvals": approvals,
            "rules": self.rules.list_rules(user_id),
            "notifications": self.list_notifications(user_id, limit=30),
            "logs": self.list_logs(user_id, limit=50),
            "privacy": self.get_privacy_prefs(user_id),
            "worker": self.worker.get_status(),
        }

    def _dot_row(self, row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "name": row["name"],
            "avatar": row["avatar"],
            "role": row["role"],
            "personality": row["personality"],
            "instructions": row["instructions"],
            "responsibilities": json_loads_safe(row["responsibilities_json"], []),
            "connected_apps": json_loads_safe(row["connected_apps_json"], []),
            "permissions": json_loads_safe(row["permissions_json"], {}),
            "custom_rules": json_loads_safe(row["custom_rules_json"], []),
            "memory_scope": row["memory_scope"],
            "execution_target": row["execution_target"],
            "status": row["status"],
            "notifications_enabled": bool(row["notifications_enabled"]),
            "progress_summary": row["progress_summary"] or "",
            "last_error": row["last_error"] or "",
            "active_goal_id": row["active_goal_id"] or "",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _task_row(self, row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "dot_id": row["dot_id"],
            "goal_id": row["goal_id"] or "",
            "title": row["title"],
            "steps": json_loads_safe(row["steps_json"], []),
            "current_step_index": row["current_step_index"],
            "execution_target": row["execution_target"],
            "status": row["status"],
            "priority": row["priority"],
            "progress_pct": row["progress_pct"],
            "blocker": row["blocker"] or "",
            "result_summary": row["result_summary"] or "",
            "approval_id": row["approval_id"] or "",
            "time_budget_seconds": row["time_budget_seconds"],
            "max_steps": row["max_steps"],
            "cancel_requested": bool(row["cancel_requested"]),
            "pause_requested": bool(row["pause_requested"]),
            "schedule_interval_sec": row["schedule_interval_sec"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
