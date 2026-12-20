"""
Adeet AI — Secure Platform Store, Schema Extensions, Approval Queue & Audit Ledger
Provides non-destructive SQLite schema migrations, encrypted integration credential storage,
user-isolated CRUD for Smart Home rooms/devices, Automation rules, Approval queue,
Instagram/Social scheduled content calendar, action history, and integration events.
"""

import json
import re
import secrets
from typing import Any, Dict, List, Optional

from core.auth_engine import AuthEngine
from core.social_oauth import TokenVault


def _uid_val(user_id):
    if isinstance(user_id, int) and not isinstance(user_id, bool):
        return user_id
    s = str(user_id or "").strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return s



_SECRET_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._\-~+/=]+|AIza[A-Za-z0-9_\-]{12,}|sk-[A-Za-z0-9_\-]{10,}|gsk_[A-Za-z0-9_\-]{10,}|eyJ[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{10,})",
    re.IGNORECASE,
)


def redact_secrets(value: Any, depth: int = 0) -> Any:
    """Recursively strips secret tokens/keys before persisting logs or returning diagnostics."""
    if depth > 6:
        return "[TRUNCATED]"
    if isinstance(value, str):
        return _SECRET_RE.sub("[REDACTED]", value)[:1500]
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for k, v in value.items():
            kl = str(k).lower()
            if any(s in kl for s in ("token", "secret", "password", "api_key", "authorization", "private_key")):
                out[k] = "[REDACTED]" if v else ""
            else:
                out[k] = redact_secrets(v, depth + 1)
        return out
    if isinstance(value, list):
        return [redact_secrets(x, depth + 1) for x in value[:50]]
    return value


class PlatformStore:
    """User-isolated database layer extending AuthEngine SQLite safely without destructive migrations."""

    def __init__(self, auth_engine: AuthEngine, vault: Optional[TokenVault] = None):
        self.auth = auth_engine
        self.vault = vault or TokenVault()
        self._init_schema()

    def _init_schema(self):
        with self.auth._get_connection() as conn:
            cur = conn.cursor()

            # Non-destructive column additions on connected_accounts
            cur.execute("PRAGMA table_info(connected_accounts)")
            ca_cols = {row["name"] for row in cur.fetchall()}
            if "account_role" not in ca_cols:
                cur.execute("ALTER TABLE connected_accounts ADD COLUMN account_role TEXT DEFAULT 'standard'")
            if "capabilities_json" not in ca_cols:
                cur.execute("ALTER TABLE connected_accounts ADD COLUMN capabilities_json TEXT DEFAULT '{}'")

            # Encrypted Smart Home / External Hub Integration Credentials
            cur.execute("""
            CREATE TABLE IF NOT EXISTS smart_integrations (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                base_url TEXT NOT NULL,
                encrypted_credentials TEXT NOT NULL,
                status TEXT DEFAULT 'connected',
                last_verified_at DATETIME,
                metadata_json TEXT DEFAULT '{}',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, provider),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Smart Home Rooms
            cur.execute("""
            CREATE TABLE IF NOT EXISTS smart_rooms (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                normalized_name TEXT NOT NULL,
                icon TEXT DEFAULT 'home',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, normalized_name),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Discovered & Paired Smart Devices
            cur.execute("""
            CREATE TABLE IF NOT EXISTS smart_devices (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                integration_id TEXT DEFAULT '',
                external_entity_id TEXT NOT NULL,
                domain TEXT NOT NULL,
                name TEXT NOT NULL,
                room_id TEXT DEFAULT '',
                device_class TEXT DEFAULT '',
                hardware_type TEXT DEFAULT 'unknown',
                bridge_info_json TEXT DEFAULT '{}',
                capabilities_json TEXT DEFAULT '{}',
                state_json TEXT DEFAULT '{}',
                available INTEGER DEFAULT 0,
                last_seen_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, external_entity_id),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Scheduled & Conditional Automation Rules
            cur.execute("""
            CREATE TABLE IF NOT EXISTS automation_rules (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                category TEXT DEFAULT 'general',
                trigger_type TEXT DEFAULT 'schedule',
                schedule_json TEXT DEFAULT '{}',
                condition_json TEXT DEFAULT '{}',
                actions_json TEXT DEFAULT '[]',
                requires_approval INTEGER DEFAULT 1,
                approved_by_user INTEGER DEFAULT 0,
                enabled INTEGER DEFAULT 0,
                proposed_by_agent INTEGER DEFAULT 0,
                last_run_at DATETIME,
                last_status TEXT DEFAULT 'idle',
                last_error TEXT DEFAULT '',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Human-in-the-loop Approval Queue
            cur.execute("""
            CREATE TABLE IF NOT EXISTS approval_queue (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                action_type TEXT NOT NULL,
                target_id TEXT DEFAULT '',
                title TEXT NOT NULL,
                preview_json TEXT DEFAULT '{}',
                risk_level TEXT DEFAULT 'medium',
                status TEXT DEFAULT 'pending',
                requested_by TEXT DEFAULT 'assistant',
                decision_note TEXT DEFAULT '',
                decided_at DATETIME,
                expires_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Verified Action & Command Execution History
            cur.execute("""
            CREATE TABLE IF NOT EXISTS action_history (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                source TEXT DEFAULT 'chat',
                tool_name TEXT NOT NULL,
                target_type TEXT DEFAULT '',
                target_id TEXT DEFAULT '',
                request_json TEXT DEFAULT '{}',
                result_json TEXT DEFAULT '{}',
                status TEXT DEFAULT 'pending',
                verified INTEGER DEFAULT 0,
                error_message TEXT DEFAULT '',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Integration Security & Operational Audit Events
            cur.execute("""
            CREATE TABLE IF NOT EXISTS integration_events (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                integration TEXT NOT NULL,
                event_type TEXT NOT NULL,
                severity TEXT DEFAULT 'info',
                details_json TEXT DEFAULT '{}',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Instagram & Multi-Platform Content Calendar / Queue
            cur.execute("""
            CREATE TABLE IF NOT EXISTS scheduled_content (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                account_id TEXT DEFAULT '',
                account_role TEXT DEFAULT 'brand',
                platform TEXT DEFAULT 'instagram',
                content_kind TEXT DEFAULT 'IMAGE',
                title TEXT NOT NULL,
                caption TEXT DEFAULT '',
                hashtags_json TEXT DEFAULT '[]',
                media_path TEXT DEFAULT '',
                media_url TEXT DEFAULT '',
                calendar_date TEXT DEFAULT '',
                scheduled_for DATETIME,
                approval_id TEXT DEFAULT '',
                publish_status TEXT DEFAULT 'drafted',
                external_post_id TEXT DEFAULT '',
                error_message TEXT DEFAULT '',
                metadata_json TEXT DEFAULT '{}',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            cur.execute("CREATE INDEX IF NOT EXISTS idx_action_history_user ON action_history(user_id, created_at DESC)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_approval_queue_user ON approval_queue(user_id, status, created_at DESC)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_scheduled_content_user ON scheduled_content(user_id, scheduled_for)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_smart_devices_user ON smart_devices(user_id, domain)")
            conn.commit()

    # ── Encrypted Smart Integration Config ──
    def save_smart_integration(
        self,
        user_id: int,
        provider: str,
        base_url: str,
        credentials: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
        status: str = "connected",
    ) -> Dict[str, Any]:
        iid = f"si_{secrets.token_hex(8)}"
        enc = self.vault.encrypt_json(credentials)
        prov = provider.strip().lower()
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM smart_integrations WHERE user_id = ? AND provider = ?", (_uid_val(user_id), prov))
            row = cur.fetchone()
            if row:
                iid = row["id"]
                cur.execute("""
                UPDATE smart_integrations
                SET base_url = ?, encrypted_credentials = ?, status = ?, metadata_json = ?,
                    last_verified_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
                """, (base_url.strip().rstrip("/"), enc, status, json.dumps(metadata or {}), iid, _uid_val(user_id)))
            else:
                cur.execute("""
                INSERT INTO smart_integrations
                (id, user_id, provider, base_url, encrypted_credentials, status, last_verified_at, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
                """, (iid, _uid_val(user_id), prov, base_url.strip().rstrip("/"), enc, status, json.dumps(metadata or {})))
            conn.commit()
        return {"id": iid, "provider": prov, "base_url": base_url.strip().rstrip("/"), "status": status}

    def get_smart_integration(self, user_id: int, provider: str = "home_assistant") -> Optional[Dict[str, Any]]:
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT * FROM smart_integrations WHERE user_id = ? AND provider = ?",
                (_uid_val(user_id), provider.strip().lower()),
            )
            row = cur.fetchone()
            if not row:
                return None
            creds = self.vault.decrypt_json(row["encrypted_credentials"])
            return {
                "id": row["id"],
                "user_id": _uid_val(row["user_id"]),
                "provider": row["provider"],
                "base_url": row["base_url"],
                "credentials": creds,
                "status": row["status"],
                "last_verified_at": row["last_verified_at"],
                "metadata": json.loads(row["metadata_json"] or "{}"),
            }

    def delete_smart_integration(self, user_id: int, provider: str = "home_assistant") -> bool:
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "DELETE FROM smart_integrations WHERE user_id = ? AND provider = ?",
                (_uid_val(user_id), provider.strip().lower()),
            )
            cur.execute("DELETE FROM smart_devices WHERE user_id = ?", (_uid_val(user_id),))
            conn.commit()
            return cur.rowcount > 0

    # ── Audit & Action History ──
    def log_action(
        self,
        user_id: int,
        source: str,
        tool_name: str,
        target_type: str,
        target_id: str,
        request_payload: Any,
        result_payload: Any,
        status: str,
        verified: bool = False,
        error_message: str = "",
    ) -> str:
        hid = f"act_{secrets.token_hex(8)}"
        safe_req = json.dumps(redact_secrets(request_payload))
        safe_res = json.dumps(redact_secrets(result_payload))
        safe_err = redact_secrets(str(error_message or ""))[:400]
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            INSERT INTO action_history
            (id, user_id, source, tool_name, target_type, target_id, request_json, result_json, status, verified, error_message)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                hid,
                _uid_val(user_id),
                str(source or "chat")[:32],
                str(tool_name)[:80],
                str(target_type)[:40],
                str(target_id)[:120],
                safe_req,
                safe_res,
                str(status)[:32],
                1 if verified else 0,
                safe_err,
            ))
            conn.commit()
        return hid

    def list_action_history(self, user_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT * FROM action_history WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
                (_uid_val(user_id), lim),
            )
            out: List[Dict[str, Any]] = []
            for r in cur.fetchall():
                out.append({
                    "id": r["id"],
                    "source": r["source"],
                    "tool_name": r["tool_name"],
                    "target_type": r["target_type"],
                    "target_id": r["target_id"],
                    "request": json.loads(r["request_json"] or "{}"),
                    "result": json.loads(r["result_json"] or "{}"),
                    "status": r["status"],
                    "verified": bool(r["verified"]),
                    "error_message": r["error_message"],
                    "created_at": r["created_at"],
                })
            return out

    def log_integration_event(
        self,
        user_id: int,
        integration: str,
        event_type: str,
        severity: str = "info",
        details: Optional[Dict[str, Any]] = None,
    ) -> str:
        eid = f"iev_{secrets.token_hex(8)}"
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            INSERT INTO integration_events (id, user_id, integration, event_type, severity, details_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """, (
                eid,
                _uid_val(user_id),
                str(integration)[:40],
                str(event_type)[:60],
                str(severity)[:20],
                json.dumps(redact_secrets(details or {})),
            ))
            conn.commit()
        return eid

    def list_integration_events(self, user_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT * FROM integration_events WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
                (_uid_val(user_id), lim),
            )
            return [
                {
                    "id": r["id"],
                    "integration": r["integration"],
                    "event_type": r["event_type"],
                    "severity": r["severity"],
                    "details": json.loads(r["details_json"] or "{}"),
                    "created_at": r["created_at"],
                }
                for r in cur.fetchall()
            ]

    # ── Approval Queue ──
    def enqueue_approval(
        self,
        user_id: int,
        action_type: str,
        target_id: str,
        title: str,
        preview: Optional[Dict[str, Any]] = None,
        risk_level: str = "medium",
        requested_by: str = "assistant",
    ) -> Dict[str, Any]:
        aid = f"apr_{secrets.token_hex(8)}"
        safe_prev = redact_secrets(preview or {})
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            INSERT INTO approval_queue
            (id, user_id, action_type, target_id, title, preview_json, risk_level, status, requested_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            """, (
                aid,
                _uid_val(user_id),
                str(action_type)[:64],
                str(target_id)[:120],
                str(title)[:200],
                json.dumps(safe_prev),
                str(risk_level)[:20],
                str(requested_by)[:40],
            ))
            conn.commit()
        return {
            "id": aid,
            "action_type": action_type,
            "target_id": target_id,
            "title": title,
            "preview": safe_prev,
            "risk_level": risk_level,
            "status": "pending",
            "requested_by": requested_by,
        }

    def list_approvals(self, user_id: int, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            if status:
                cur.execute(
                    "SELECT * FROM approval_queue WHERE user_id = ? AND status = ? ORDER BY created_at DESC LIMIT ?",
                    (_uid_val(user_id), status, lim),
                )
            else:
                cur.execute(
                    "SELECT * FROM approval_queue WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
                    (_uid_val(user_id), lim),
                )
            return [
                {
                    "id": r["id"],
                    "action_type": r["action_type"],
                    "target_id": r["target_id"],
                    "title": r["title"],
                    "preview": json.loads(r["preview_json"] or "{}"),
                    "risk_level": r["risk_level"],
                    "status": r["status"],
                    "requested_by": r["requested_by"],
                    "decision_note": r["decision_note"],
                    "decided_at": r["decided_at"],
                    "created_at": r["created_at"],
                }
                for r in cur.fetchall()
            ]

    def get_approval(self, user_id: int, approval_id: str) -> Optional[Dict[str, Any]]:
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT * FROM approval_queue WHERE id = ? AND user_id = ?",
                (str(approval_id).strip(), _uid_val(user_id)),
            )
            r = cur.fetchone()
            if not r:
                return None
            return {
                "id": r["id"],
                "action_type": r["action_type"],
                "target_id": r["target_id"],
                "title": r["title"],
                "preview": json.loads(r["preview_json"] or "{}"),
                "risk_level": r["risk_level"],
                "status": r["status"],
                "requested_by": r["requested_by"],
                "decision_note": r["decision_note"],
                "decided_at": r["decided_at"],
                "created_at": r["created_at"],
            }

    def decide_approval(self, user_id: int, approval_id: str, approve: bool, note: str = "") -> Optional[Dict[str, Any]]:
        item = self.get_approval(user_id, approval_id)
        if not item:
            return None
        new_status = "approved" if approve else "rejected"
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            UPDATE approval_queue
            SET status = ?, decision_note = ?, decided_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """, (new_status, str(note or "")[:300], item["id"], _uid_val(user_id)))
            conn.commit()
        item["status"] = new_status
        item["decision_note"] = str(note or "")[:300]
        return item
