"""
Universal Automation Builder & Server-Side Background Scheduler.
Supports Trigger / Condition / Multi-Step Actions / Approval Gate / Enable / Disable /
Edit / Delete / Test / Execution History without relying on open browser tabs.
"""

import datetime
import json
import secrets
import threading
import time
from typing import Any, Dict, List, Optional

from core.platform_store import PlatformStore, redact_secrets


class UniversalAutomationBuilder:
    def __init__(self, store: PlatformStore, router=None):
        self.store = store
        self.router = router
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._init_tables()

    def _init_tables(self):
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            CREATE TABLE IF NOT EXISTS universal_workflows (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                trigger_json TEXT NOT NULL,
                conditions_json TEXT DEFAULT '{}',
                actions_json TEXT NOT NULL,
                schedule_json TEXT DEFAULT '{}',
                requires_approval INTEGER DEFAULT 0,
                approved_by_user INTEGER DEFAULT 0,
                enabled INTEGER DEFAULT 0,
                last_run_at TEXT DEFAULT '',
                last_status TEXT DEFAULT '',
                last_error TEXT DEFAULT '',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cur.execute("""
            CREATE TABLE IF NOT EXISTS universal_workflow_runs (
                id TEXT PRIMARY KEY,
                workflow_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                status TEXT NOT NULL,
                trigger_source TEXT NOT NULL,
                result_json TEXT DEFAULT '{}',
                error_message TEXT DEFAULT '',
                ran_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)
            conn.commit()

    def _needs_approval(self, actions: List[Dict[str, Any]]) -> bool:
        for a in (actions or []):
            act = str((a or {}).get("action") or "").lower()
            if act in ("publish_post", "send_email", "send_message", "submit_post", "delete_item", "run_command", "control_device", "turn_off"):
                return True
        return False

    def create_workflow(
        self,
        user_id: Any,
        name: str,
        trigger: Dict[str, Any],
        actions: List[Dict[str, Any]],
        conditions: Optional[Dict[str, Any]] = None,
        schedule: Optional[Dict[str, Any]] = None,
        enabled: bool = True,
    ) -> Dict[str, Any]:
        clean = str(name or "").strip()[:140]
        if not clean or not isinstance(actions, list) or not actions:
            return {"status": "error", "message": "Workflow name and at least one action are required."}

        req_apr = self._needs_approval(actions)
        wid = f"uwf_{secrets.token_hex(8)}"
        is_enabled = False if req_apr else bool(enabled)

        with self.store.auth._get_connection() as conn:
            conn.cursor().execute("""
            INSERT INTO universal_workflows
            (id, user_id, name, trigger_json, conditions_json, actions_json, schedule_json, requires_approval, approved_by_user, enabled)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                wid,
                str(user_id),
                clean,
                json.dumps(trigger or {"type": "manual"}),
                json.dumps(conditions or {}),
                json.dumps(redact_secrets(actions)),
                json.dumps(schedule or {}),
                1 if req_apr else 0,
                0 if req_apr else 1,
                1 if is_enabled else 0,
            ))
            conn.commit()

        wf = self.get_workflow(user_id, wid)
        approval = None
        if req_apr:
            approval = self.store.enqueue_approval(
                user_id=user_id,
                action_type="universal_workflow_enable",
                target_id=wid,
                title=f"Approve Workflow: {clean}",
                preview={"workflow_id": wid, "trigger": trigger, "conditions": conditions or {}, "actions": redact_secrets(actions)},
                risk_level="medium",
                requested_by="automation_builder",
            )
        return {
            "status": "confirmation_required" if req_apr else "success",
            "requires_confirmation": req_apr,
            "workflow": wf,
            "approval": approval,
        }

    def get_workflow(self, user_id: Any, workflow_id: str) -> Optional[Dict[str, Any]]:
        with self.store.auth._get_connection() as conn:
            r = conn.cursor().execute(
                "SELECT * FROM universal_workflows WHERE id = ? AND user_id = ?",
                (str(workflow_id).strip(), str(user_id)),
            ).fetchone()
        return self._row(r) if r else None

    def _row(self, r) -> Dict[str, Any]:
        return {
            "id": r["id"],
            "name": r["name"],
            "trigger": json.loads(r["trigger_json"] or "{}"),
            "conditions": json.loads(r["conditions_json"] or "{}"),
            "actions": json.loads(r["actions_json"] or "[]"),
            "schedule": json.loads(r["schedule_json"] or "{}"),
            "requires_approval": bool(r["requires_approval"]),
            "approved_by_user": bool(r["approved_by_user"]),
            "enabled": bool(r["enabled"]),
            "last_run_at": r["last_run_at"],
            "last_status": r["last_status"],
            "last_error": r["last_error"],
        }

    def list_workflows(self, user_id: Any) -> List[Dict[str, Any]]:
        with self.store.auth._get_connection() as conn:
            rows = conn.cursor().execute(
                "SELECT * FROM universal_workflows WHERE user_id = ? ORDER BY created_at DESC",
                (str(user_id),),
            ).fetchall()
        return [self._row(r) for r in rows]

    def update_workflow(self, user_id: Any, workflow_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        wf = self.get_workflow(user_id, workflow_id)
        if not wf:
            return {"status": "error", "message": "Workflow not found."}
        if patch.get("enabled") is True and wf["requires_approval"] and not wf["approved_by_user"]:
            return {"status": "error", "code": "APPROVAL_REQUIRED", "message": "Workflow must be approved before enabling."}
        name = str(patch.get("name") or wf["name"]).strip()[:140]
        enabled = bool(patch["enabled"]) if "enabled" in patch else wf["enabled"]
        schedule = patch.get("schedule") if isinstance(patch.get("schedule"), dict) else wf["schedule"]
        conditions = patch.get("conditions") if isinstance(patch.get("conditions"), dict) else wf["conditions"]
        with self.store.auth._get_connection() as conn:
            conn.cursor().execute(
                "UPDATE universal_workflows SET name = ?, enabled = ?, schedule_json = ?, conditions_json = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (name, 1 if enabled else 0, json.dumps(schedule), json.dumps(conditions), workflow_id, str(user_id)),
            )
            conn.commit()
        return {"status": "success", "workflow": self.get_workflow(user_id, workflow_id)}

    def approve_workflow(self, user_id: Any, workflow_id: str, enable: bool = True) -> Dict[str, Any]:
        wf = self.get_workflow(user_id, workflow_id)
        if not wf:
            return {"status": "error", "message": "Workflow not found."}
        with self.store.auth._get_connection() as conn:
            conn.cursor().execute(
                "UPDATE universal_workflows SET approved_by_user = 1, enabled = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (1 if enable else 0, workflow_id, str(user_id)),
            )
            conn.commit()
        return {"status": "success", "workflow": self.get_workflow(user_id, workflow_id)}

    def delete_workflow(self, user_id: Any, workflow_id: str) -> Dict[str, Any]:
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM universal_workflows WHERE id = ? AND user_id = ?", (str(workflow_id).strip(), str(user_id)))
            conn.commit()
            return {"status": "success", "deleted": cur.rowcount > 0}

    def evaluate_conditions(self, conditions: Dict[str, Any], event_payload: Optional[Dict[str, Any]] = None) -> bool:
        if not conditions:
            return True
        ev = event_payload or {}
        if "email_from_contains" in conditions:
            needle = str(conditions["email_from_contains"] or "").lower()
            if needle and needle not in str(ev.get("from") or "").lower():
                return False
        if "subject_contains" in conditions:
            needle = str(conditions["subject_contains"] or "").lower()
            if needle and needle not in str(ev.get("subject") or "").lower():
                return False
        return True

    def execute_workflow(
        self,
        user_id: Any,
        workflow_id: str,
        trigger_source: str = "manual",
        event_payload: Optional[Dict[str, Any]] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        wf = self.get_workflow(user_id, workflow_id)
        if not wf:
            return {"status": "error", "message": "Workflow not found."}
        if not self.evaluate_conditions(wf.get("conditions") or {}, event_payload):
            return {"status": "skipped", "reason": "conditions_not_met", "workflow_id": workflow_id}

        step_results = []
        if not dry_run and self.router is not None:
            for act in wf["actions"]:
                step_results.append(
                    self.router.execute_step(
                        user_id=user_id,
                        app_id=str(act.get("app_id") or ""),
                        action=str(act.get("action") or ""),
                        args=dict(act.get("args") or {}),
                        source=f"workflow_{trigger_source}",
                        confirmed=bool(wf.get("approved_by_user")),
                    )
                )
        elif dry_run:
            step_results = [{"status": "dry_run_ok", "app_id": a.get("app_id"), "action": a.get("action")} for a in wf["actions"]]

        all_ok = all(r.get("status") in ("success", "dry_run_ok", "pending_android_dispatch") for r in step_results)
        status_str = "success" if all_ok else "error"
        err_msg = "" if all_ok else "; ".join(str(r.get("message") or "") for r in step_results if r.get("status") not in ("success", "dry_run_ok"))

        run_id = f"uwr_{secrets.token_hex(6)}"
        now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            INSERT INTO universal_workflow_runs (id, workflow_id, user_id, status, trigger_source, result_json, error_message)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (run_id, workflow_id, str(user_id), status_str, trigger_source, json.dumps(redact_secrets(step_results)), err_msg[:400]))
            if not dry_run:
                cur.execute(
                    "UPDATE universal_workflows SET last_run_at = ?, last_status = ?, last_error = ? WHERE id = ?",
                    (now_iso, status_str, err_msg[:400], workflow_id),
                )
            conn.commit()
        return {"status": status_str, "run_id": run_id, "results": step_results, "error": err_msg}

    def list_runs(self, user_id: Any, limit: int = 30) -> List[Dict[str, Any]]:
        limit = max(1, min(100, int(limit or 30)))
        with self.store.auth._get_connection() as conn:
            rows = conn.cursor().execute(
                "SELECT * FROM universal_workflow_runs WHERE user_id = ? ORDER BY ran_at DESC LIMIT ?",
                (str(user_id), limit),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "workflow_id": r["workflow_id"],
                "status": r["status"],
                "trigger_source": r["trigger_source"],
                "results": json.loads(r["result_json"] or "[]"),
                "error_message": r["error_message"],
                "ran_at": r["ran_at"],
            }
            for r in rows
        ]

    def tick_due_schedules(self, now_hm: Optional[str] = None) -> int:
        hm = now_hm or datetime.datetime.now().strftime("%H:%M")
        today_prefix = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        ran = 0
        with self.store.auth._get_connection() as conn:
            rows = conn.cursor().execute("SELECT * FROM universal_workflows WHERE enabled = 1").fetchall()
        for r in rows:
            wf = self._row(r)
            trig = wf.get("trigger") or {}
            sched = wf.get("schedule") or {}
            if trig.get("type") == "schedule" and sched.get("time") == hm:
                if not str(wf.get("last_run_at") or "").startswith(today_prefix):
                    uid = int(r["user_id"]) if str(r["user_id"]).isdigit() else r["user_id"]
                    self.execute_workflow(uid, wf["id"], trigger_source="scheduler")
                    ran += 1
        return ran

    def start_scheduler(self, poll_seconds: int = 30):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop():
            while not self._stop_event.wait(poll_seconds):
                try:
                    self.tick_due_schedules()
                except Exception:
                    pass

        self._thread = threading.Thread(target=_loop, daemon=True, name="AdeetUniversalScheduler")
        self._thread.start()

    def stop_scheduler(self):
        self._stop_event.set()
