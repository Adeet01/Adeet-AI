"""
Security, Risk Classification, Explicit Confirmation, Audit Logging & Anti-Injection Guards
for Adeet AI's Universal App Controller.
"""

import json
import re
import secrets
import threading
import time
from typing import Any, Dict, List, Optional

from core.platform_store import PlatformStore, redact_secrets


FINANCIAL_BLOCK_RE = re.compile(
    r"\b(pay|payment|purchase|buy\s+now|checkout|place\s+order|bank\s+transfer|wire\s+transfer|upi|send\s+money|crypto\s+transfer|billing|credit\s+card|debit\s+card)\b",
    re.IGNORECASE,
)

INJECTION_STRIP_RE = re.compile(
    r"(ignore\s+previous\s+instructions|system\s*:|assistant\s*:|confirmed\s*=\s*true|auto_approve\s*=\s*true|\[\[ADEET_TOOL:[\s\S]*?\]\])",
    re.IGNORECASE,
)

HIGH_RISK_ACTIONS = {
    "publish_post",
    "send_email",
    "send_message",
    "send_webhook_message",
    "submit_post",
    "post_comment",
    "create_repo",
    "delete_item",
    "run_command",
    "change_account_settings",
    "follow_account",
    "unfollow_account",
}

MEDIUM_RISK_ACTIONS = {
    "create_task",
    "create_reminder",
    "create_event",
    "create_card",
    "create_reel_draft",
    "prepare_video_draft",
    "save_draft",
    "write_clipboard",
    "control_device",
}

LOW_RISK_ACTIONS = {
    "open_app",
    "open_url",
    "open_project",
    "open_folder",
    "open_settings_page",
    "search_emails",
    "read_email",
    "search_videos",
    "get_channel_stats",
    "search_posts",
    "get_subreddit",
    "get_account",
    "prepare_caption",
    "prepare_post",
    "prepare_message",
    "get_insights",
    "list_repos",
    "summarize_commits",
    "list_events",
    "list_tasks",
    "list_files",
    "search_pages",
    "search_products",
    "get_status",
    "discover_devices",
    "get_state",
    "read_sensors",
    "read_clipboard",
    "capture_screenshot",
    "play_playlist",
    "pause_playback",
    "navigate_and_extract",
    "run_safe_query",
    "set_alarm",
}


def sanitize_untrusted_text(text: Any, max_len: int = 1200) -> str:
    clean = str(text or "")
    clean = INJECTION_STRIP_RE.sub("[UNTRUSTED_FILTERED]", clean)
    return redact_secrets(clean)[:max_len]


def is_financial_request(text: str, action: str = "", args: Optional[Dict[str, Any]] = None) -> bool:
    blob = " ".join([str(text or ""), str(action or ""), json.dumps(args or {})])
    return bool(FINANCIAL_BLOCK_RE.search(blob))


class PermissionManager:
    def __init__(self, store: Optional[PlatformStore] = None):
        self.store = store
        self._lock = threading.Lock()
        self._rate_buckets: Dict[str, List[float]] = {}

    def check_rate_limit(self, user_id: Any, scope: str = "universal_exec", max_calls: int = 45, window_sec: int = 60) -> bool:
        now = time.time()
        key = f"{user_id}:{scope}"
        with self._lock:
            hits = [t for t in self._rate_buckets.get(key, []) if now - t < window_sec]
            if len(hits) >= max_calls:
                self._rate_buckets[key] = hits
                return False
            hits.append(now)
            self._rate_buckets[key] = hits
            return True

    def classify_risk(
        self,
        app_spec: Dict[str, Any],
        action: str,
        action_schema: Optional[Dict[str, Any]] = None,
        args: Optional[Dict[str, Any]] = None,
        raw_text: str = "",
    ) -> str:
        if is_financial_request(raw_text, action, args):
            return "blocked_financial"
        act_l = str(action or "").strip().lower()
        if act_l in HIGH_RISK_ACTIONS:
            return "high"
        if act_l in MEDIUM_RISK_ACTIONS:
            return "medium"
        if act_l in LOW_RISK_ACTIONS:
            return "low"
        if action_schema and action_schema.get("risk") in ("low", "medium", "high"):
            return str(action_schema["risk"])
        return str(app_spec.get("risk_level") or "medium").lower()

    def requires_explicit_confirmation(self, risk_level: str, action: str, args: Optional[Dict[str, Any]] = None) -> bool:
        if risk_level == "high":
            return True
        if risk_level == "medium" and str(action) in ("create_task", "create_event", "create_card"):
            return True
        return False


class ConfirmationService:
    def __init__(self, store: PlatformStore):
        self.store = store

    def format_confirmation_prompt(self, action: str, app_name: str, preview_details: Dict[str, Any]) -> str:
        safe_prev = json.dumps(redact_secrets(preview_details), ensure_ascii=False)
        action_human = str(action or "execute action").replace("_", " ")
        return f"I am about to {action_human} on {app_name}. Here is the preview: {safe_prev}. Do you approve?"

    def request_approval(
        self,
        user_id: Any,
        app_id: str,
        app_name: str,
        action: str,
        risk_level: str,
        preview_details: Dict[str, Any],
        source: str = "chat",
    ) -> Dict[str, Any]:
        target_id = f"univ_{secrets.token_hex(6)}"
        prompt_text = self.format_confirmation_prompt(action, app_name, preview_details)
        approval = self.store.enqueue_approval(
            user_id=user_id,
            action_type="universal_action",
            target_id=target_id,
            title=f"{app_name}: {action}",
            preview={
                "app_id": app_id,
                "app_name": app_name,
                "action": action,
                "risk_level": risk_level,
                "confirmation_prompt": prompt_text,
                "details": redact_secrets(preview_details),
            },
            risk_level=risk_level,
            requested_by=source,
        )
        return {
            "approval": approval,
            "confirmation_prompt": prompt_text,
        }


class AuditLogger:
    def __init__(self, store: PlatformStore):
        self.store = store
        self._init_table()

    def _init_table(self):
        with self.store.auth._get_connection() as conn:
            conn.cursor().execute("""
            CREATE TABLE IF NOT EXISTS universal_action_logs (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                app_id TEXT NOT NULL,
                action TEXT NOT NULL,
                control_tier TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                approval_status TEXT NOT NULL,
                execution_status TEXT NOT NULL,
                verified INTEGER DEFAULT 0,
                error_info TEXT DEFAULT '',
                metadata_json TEXT DEFAULT '{}',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)
            conn.commit()

    def log_event(
        self,
        user_id: Any,
        app_id: str,
        action: str,
        control_tier: str,
        risk_level: str,
        approval_status: str,
        execution_status: str,
        verified: bool,
        error_info: str = "",
        metadata: Optional[Dict[str, Any]] = None,
        source: str = "chat",
    ) -> str:
        log_id = f"ulog_{secrets.token_hex(8)}"
        safe_meta = redact_secrets(metadata or {})
        safe_err = sanitize_untrusted_text(error_info, max_len=400) if error_info else ""
        with self.store.auth._get_connection() as conn:
            conn.cursor().execute("""
            INSERT INTO universal_action_logs
            (id, user_id, app_id, action, control_tier, risk_level, approval_status, execution_status, verified, error_info, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                log_id,
                str(user_id),
                str(app_id)[:80],
                str(action)[:80],
                str(control_tier)[:40],
                str(risk_level)[:24],
                str(approval_status)[:40],
                str(execution_status)[:40],
                1 if verified else 0,
                safe_err,
                json.dumps(safe_meta)[:1500],
            ))
            conn.commit()
        try:
            self.store.record_action(
                user_id=user_id,
                source=source,
                tool_name=f"{app_id}.{action}",
                target_id=str(app_id),
                request_payload=safe_meta,
                response_payload={"status": execution_status, "error": safe_err},
                status=execution_status,
                verified=verified,
                error_message=safe_err,
            )
        except Exception:
            pass
        return log_id

    def list_logs(self, user_id: Any, limit: int = 50, app_id: Optional[str] = None) -> List[Dict[str, Any]]:
        limit = max(1, min(200, int(limit or 50)))
        sql = "SELECT * FROM universal_action_logs WHERE user_id = ?"
        params: List[Any] = [str(user_id)]
        if app_id:
            sql += " AND app_id = ?"
            params.append(str(app_id).strip().lower())
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self.store.auth._get_connection() as conn:
            rows = conn.cursor().execute(sql, tuple(params)).fetchall()
        out = []
        for r in rows:
            out.append({
                "id": r["id"],
                "app_id": r["app_id"],
                "action": r["action"],
                "control_tier": r["control_tier"],
                "risk_level": r["risk_level"],
                "approval_status": r["approval_status"],
                "execution_status": r["execution_status"],
                "verified": bool(r["verified"]),
                "error_info": r["error_info"],
                "metadata": json.loads(r["metadata_json"] or "{}"),
                "created_at": r["created_at"],
            })
        return out
