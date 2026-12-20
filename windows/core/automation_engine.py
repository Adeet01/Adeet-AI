"""
Adeet AI — Advanced Automation Center Engine
User-isolated, SQLite-backed Automation Center supporting:
- Scheduled actions, room-based automations (e.g. Night Mode), daily Instagram drafts,
  Reel approval reminders, Home Assistant device unavailability notifications, and failure alerts.
- Enforces approval-by-default for agent-proposed or potentially disruptive automations.
"""

import datetime
import json
import secrets
from typing import Any, Callable, Dict, List, Optional

from core.platform_store import PlatformStore, redact_secrets


def _uid_val(user_id):
    if isinstance(user_id, int) and not isinstance(user_id, bool):
        return user_id
    s = str(user_id or "").strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return s



class AutomationEngine:
    def __init__(self, store: PlatformStore, smart_home=None, instagram=None):
        self.store = store
        self.smart_home = smart_home
        self.instagram = instagram

    def create_rule(
        self,
        user_id: int,
        name: str,
        trigger_type: str = "schedule",
        schedule: Optional[Dict[str, Any]] = None,
        condition: Optional[Dict[str, Any]] = None,
        actions: Optional[List[Dict[str, Any]]] = None,
        category: str = "general",
        description: str = "",
        proposed_by_agent: bool = False,
        requires_approval: Optional[bool] = None,
        enabled: Optional[bool] = None,
    ) -> Dict[str, Any]:
        clean_name = str(name or "").strip()[:160]
        if not clean_name:
            return {"status": "error", "message": "Automation rule name is required."}
        ttype = str(trigger_type or "schedule").strip().lower()
        if ttype not in ("schedule", "interval", "device_unavailable", "manual_scene", "reminder"):
            ttype = "schedule"
        acts = actions if isinstance(actions, list) else []
        disruptive = proposed_by_agent or any(
            str((a or {}).get("tool") or "").startswith(("instagram_publish", "home_control_room"))
            or str((a or {}).get("action") or "") == "turn_off_all"
            for a in acts
        )
        req_apr = bool(disruptive) if requires_approval is None else bool(requires_approval)
        is_enabled = False if (req_apr or proposed_by_agent) else (True if enabled is None else bool(enabled))

        rid = f"aut_{secrets.token_hex(8)}"
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            INSERT INTO automation_rules
            (id, user_id, name, description, category, trigger_type, schedule_json, condition_json,
             actions_json, requires_approval, approved_by_user, enabled, proposed_by_agent)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                rid,
                _uid_val(user_id),
                clean_name,
                str(description or "")[:500],
                str(category or "general")[:40],
                ttype,
                json.dumps(schedule or {"time": "22:00", "frequency": "daily"}),
                json.dumps(condition or {}),
                json.dumps(redact_secrets(acts)),
                1 if req_apr else 0,
                0 if req_apr else 1,
                1 if is_enabled else 0,
                1 if proposed_by_agent else 0,
            ))
            conn.commit()

        rule = self.get_rule(user_id, rid)
        approval = None
        if req_apr:
            approval = self.store.enqueue_approval(
                user_id=user_id,
                action_type="automation_enable",
                target_id=rid,
                title=f"Approve Automation: {clean_name}",
                preview={
                    "rule_id": rid,
                    "trigger_type": ttype,
                    "schedule": schedule or {},
                    "actions": redact_secrets(acts),
                    "proposed_by_agent": proposed_by_agent,
                },
                risk_level="medium" if proposed_by_agent else "low",
                requested_by="agent" if proposed_by_agent else "user",
            )
        return {
            "status": "confirmation_required" if req_apr else "success",
            "requires_confirmation": req_apr,
            "rule": rule,
            "approval": approval,
            "message": (
                f"Automation '{clean_name}' prepared and awaiting approval before activation."
                if req_apr else f"Automation '{clean_name}' created and active."
            ),
        }

    def get_rule(self, user_id: int, rule_id: str) -> Optional[Dict[str, Any]]:
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM automation_rules WHERE id = ? AND user_id = ?", (str(rule_id).strip(), _uid_val(user_id)))
            r = cur.fetchone()
            if not r:
                return None
            return self._row_to_dict(r)

    def _row_to_dict(self, r) -> Dict[str, Any]:
        return {
            "id": r["id"],
            "name": r["name"],
            "description": r["description"],
            "category": r["category"],
            "trigger_type": r["trigger_type"],
            "schedule": json.loads(r["schedule_json"] or "{}"),
            "condition": json.loads(r["condition_json"] or "{}"),
            "actions": json.loads(r["actions_json"] or "[]"),
            "requires_approval": bool(r["requires_approval"]),
            "approved_by_user": bool(r["approved_by_user"]),
            "enabled": bool(r["enabled"]),
            "proposed_by_agent": bool(r["proposed_by_agent"]),
            "last_run_at": r["last_run_at"],
            "last_status": r["last_status"],
            "last_error": r["last_error"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }

    def list_rules(self, user_id: int) -> List[Dict[str, Any]]:
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM automation_rules WHERE user_id = ? ORDER BY created_at DESC", (_uid_val(user_id),))
            return [self._row_to_dict(r) for r in cur.fetchall()]

    def update_rule(self, user_id: int, rule_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        rule = self.get_rule(user_id, rule_id)
        if not rule:
            return {"status": "error", "message": "Automation rule not found for this user."}
        if patch.get("enabled") is True and rule["requires_approval"] and not rule["approved_by_user"]:
            return {
                "status": "error",
                "code": "APPROVAL_REQUIRED",
                "message": "This automation requires explicit approval in the Approval Center before it can be enabled.",
            }
        name = str(patch.get("name") or rule["name"]).strip()[:160]
        desc = str(patch.get("description") if patch.get("description") is not None else rule["description"])[:500]
        sched = patch.get("schedule") if isinstance(patch.get("schedule"), dict) else rule["schedule"]
        acts = patch.get("actions") if isinstance(patch.get("actions"), list) else rule["actions"]
        en = bool(patch["enabled"]) if "enabled" in patch else rule["enabled"]
        with self.store.auth._get_connection() as conn:
            conn.execute("""
            UPDATE automation_rules
            SET name = ?, description = ?, schedule_json = ?, actions_json = ?, enabled = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """, (name, desc, json.dumps(sched), json.dumps(redact_secrets(acts)), 1 if en else 0, rule["id"], _uid_val(user_id)))
            conn.commit()
        return {"status": "success", "rule": self.get_rule(user_id, rule["id"])}

    def approve_rule(self, user_id: int, rule_id: str, enable: bool = True) -> Dict[str, Any]:
        rule = self.get_rule(user_id, rule_id)
        if not rule:
            return {"status": "error", "message": "Automation rule not found."}
        with self.store.auth._get_connection() as conn:
            conn.execute("""
            UPDATE automation_rules
            SET approved_by_user = 1, enabled = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """, (1 if enable else 0, rule["id"], _uid_val(user_id)))
            conn.commit()
        return {"status": "success", "rule": self.get_rule(user_id, rule["id"])}

    def delete_rule(self, user_id: int, rule_id: str) -> bool:
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM automation_rules WHERE id = ? AND user_id = ?", (str(rule_id).strip(), _uid_val(user_id)))
            conn.commit()
            return cur.rowcount > 0

    def execute_rule(
        self,
        user_id: int,
        rule_id: str,
        ai_generator_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        rule = self.get_rule(user_id, rule_id)
        if not rule:
            return {"status": "error", "message": "Automation rule not found."}
        if rule["requires_approval"] and not rule["approved_by_user"]:
            return {"status": "error", "code": "APPROVAL_REQUIRED", "message": "Automation awaits user approval."}

        step_results: List[Dict[str, Any]] = []
        any_failed = False
        first_err = ""

        for act in rule.get("actions") or []:
            tool = str((act or {}).get("tool") or "").strip()
            args = dict((act or {}).get("args") or {})
            res: Dict[str, Any]
            if tool == "home_control_room" and self.smart_home:
                res = self.smart_home.control_room(
                    user_id,
                    room_name=args.get("room_name", "all"),
                    target_type=args.get("target_type", "lights"),
                    action=args.get("action", "turn_off"),
                    params=args.get("params"),
                    source="automation",
                )
            elif tool == "home_control_device" and self.smart_home:
                res = self.smart_home.control_device(
                    user_id,
                    entity_or_name=args.get("entity_id") or args.get("device") or "",
                    action=args.get("action", "toggle"),
                    params=args.get("params"),
                    source="automation",
                )
            elif tool == "instagram_create_daily_draft" and self.instagram:
                gen = self.instagram.generate_studio_content(
                    user_id=user_id,
                    topic=args.get("topic") or "Adeet AI daily engineering & productivity tip",
                    content_kind=args.get("content_kind", "REELS"),
                    account_role=args.get("account_role", "brand"),
                    ai_generator_fn=ai_generator_fn,
                )
                if gen.get("status") == "success":
                    g = gen["generated"]
                    res = self.instagram.save_calendar_item(
                        user_id=user_id,
                        title=g.get("hook") or "Daily Adeet AI Draft",
                        caption=g.get("caption") or "",
                        hashtags=g.get("hashtags") or [],
                        content_kind=args.get("content_kind", "REELS"),
                        account_role=args.get("account_role", "brand"),
                    )
                else:
                    res = gen
            elif tool == "reminder_notify":
                self.store.log_integration_event(
                    user_id, "automation", "reminder_triggered", "info", {"title": rule["name"], "note": args.get("note", "")}
                )
                res = {"status": "success", "message": args.get("note") or f"Reminder: {rule['name']}"}
            elif tool == "device_availability_check" and self.smart_home:
                disc = self.smart_home.discover_devices(user_id)
                res = disc
            else:
                res = {"status": "error", "message": f"Unsupported or unavailable automation tool: {tool}"}

            if res.get("status") not in ("success",):
                any_failed = True
                if not first_err:
                    first_err = str(res.get("message") or "Step failed")
            step_results.append({"tool": tool, "result": res})

        run_status = "failed" if any_failed else "success"
        with self.store.auth._get_connection() as conn:
            conn.execute("""
            UPDATE automation_rules
            SET last_run_at = CURRENT_TIMESTAMP, last_status = ?, last_error = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """, (run_status, first_err[:350], rule["id"], _uid_val(user_id)))
            conn.commit()
        if any_failed:
            self.store.log_integration_event(
                user_id, "automation", "automation_failed", "warning", {"rule_id": rule["id"], "name": rule["name"], "error": first_err}
            )
        self.store.log_action(
            user_id, "automation", f"automation:{rule['name']}", "automation_rule", rule["id"],
            {"rule_id": rule["id"]}, {"steps": step_results}, run_status, verified=(not any_failed), error_message=first_err,
        )
        return {"status": run_status, "rule_id": rule["id"], "steps": step_results, "error": first_err}

    def check_due_rules(self, user_id: int, now_dt: Optional[datetime.datetime] = None) -> List[Dict[str, Any]]:
        now = now_dt or datetime.datetime.now()
        hhmm = now.strftime("%H:%M")
        executed: List[Dict[str, Any]] = []
        for rule in self.list_rules(user_id):
            if not rule["enabled"] or (rule["requires_approval"] and not rule["approved_by_user"]):
                continue
            sched = rule.get("schedule") or {}
            if rule["trigger_type"] == "schedule" and str(sched.get("time") or "")[:5] == hhmm:
                last_r = str(rule.get("last_run_at") or "")
                today_s = now.strftime("%Y-%m-%d")
                if not last_r.startswith(today_s):
                    executed.append(self.execute_rule(user_id, rule["id"]))
        return executed
