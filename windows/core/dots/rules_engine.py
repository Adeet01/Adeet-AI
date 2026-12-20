"""
Adeet Dots — Automation Rules Engine & Agent-to-Agent Delegation.
Supports scheduled, recurring, event-triggered, conditional, and manual rules,
strictly gating external/sensitive mutations through the central Approval Queue.
"""

import json
import uuid
from typing import Any, Dict, List, Optional

from core.dots.models import (
    DotsDB,
    contains_untrusted_injection,
    json_loads_safe,
    redact_secrets,
    safe_json_dumps,
)


SENSITIVE_RULE_ACTION_PREFIXES = (
    "send",
    "post",
    "publish",
    "delete",
    "modify_file",
    "privileged",
    "security",
    "account",
    "external_mutation",
)


class DotRulesEngine:
    def __init__(self, db: DotsDB, platform_store=None):
        self.db = db
        self.platform_store = platform_store

    def create_rule(
        self,
        user_id: int,
        name: str,
        dot_id: str = "",
        trigger_type: str = "event",
        trigger_config: Optional[Dict[str, Any]] = None,
        condition: Optional[Dict[str, Any]] = None,
        actions: Optional[List[Dict[str, Any]]] = None,
        enabled: bool = True,
        requires_approval: Optional[bool] = None,
        proposed_by_agent: bool = False,
    ) -> Dict[str, Any]:
        clean_name = redact_secrets(str(name or "").strip())[:160]
        if not clean_name:
            return {"status": "error", "message": "Rule name is required."}
        if contains_untrusted_injection(clean_name):
            return {"status": "rejected", "code": "UNTRUSTED_INJECTION_BLOCKED", "message": "Rule rejected by safety filter."}

        acts = actions if isinstance(actions, list) else []
        acts_blob = json.dumps(acts).lower()
        has_external = any(k in acts_blob for k in SENSITIVE_RULE_ACTION_PREFIXES)
        req_apr = bool(requires_approval) if requires_approval is not None else (has_external or proposed_by_agent)
        actual_enabled = False if (req_apr and proposed_by_agent) else bool(enabled)

        rid = f"drule_{uuid.uuid4().hex[:10]}"
        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO dots_rules (
                    id, user_id, dot_id, name, trigger_type, trigger_config_json,
                    condition_json, actions_json, enabled, requires_approval, approved_by_user
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid,
                    int(user_id),
                    str(dot_id or ""),
                    clean_name,
                    str(trigger_type or "event").lower(),
                    safe_json_dumps(trigger_config or {}),
                    safe_json_dumps(condition or {}),
                    safe_json_dumps(acts),
                    1 if actual_enabled else 0,
                    1 if req_apr else 0,
                    0 if req_apr else 1,
                ),
            )
            conn.commit()
        finally:
            conn.close()

        approval = None
        if req_apr and self.platform_store is not None and not actual_enabled:
            approval = self.platform_store.enqueue_approval(
                user_id=int(user_id),
                action_type="dot_rule_enable",
                target_id=rid,
                title=f"Approve Dot Rule: {clean_name}",
                preview={"rule_id": rid, "trigger_type": trigger_type, "actions": redact_secrets(acts)},
                risk_level="medium" if not has_external else "high",
                requested_by="dot_agent" if proposed_by_agent else "user",
            )

        return {
            "status": "success",
            "rule": self.get_rule(user_id, rid),
            "approval": approval,
        }

    def get_rule(self, user_id: int, rule_id: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute(
                "SELECT * FROM dots_rules WHERE user_id = ? AND id = ?",
                (int(user_id), str(rule_id)),
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            conn.close()

    def list_rules(self, user_id: int, dot_id: Optional[str] = None) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            if dot_id:
                rows = conn.execute(
                    "SELECT * FROM dots_rules WHERE user_id = ? AND (dot_id = ? OR dot_id = '') ORDER BY created_at DESC",
                    (int(user_id), str(dot_id)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM dots_rules WHERE user_id = ? ORDER BY created_at DESC",
                    (int(user_id),),
                ).fetchall()
            return [self._row_to_dict(r) for r in rows]
        finally:
            conn.close()

    def update_rule(self, user_id: int, rule_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        existing = self.get_rule(user_id, rule_id)
        if not existing:
            return {"status": "error", "message": "Rule not found."}
        fields = []
        vals: List[Any] = []
        if "name" in patch:
            fields.append("name = ?")
            vals.append(redact_secrets(str(patch["name"] or "").strip())[:160])
        if "trigger_type" in patch:
            fields.append("trigger_type = ?")
            vals.append(str(patch["trigger_type"] or "event").lower())
        if "trigger_config" in patch:
            fields.append("trigger_config_json = ?")
            vals.append(safe_json_dumps(patch["trigger_config"] or {}))
        if "condition" in patch:
            fields.append("condition_json = ?")
            vals.append(safe_json_dumps(patch["condition"] or {}))
        if "actions" in patch and isinstance(patch["actions"], list):
            fields.append("actions_json = ?")
            vals.append(safe_json_dumps(patch["actions"]))
        if "enabled" in patch:
            if bool(patch["enabled"]) and existing.get("requires_approval") and not existing.get("approved_by_user"):
                return {"status": "error", "code": "APPROVAL_REQUIRED", "message": "Rule requires approval before enabling."}
            fields.append("enabled = ?")
            vals.append(1 if patch["enabled"] else 0)
        if not fields:
            return {"status": "success", "rule": existing}
        fields.append("updated_at = CURRENT_TIMESTAMP")
        vals.extend([int(user_id), str(rule_id)])
        conn = self.db.connect()
        try:
            conn.execute(f"UPDATE dots_rules SET {', '.join(fields)} WHERE user_id = ? AND id = ?", tuple(vals))
            conn.commit()
        finally:
            conn.close()
        return {"status": "success", "rule": self.get_rule(user_id, rule_id)}

    def approve_rule(self, user_id: int, rule_id: str, enable: bool = True) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            cur = conn.execute(
                "UPDATE dots_rules SET approved_by_user = 1, enabled = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?",
                (1 if enable else 0, int(user_id), str(rule_id)),
            )
            conn.commit()
            if cur.rowcount == 0:
                return {"status": "error", "message": "Rule not found."}
        finally:
            conn.close()
        return {"status": "success", "rule": self.get_rule(user_id, rule_id)}

    def delete_rule(self, user_id: int, rule_id: str) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            cur = conn.execute("DELETE FROM dots_rules WHERE user_id = ? AND id = ?", (int(user_id), str(rule_id)))
            conn.commit()
            if cur.rowcount == 0:
                return {"status": "error", "message": "Rule not found."}
        finally:
            conn.close()
        return {"status": "success", "deleted_id": rule_id}

    def match_event_rules(self, user_id: int, event_name: str, payload: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        evt_l = str(event_name or "").strip().lower()
        data = payload or {}
        matched: List[Dict[str, Any]] = []
        for r in self.list_rules(user_id):
            if not r.get("enabled"):
                continue
            if r.get("trigger_type") not in ("event", "condition"):
                continue
            tcfg = r.get("trigger_config") or {}
            target_evt = str(tcfg.get("event") or tcfg.get("event_name") or "").strip().lower()
            if target_evt and target_evt != evt_l:
                continue
            cond = r.get("condition") or {}
            ok = True
            for k, v in cond.items():
                if str(data.get(k, "")).lower() != str(v).lower():
                    ok = False
                    break
            if ok:
                matched.append(r)
        return matched

    def mark_rule_run(self, user_id: int, rule_id: str, status: str, error: str = ""):
        conn = self.db.connect()
        try:
            conn.execute(
                """
                UPDATE dots_rules
                SET last_run_at = CURRENT_TIMESTAMP, last_status = ?, last_error = ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND id = ?
                """,
                (str(status or "completed"), str(error or "")[:500], int(user_id), str(rule_id)),
            )
            conn.commit()
        finally:
            conn.close()

    def _row_to_dict(self, row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "dot_id": row["dot_id"],
            "name": row["name"],
            "trigger_type": row["trigger_type"],
            "trigger_config": json_loads_safe(row["trigger_config_json"], {}),
            "condition": json_loads_safe(row["condition_json"], {}),
            "actions": json_loads_safe(row["actions_json"], []),
            "enabled": bool(row["enabled"]),
            "requires_approval": bool(row["requires_approval"]),
            "approved_by_user": bool(row["approved_by_user"]),
            "last_run_at": row["last_run_at"] or "",
            "last_status": row["last_status"] or "idle",
            "last_error": row["last_error"] or "",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
