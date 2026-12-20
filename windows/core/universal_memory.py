"""
Adeet AI — Universal Multi-Layer Memory & Continuous Learning Engine

Provider-independent, mode-independent, strictly multi-user isolated memory system:
- Layers: Working, Episodic, Semantic, Project, Procedural
- Hybrid Retrieval: SQLite FTS5 + trigram/token cosine similarity + recency + confidence + contradiction resolution
- Security: AES-256-GCM encryption bound to user_id via AAD, secret/PII scrubbing, strict WHERE user_id = ? scoping
- Privacy Controls: per-user learning pause/resume, explicit consent for historical indexing, conversation & project exclusions
- Hardware Tuned: bounded SQLite WAL queries + background indexing + LRU cache for RTX 3050 4GB / Ryzen 7 / 16GB RAM
"""

import base64
import datetime
import hashlib
import json
import math
import os
import queue
import re
import sqlite3
import threading
import time
import uuid
from collections import Counter, OrderedDict
from typing import Any, Dict, List, Optional, Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.paths import get_db_path, get_memory_path, get_user_data_dir

MEMORY_LAYERS = ("working", "episodic", "semantic", "project", "procedural")
FEEDBACK_RATINGS = (
    "helpful",
    "not_helpful",
    "incorrect",
    "too_short",
    "too_long",
    "wrong_coding_approach",
    "wrong_tone",
    "missing_information",
)

STOP_WORDS = {
    "what", "when", "where", "which", "that", "this", "with", "from", "have",
    "about", "please", "could", "would", "should", "there", "their", "they",
    "your", "you", "for", "and", "the", "are", "was", "were", "can", "will",
    "just", "into", "more", "some", "make", "tell", "give", "how", "why",
    "adeet", "kaise", "kya", "hai", "hain", "bhai", "karo", "kar", "mein",
}


def _utc_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_text(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9\u0900-\u097F]+", "", str(text or "").lower())


def _tokenize(text: str) -> List[str]:
    toks = re.findall(r"[a-zA-Z0-9_\u0900-\u097F]{2,}", str(text or "").lower())
    return [t for t in toks if t not in STOP_WORDS]


def _char_trigrams(text: str) -> Counter:
    clean = re.sub(r"\s+", " ", str(text or "").lower()).strip()
    if len(clean) < 3:
        return Counter([clean]) if clean else Counter()
    return Counter(clean[i : i + 3] for i in range(len(clean) - 2))


def _cosine_similarity(c1: Counter, c2: Counter) -> float:
    if not c1 or not c2:
        return 0.0
    common = set(c1.keys()) & set(c2.keys())
    if not common:
        return 0.0
    dot = sum(c1[k] * c2[k] for k in common)
    n1 = math.sqrt(sum(v * v for v in c1.values()))
    n2 = math.sqrt(sum(v * v for v in c2.values()))
    if n1 <= 0 or n2 <= 0:
        return 0.0
    return dot / (n1 * n2)


def contains_sensitive_secret(text: str) -> Tuple[bool, str]:
    """
    Blocks storing passwords, API keys, OAuth tokens, OTP codes, private credentials,
    or sensitive personal inferences inside persistent memory.
    """
    raw = str(text or "").strip()
    if not raw:
        return True, "empty"

    # Secret prefixes & credentials
    secret_patterns = [
        (r"\bAIza[0-9A-Za-z\-_]{25,}\b", "google_api_key"),
        (r"\bsk-[A-Za-z0-9\-_]{16,}\b", "openai_style_key"),
        (r"\bgsk_[A-Za-z0-9]{16,}\b", "groq_api_key"),
        (r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{20,}\b", "github_token"),
        (r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b", "slack_token"),
        (r"\bBearer\s+[A-Za-z0-9\-_\.=]{18,}\b", "bearer_token"),
        (r"\beyJ[A-Za-z0-9\-_]{12,}\.[A-Za-z0-9\-_]{12,}\.[A-Za-z0-9\-_]{8,}\b", "jwt_token"),
    ]
    for pat, reason in secret_patterns:
        if re.search(pat, raw):
            return True, reason

    low = raw.lower()
    if re.search(
        r"\b(?:password|passcode|otp|one[- ]time\s+code|verification\s+code|pin\s+code|client_secret|refresh_token|access_token|oauth_vault|api[_\s]?key)\b\s*(?:is|=|:)\s*\S+",
        low,
    ):
        return True, "credential_or_otp_assignment"

    # Avoid storing sensitive personal guesses (religion, politics, medical diagnosis, financial/SSN)
    sensitive_personal = [
        r"\b\d{3}-\d{2}-\d{4}\b",
        r"\bcredit card\b.*\b\d{12,19}\b",
        r"\bcvv\b\s*(?:is|=|:)?\s*\d{3,4}",
    ]
    for pat in sensitive_personal:
        if re.search(pat, low):
            return True, "sensitive_pii"

    return False, ""


def redact_secrets(text: str) -> str:
    out = str(text or "")
    out = re.sub(r"\bAIza[0-9A-Za-z\-_]{20,}\b", "[REDACTED_KEY]", out)
    out = re.sub(r"\bsk-[A-Za-z0-9\-_]{16,}\b", "[REDACTED_KEY]", out)
    out = re.sub(r"\bgsk_[A-Za-z0-9]{16,}\b", "[REDACTED_KEY]", out)
    out = re.sub(r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{20,}\b", "[REDACTED_TOKEN]", out)
    out = re.sub(r"\bBearer\s+[A-Za-z0-9\-_\.=]{18,}\b", "Bearer [REDACTED]", out)
    return out


class UniversalMemoryEngine:
    """
    Central, provider-independent, user-isolated multi-layer memory engine backed by SQLite WAL + AES-256-GCM.
    """

    def __init__(self, db_path: Optional[str] = None, key_file_path: Optional[str] = None):
        data_dir = get_user_data_dir()
        os.makedirs(data_dir, exist_ok=True)
        self.db_path = db_path or get_db_path()
        self.key_file_path = key_file_path or os.path.join(data_dir, ".adeet_oauth_vault.key")
        self._aes_key = self._load_or_create_aes_key()
        self._db_lock = threading.RLock()
        self._fts_available = False
        self._working_lock = threading.RLock()
        self._working_memory: "OrderedDict[tuple, dict]" = OrderedDict()
        self._repeat_lock = threading.RLock()
        self._repeat_tracker: Dict[int, Dict[str, dict]] = {}
        self._cache_lock = threading.RLock()
        self._query_cache: "OrderedDict[tuple, dict]" = OrderedDict()
        self._indexing_active: Dict[int, bool] = {}
        self._bg_queue: "queue.Queue[Optional[dict]]" = queue.Queue(maxsize=256)
        self._bg_started = False
        self._init_schema()
        self._start_background_worker()

    # ─── Encryption & Key Management ───

    def _load_or_create_aes_key(self) -> bytes:
        env_key = os.environ.get("ADEET_OAUTH_VAULT_KEY", "").strip()
        if env_key:
            return hashlib.sha256(env_key.encode("utf-8")).digest()
        if os.path.exists(self.key_file_path):
            try:
                with open(self.key_file_path, "rb") as f:
                    raw = f.read().strip()
                if raw:
                    return hashlib.sha256(raw).digest()
            except Exception:
                pass
        new_raw = base64.urlsafe_b64encode(os.urandom(32))
        with open(self.key_file_path, "wb") as f:
            f.write(new_raw)
        try:
            os.chmod(self.key_file_path, 0o600)
        except Exception:
            pass
        return hashlib.sha256(new_raw).digest()

    def _encrypt(self, user_id: int, plaintext: str) -> str:
        aes = AESGCM(self._aes_key)
        nonce = os.urandom(12)
        aad = f"adeet-um-v1:{int(user_id)}".encode("utf-8")
        ct = aes.encrypt(nonce, str(plaintext or "").encode("utf-8"), aad)
        return base64.urlsafe_b64encode(nonce + ct).decode("ascii")

    def _decrypt(self, user_id: int, encoded: str) -> str:
        if not encoded:
            return ""
        try:
            raw = base64.urlsafe_b64decode(encoded.encode("ascii"))
            if len(raw) < 13:
                return ""
            nonce, ct = raw[:12], raw[12:]
            aes = AESGCM(self._aes_key)
            aad = f"adeet-um-v1:{int(user_id)}".encode("utf-8")
            return aes.decrypt(nonce, ct, aad).decode("utf-8")
        except Exception:
            return ""

    # ─── SQLite WAL Schema (Strictly Additive, Safe Alongside Existing Tables) ───

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self):
        with self._db_lock:
            with self._get_connection() as conn:
                c = conn.cursor()
                c.execute("""
                CREATE TABLE IF NOT EXISTS um_items (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    layer TEXT NOT NULL DEFAULT 'semantic',
                    category TEXT NOT NULL DEFAULT 'preference',
                    title TEXT NOT NULL DEFAULT '',
                    content_enc TEXT NOT NULL,
                    search_tokens TEXT NOT NULL DEFAULT '',
                    source_type TEXT NOT NULL DEFAULT 'chat',
                    source_ref TEXT DEFAULT '',
                    conversation_id TEXT DEFAULT '',
                    project_name TEXT DEFAULT '',
                    slot_key TEXT DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 0.8,
                    relevance_boost REAL NOT NULL DEFAULT 1.0,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    suppressed INTEGER NOT NULL DEFAULT 0,
                    superseded_by TEXT DEFAULT '',
                    content_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_accessed_at TEXT NOT NULL
                )
                """)
                c.execute("CREATE INDEX IF NOT EXISTS idx_um_items_user_layer ON um_items(user_id, layer, suppressed)")
                c.execute("CREATE INDEX IF NOT EXISTS idx_um_items_user_hash ON um_items(user_id, content_hash)")
                c.execute("CREATE INDEX IF NOT EXISTS idx_um_items_user_proj ON um_items(user_id, project_name)")

                c.execute("""
                CREATE TABLE IF NOT EXISTS um_user_settings (
                    user_id INTEGER PRIMARY KEY,
                    learning_enabled INTEGER NOT NULL DEFAULT 1,
                    historical_consent INTEGER NOT NULL DEFAULT 0,
                    consent_updated_at TEXT DEFAULT '',
                    last_indexed_at TEXT DEFAULT '',
                    style_profile_json TEXT DEFAULT '{}',
                    legacy_migrated INTEGER NOT NULL DEFAULT 0
                )
                """)

                c.execute("""
                CREATE TABLE IF NOT EXISTS um_exclusions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    target_type TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, target_type, target_id)
                )
                """)
                c.execute("CREATE INDEX IF NOT EXISTS idx_um_excl_user ON um_exclusions(user_id, target_type)")

                c.execute("""
                CREATE TABLE IF NOT EXISTS um_feedback (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    conversation_id TEXT DEFAULT '',
                    message_ref TEXT DEFAULT '',
                    provider TEXT DEFAULT '',
                    mode TEXT DEFAULT '',
                    rating TEXT NOT NULL,
                    reason TEXT DEFAULT '',
                    correction_text TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """)
                c.execute("CREATE INDEX IF NOT EXISTS idx_um_feedback_user ON um_feedback(user_id, created_at)")

                c.execute("""
                CREATE TABLE IF NOT EXISTS um_projects (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    project_name TEXT NOT NULL,
                    project_dir TEXT DEFAULT '',
                    architecture_enc TEXT DEFAULT '',
                    modules_enc TEXT DEFAULT '',
                    decisions_enc TEXT DEFAULT '',
                    known_bugs_enc TEXT DEFAULT '',
                    completed_enc TEXT DEFAULT '',
                    pending_enc TEXT DEFAULT '',
                    last_working_state_enc TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active',
                    confidence REAL NOT NULL DEFAULT 0.9,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(user_id, project_name)
                )
                """)
                c.execute("CREATE INDEX IF NOT EXISTS idx_um_projects_user ON um_projects(user_id, updated_at)")

                c.execute("""
                CREATE TABLE IF NOT EXISTS um_diagnostics (
                    user_id INTEGER PRIMARY KEY,
                    last_retrieval_ms REAL DEFAULT 0.0,
                    last_retrieved_count INTEGER DEFAULT 0,
                    total_retrievals INTEGER DEFAULT 0,
                    created_count INTEGER DEFAULT 0,
                    duplicates_rejected INTEGER DEFAULT 0,
                    updates_count INTEGER DEFAULT 0,
                    failures_count INTEGER DEFAULT 0,
                    indexing_status TEXT DEFAULT 'idle',
                    indexed_conversations INTEGER DEFAULT 0,
                    updated_at TEXT DEFAULT ''
                )
                """)

                try:
                    c.execute("""
                    CREATE VIRTUAL TABLE IF NOT EXISTS um_fts USING fts5(
                        item_id UNINDEXED,
                        user_id UNINDEXED,
                        title,
                        search_tokens,
                        category,
                        project_name
                    )
                    """)
                    self._fts_available = True
                except Exception:
                    self._fts_available = False

                conn.commit()

    def _start_background_worker(self):
        if self._bg_started:
            return
        self._bg_started = True

        def _loop():
            while True:
                try:
                    job = self._bg_queue.get()
                    if job is None:
                        break
                    kind = job.get("kind")
                    if kind == "turn":
                        self.learn_from_turn(
                            user_id=job["user_id"],
                            user_msg=job["user_msg"],
                            ai_reply=job.get("ai_reply", ""),
                            conversation_id=job.get("conversation_id", ""),
                            mode=job.get("mode", "normal"),
                            provider=job.get("provider", ""),
                            project_name=job.get("project_name", ""),
                            api_key=job.get("api_key"),
                        )
                    elif kind == "history_index":
                        self._run_historical_index(job["user_id"], max_convs=job.get("max_convs", 40))
                except Exception:
                    pass
                finally:
                    try:
                        self._bg_queue.task_done()
                    except Exception:
                        pass

        t = threading.Thread(target=_loop, daemon=True, name="AdeetUniversalMemoryWorker")
        t.start()

    # ─── Cache & Diagnostics Helpers ───

    def _invalidate_user_cache(self, user_id: int):
        uid = int(user_id)
        with self._cache_lock:
            keys_to_drop = [k for k in self._query_cache if k[0] == uid]
            for k in keys_to_drop:
                self._query_cache.pop(k, None)

    def _bump_diag(self, user_id: int, **updates):
        uid = int(user_id)
        now = _utc_iso()
        with self._db_lock:
            with self._get_connection() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO um_diagnostics (user_id, updated_at) VALUES (?, ?)",
                    (uid, now),
                )
                sets = ["updated_at = ?"]
                vals: List[Any] = [now]
                inc_fields = {"total_retrievals", "created_count", "duplicates_rejected", "updates_count", "failures_count"}
                for k, v in updates.items():
                    if k in inc_fields:
                        sets.append(f"{k} = COALESCE({k}, 0) + ?")
                        vals.append(int(v))
                    elif k in ("last_retrieval_ms", "last_retrieved_count", "indexing_status", "indexed_conversations"):
                        sets.append(f"{k} = ?")
                        vals.append(v)
                vals.append(uid)
                conn.execute(f"UPDATE um_diagnostics SET {', '.join(sets)} WHERE user_id = ?", vals)
                conn.commit()

    def get_diagnostics(self, user_id: int) -> Dict[str, Any]:
        uid = int(user_id)
        settings = self.get_user_settings(uid)
        with self._db_lock:
            with self._get_connection() as conn:
                row = conn.execute("SELECT * FROM um_diagnostics WHERE user_id = ?", (uid,)).fetchone()
                cnt_row = conn.execute(
                    "SELECT COUNT(*) AS total, SUM(CASE WHEN suppressed=0 THEN 1 ELSE 0 END) AS active FROM um_items WHERE user_id = ?",
                    (uid,),
                ).fetchone()
                proj_row = conn.execute("SELECT COUNT(*) AS pcnt FROM um_projects WHERE user_id = ?", (uid,)).fetchone()
        d = dict(row) if row else {
            "user_id": uid,
            "last_retrieval_ms": 0.0,
            "last_retrieved_count": 0,
            "total_retrievals": 0,
            "created_count": 0,
            "duplicates_rejected": 0,
            "updates_count": 0,
            "failures_count": 0,
            "indexing_status": "idle",
            "indexed_conversations": 0,
            "updated_at": "",
        }
        d["active_memories"] = int((cnt_row["active"] if cnt_row else 0) or 0)
        d["total_projects"] = int((proj_row["pcnt"] if proj_row else 0) or 0)
        d["learning_status"] = "active" if settings.get("learning_enabled", True) else "paused"
        d["historical_consent"] = bool(settings.get("historical_consent", False))
        d["fts_enabled"] = self._fts_available
        return d

    # ─── User Settings, Consent & Exclusions (Strictly User-Scoped) ───

    def _ensure_user_settings_row(self, user_id: int) -> None:
        uid = int(user_id)
        with self._db_lock:
            with self._get_connection() as conn:
                conn.execute("INSERT OR IGNORE INTO um_user_settings (user_id) VALUES (?)", (uid,))
                conn.commit()

    def get_user_settings(self, user_id: int) -> Dict[str, Any]:
        uid = int(user_id)
        self._ensure_user_settings_row(uid)
        with self._db_lock:
            with self._get_connection() as conn:
                row = conn.execute("SELECT * FROM um_user_settings WHERE user_id = ?", (uid,)).fetchone()
                excl_rows = conn.execute(
                    "SELECT target_type, target_id, created_at FROM um_exclusions WHERE user_id = ? ORDER BY created_at DESC",
                    (uid,),
                ).fetchall()
        style = {}
        if row and row["style_profile_json"]:
            try:
                style = json.loads(row["style_profile_json"]) or {}
            except Exception:
                style = {}
        excluded_convs = [r["target_id"] for r in excl_rows if r["target_type"] == "conversation"]
        excluded_projects = [r["target_id"] for r in excl_rows if r["target_type"] == "project"]
        return {
            "user_id": uid,
            "learning_enabled": bool(row["learning_enabled"]) if row else True,
            "historical_consent": bool(row["historical_consent"]) if row else False,
            "consent_updated_at": row["consent_updated_at"] if row else "",
            "last_indexed_at": row["last_indexed_at"] if row else "",
            "legacy_migrated": bool(row["legacy_migrated"]) if row else False,
            "style_profile": style,
            "excluded_conversations": excluded_convs,
            "excluded_projects": excluded_projects,
        }

    def set_learning_enabled(self, user_id: int, enabled: bool) -> Dict[str, Any]:
        uid = int(user_id)
        self._ensure_user_settings_row(uid)
        with self._db_lock:
            with self._get_connection() as conn:
                conn.execute(
                    "UPDATE um_user_settings SET learning_enabled = ? WHERE user_id = ?",
                    (1 if enabled else 0, uid),
                )
                conn.commit()
        self._invalidate_user_cache(uid)
        return self.get_user_settings(uid)

    def set_historical_consent(self, user_id: int, granted: bool, trigger_index: bool = True) -> Dict[str, Any]:
        uid = int(user_id)
        self._ensure_user_settings_row(uid)
        now = _utc_iso()
        with self._db_lock:
            with self._get_connection() as conn:
                conn.execute(
                    "UPDATE um_user_settings SET historical_consent = ?, consent_updated_at = ? WHERE user_id = ?",
                    (1 if granted else 0, now, uid),
                )
                conn.commit()
        self._invalidate_user_cache(uid)
        if granted and trigger_index:
            self.enqueue_historical_index(uid)
        return self.get_user_settings(uid)

    def add_exclusion(self, user_id: int, target_type: str, target_id: str) -> Dict[str, Any]:
        uid = int(user_id)
        tt = str(target_type or "").strip().lower()
        tid = str(target_id or "").strip()
        if tt not in ("conversation", "project") or not tid:
            raise ValueError("target_type must be 'conversation' or 'project' with non-empty target_id.")
        with self._db_lock:
            with self._get_connection() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO um_exclusions (user_id, target_type, target_id, created_at) VALUES (?, ?, ?, ?)",
                    (uid, tt, tid, _utc_iso()),
                )
                conn.commit()
        self._invalidate_user_cache(uid)
        return self.get_user_settings(uid)

    def remove_exclusion(self, user_id: int, target_type: str, target_id: str) -> Dict[str, Any]:
        uid = int(user_id)
        tt = str(target_type or "").strip().lower()
        tid = str(target_id or "").strip()
        with self._db_lock:
            with self._get_connection() as conn:
                conn.execute(
                    "DELETE FROM um_exclusions WHERE user_id = ? AND target_type = ? AND target_id = ?",
                    (uid, tt, tid),
                )
                conn.commit()
        self._invalidate_user_cache(uid)
        return self.get_user_settings(uid)

    def is_excluded(self, user_id: int, conversation_id: str = "", project_name: str = "") -> bool:
        uid = int(user_id)
        if not conversation_id and not project_name:
            return False
        with self._db_lock:
            with self._get_connection() as conn:
                if conversation_id:
                    r = conn.execute(
                        "SELECT 1 FROM um_exclusions WHERE user_id = ? AND target_type = 'conversation' AND target_id = ?",
                        (uid, str(conversation_id)),
                    ).fetchone()
                    if r:
                        return True
                if project_name:
                    r = conn.execute(
                        "SELECT 1 FROM um_exclusions WHERE user_id = ? AND target_type = 'project' AND LOWER(target_id) = LOWER(?)",
                        (uid, str(project_name)),
                    ).fetchone()
                    if r:
                        return True
        return False

    def _update_style_profile(self, user_id: int, **updates) -> Dict[str, Any]:
        uid = int(user_id)
        settings = self.get_user_settings(uid)
        prof = dict(settings.get("style_profile") or {})
        for k, v in updates.items():
            if v is None or v == "":
                prof.pop(k, None)
            else:
                prof[k] = v
        with self._db_lock:
            with self._get_connection() as conn:
                conn.execute(
                    "UPDATE um_user_settings SET style_profile_json = ? WHERE user_id = ?",
                    (json.dumps(prof), uid),
                )
                conn.commit()
        self._invalidate_user_cache(uid)
        return prof

    # ─── Layer A: Working Memory (Ephemeral Per-Conversation Ring) ───

    def update_working_memory(
        self,
        user_id: int,
        conversation_id: str = "default",
        topic: str = "",
        temp_instruction: str = "",
        active_tool: str = "",
    ) -> Dict[str, Any]:
        uid = int(user_id)
        cid = str(conversation_id or "default")
        key = (uid, cid)
        with self._working_lock:
            cur = self._working_memory.get(key) or {
                "topic": "",
                "temp_instructions": [],
                "active_tools": [],
                "updated_at": _utc_iso(),
            }
            if topic:
                cur["topic"] = redact_secrets(topic)[:160]
            if temp_instruction and not contains_sensitive_secret(temp_instruction)[0]:
                arr = [x for x in cur["temp_instructions"] if x.lower() != temp_instruction.lower()]
                arr.append(temp_instruction[:180])
                cur["temp_instructions"] = arr[-4:]
            if active_tool:
                tools = [x for x in cur["active_tools"] if x != active_tool]
                tools.append(active_tool)
                cur["active_tools"] = tools[-5:]
            cur["updated_at"] = _utc_iso()
            self._working_memory[key] = cur
            self._working_memory.move_to_end(key)
            while len(self._working_memory) > 64:
                self._working_memory.popitem(last=False)
            return dict(cur)

    def get_working_memory(self, user_id: int, conversation_id: str = "default") -> Dict[str, Any]:
        key = (int(user_id), str(conversation_id or "default"))
        with self._working_lock:
            return dict(self._working_memory.get(key) or {})

    # ─── Core Encrypted CRUD (Semantic, Episodic, Project, Procedural) ───

    def _infer_slot_key(self, category: str, content: str) -> str:
        low = str(content or "").lower()
        cat = str(category or "preference").lower()
        if any(w in low for w in ("short", "concise", "brief", "bullet point", "one-line")) or any(
            w in low for w in ("detailed", "thorough", "in-depth", "long explanation", "step-by-step")
        ):
            return "pref:response_length"
        if any(w in low for w in ("reply in hindi", "speak hindi", "hinglish", "reply in english", "english only", "language")):
            return "pref:language"
        if any(w in low for w in ("2 spaces", "4 spaces", "tabs", "pep8", "snake_case", "camelcase")):
            return "pref:formatting"
        if any(w in low for w in ("complete code", "no placeholders", "full code", "never truncate")):
            return "pref:code_completeness"
        if any(w in low for w in ("prefer python", "use python", "typescript", "javascript", "fastapi", "flask", "react", "luau", "rust")):
            return "pref:primary_stack"
        if cat == "rule" or "directive:" in low or "correction:" in low:
            # Fine-grained topic key avoids colliding unrelated rules
            toks = _tokenize(low)[:4]
            return f"rule:{'_'.join(toks)}" if toks else ""
        return ""

    @staticmethod
    def _is_contradiction(slot_key: str, existing_text: str, new_text: str) -> bool:
        if not slot_key:
            return False
        old_l = existing_text.lower()
        new_l = new_text.lower()
        if slot_key == "pref:response_length":
            short_old = any(w in old_l for w in ("short", "concise", "brief"))
            long_old = any(w in old_l for w in ("detailed", "thorough", "in-depth", "long explanation"))
            short_new = any(w in new_l for w in ("short", "concise", "brief"))
            long_new = any(w in new_l for w in ("detailed", "thorough", "in-depth", "long explanation"))
            return (short_old and long_new) or (long_old and short_new)
        if slot_key == "pref:language":
            for lang_a, lang_b in (("hindi", "english"), ("hinglish", "english only")):
                if (lang_a in old_l and lang_b in new_l) or (lang_b in old_l and lang_a in new_l):
                    return True
        if slot_key == "pref:formatting":
            if ("2 spaces" in old_l and "4 spaces" in new_l) or ("4 spaces" in old_l and "2 spaces" in new_l):
                return True
        if slot_key == "pref:primary_stack":
            for st_a, st_b in (("typescript", "javascript"), ("fastapi", "flask"), ("tabs", "spaces")):
                if (st_a in old_l and st_b in new_l) or (st_b in old_l and st_a in new_l):
                    return True
        return _normalize_text(existing_text) != _normalize_text(new_text) and ("instead of" in new_l or "correction:" in new_l or "not " in new_l)

    def add_memory(
        self,
        user_id: int,
        content: str,
        layer: str = "semantic",
        category: str = "preference",
        title: str = "",
        source_type: str = "chat",
        source_ref: str = "",
        conversation_id: str = "",
        project_name: str = "",
        confidence: float = 0.85,
        pinned: bool = False,
        slot_key: str = "",
        bypass_learning_pause: bool = False,
    ) -> Dict[str, Any]:
        uid = int(user_id)
        clean_text = redact_secrets(str(content or "").strip())
        is_sec, sec_reason = contains_sensitive_secret(clean_text)
        if is_sec:
            return {"status": "rejected", "reason": f"blocked_sensitive:{sec_reason}"}

        if not bypass_learning_pause:
            settings = self.get_user_settings(uid)
            if not settings.get("learning_enabled", True):
                return {"status": "skipped", "reason": "learning_paused"}
            if self.is_excluded(uid, conversation_id=conversation_id, project_name=project_name):
                return {"status": "skipped", "reason": "excluded_scope"}

        layer = layer if layer in MEMORY_LAYERS else "semantic"
        cat = str(category or "preference").strip().lower()[:48]
        title_clean = redact_secrets((title or clean_text[:72]).strip())[:100]
        tokens = " ".join(dict.fromkeys(_tokenize(f"{title_clean} {clean_text} {project_name} {cat}")))
        norm = _normalize_text(clean_text)
        chash = hashlib.sha256(f"{layer}:{cat}:{norm}".encode("utf-8")).hexdigest()[:32]
        slot = slot_key or self._infer_slot_key(cat, clean_text)
        now = _utc_iso()
        conf = max(0.1, min(1.0, float(confidence)))

        with self._db_lock:
            with self._get_connection() as conn:
                # 1. Exact duplicate check within user namespace
                dup = conn.execute(
                    "SELECT id FROM um_items WHERE user_id = ? AND content_hash = ? AND suppressed = 0",
                    (uid, chash),
                ).fetchone()
                if dup:
                    conn.execute(
                        "UPDATE um_items SET confidence = MIN(1.0, MAX(confidence, ?)), updated_at = ? WHERE id = ? AND user_id = ?",
                        (conf, now, dup["id"], uid),
                    )
                    conn.commit()
                    self._bump_diag(uid, duplicates_rejected=1)
                    return {"status": "duplicate", "id": dup["id"]}

                # 2. Near-duplicate or contradiction check in same slot/layer
                new_id = f"mem_{uuid.uuid4().hex[:14]}"
                superseded_ids: List[str] = []
                if slot:
                    slot_rows = conn.execute(
                        "SELECT id, content_enc FROM um_items WHERE user_id = ? AND slot_key = ? AND suppressed = 0",
                        (uid, slot),
                    ).fetchall()
                    for sr in slot_rows:
                        old_txt = self._decrypt(uid, sr["content_enc"])
                        if self._is_contradiction(slot, old_txt, clean_text):
                            superseded_ids.append(sr["id"])

                # Check trigram similarity against recent same-category items for near-duplicates
                recent_same = conn.execute(
                    "SELECT id, content_enc FROM um_items WHERE user_id = ? AND layer = ? AND category = ? AND suppressed = 0 ORDER BY updated_at DESC LIMIT 20",
                    (uid, layer, cat),
                ).fetchall()
                new_tri = _char_trigrams(clean_text)
                new_nums = set(re.findall(r"\b[a-zA-Z_]*\d+[a-zA-Z0-9_]*\b", clean_text.lower()))
                for rs in recent_same:
                    old_txt = self._decrypt(uid, rs["content_enc"])
                    old_nums = set(re.findall(r"\b[a-zA-Z_]*\d+[a-zA-Z0-9_]*\b", old_txt.lower()))
                    if new_nums != old_nums:
                        continue
                    sim = _cosine_similarity(new_tri, _char_trigrams(old_txt))
                    if sim >= 0.92:
                        conn.execute(
                            "UPDATE um_items SET confidence = MIN(1.0, confidence + 0.05), updated_at = ? WHERE id = ? AND user_id = ?",
                            (now, rs["id"], uid),
                        )
                        conn.commit()
                        self._bump_diag(uid, duplicates_rejected=1)
                        return {"status": "duplicate", "id": rs["id"]}

                enc_val = self._encrypt(uid, clean_text)
                conn.execute(
                    """
                    INSERT INTO um_items (
                        id, user_id, layer, category, title, content_enc, search_tokens,
                        source_type, source_ref, conversation_id, project_name, slot_key,
                        confidence, relevance_boost, pinned, suppressed, superseded_by,
                        content_hash, created_at, updated_at, last_accessed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', ?, ?, ?, ?)
                    """,
                    (
                        new_id, uid, layer, cat, title_clean, enc_val, tokens,
                        source_type, source_ref, str(conversation_id or ""), str(project_name or ""),
                        slot, conf, 1.25 if pinned else 1.0, 1 if pinned else 0,
                        chash, now, now, now,
                    ),
                )
                if self._fts_available:
                    conn.execute(
                        "INSERT INTO um_fts (item_id, user_id, title, search_tokens, category, project_name) VALUES (?, ?, ?, ?, ?, ?)",
                        (new_id, str(uid), title_clean, tokens, cat, str(project_name or "")),
                    )
                for old_id in superseded_ids:
                    conn.execute(
                        "UPDATE um_items SET suppressed = 1, superseded_by = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                        (new_id, now, old_id, uid),
                    )
                conn.commit()

        self._invalidate_user_cache(uid)
        self._bump_diag(uid, created_count=1, updates_count=len(superseded_ids))
        return {
            "status": "created",
            "id": new_id,
            "layer": layer,
            "category": cat,
            "superseded": superseded_ids,
        }

    def list_memories(
        self,
        user_id: int,
        layer: str = "",
        category: str = "",
        query: str = "",
        include_superseded: bool = False,
        limit: int = 80,
    ) -> List[Dict[str, Any]]:
        uid = int(user_id)
        where = ["user_id = ?"]
        params: List[Any] = [uid]
        if not include_superseded:
            where.append("suppressed = 0")
        if layer:
            where.append("layer = ?")
            params.append(layer)
        if category:
            where.append("category = ?")
            params.append(category)
        params.append(max(1, min(300, int(limit))))

        with self._db_lock:
            with self._get_connection() as conn:
                rows = conn.execute(
                    f"SELECT * FROM um_items WHERE {' AND '.join(where)} ORDER BY pinned DESC, updated_at DESC LIMIT ?",
                    params,
                ).fetchall()

        q_low = str(query or "").strip().lower()
        out = []
        for r in rows:
            txt = self._decrypt(uid, r["content_enc"])
            if not txt:
                continue
            if q_low and q_low not in txt.lower() and q_low not in (r["title"] or "").lower() and q_low not in (r["category"] or "").lower() and q_low not in (r["project_name"] or "").lower():
                continue
            out.append({
                "id": r["id"],
                "layer": r["layer"],
                "category": r["category"],
                "title": r["title"],
                "content": txt,
                "source_type": r["source_type"],
                "source_ref": r["source_ref"],
                "conversation_id": r["conversation_id"],
                "project_name": r["project_name"],
                "confidence": round(float(r["confidence"] or 0.8), 2),
                "pinned": bool(r["pinned"]),
                "suppressed": bool(r["suppressed"]),
                "superseded_by": r["superseded_by"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            })
        return out

    def update_memory(
        self,
        user_id: int,
        memory_id: str,
        new_content: str,
        category: Optional[str] = None,
        layer: Optional[str] = None,
        confidence: Optional[float] = None,
    ) -> Dict[str, Any]:
        uid = int(user_id)
        clean_text = redact_secrets(str(new_content or "").strip())
        is_sec, sec_reason = contains_sensitive_secret(clean_text)
        if is_sec:
            return {"status": "rejected", "reason": f"blocked_sensitive:{sec_reason}"}

        with self._db_lock:
            with self._get_connection() as conn:
                row = conn.execute(
                    "SELECT * FROM um_items WHERE id = ? AND user_id = ?",
                    (memory_id, uid),
                ).fetchone()
                if not row:
                    return {"status": "error", "message": "Memory not found."}
                cat = str(category or row["category"]).strip().lower()
                lay = str(layer or row["layer"]).strip().lower()
                if lay not in MEMORY_LAYERS:
                    lay = row["layer"]
                title_clean = clean_text[:72]
                tokens = " ".join(dict.fromkeys(_tokenize(f"{title_clean} {clean_text} {row['project_name']} {cat}")))
                chash = hashlib.sha256(f"{lay}:{cat}:{_normalize_text(clean_text)}".encode("utf-8")).hexdigest()[:32]
                now = _utc_iso()
                conf = float(confidence) if confidence is not None else min(1.0, max(float(row["confidence"]), 0.95))
                conn.execute(
                    """
                    UPDATE um_items SET layer = ?, category = ?, title = ?, content_enc = ?, search_tokens = ?,
                        content_hash = ?, confidence = ?, updated_at = ?
                    WHERE id = ? AND user_id = ?
                    """,
                    (lay, cat, title_clean, self._encrypt(uid, clean_text), tokens, chash, conf, now, memory_id, uid),
                )
                if self._fts_available:
                    conn.execute("DELETE FROM um_fts WHERE item_id = ? AND user_id = ?", (memory_id, str(uid)))
                    conn.execute(
                        "INSERT INTO um_fts (item_id, user_id, title, search_tokens, category, project_name) VALUES (?, ?, ?, ?, ?, ?)",
                        (memory_id, str(uid), title_clean, tokens, cat, row["project_name"] or ""),
                    )
                conn.commit()
        self._invalidate_user_cache(uid)
        self._bump_diag(uid, updates_count=1)
        return {"status": "success", "id": memory_id, "content": clean_text}

    def delete_memory(self, user_id: int, memory_id: str) -> bool:
        uid = int(user_id)
        with self._db_lock:
            with self._get_connection() as conn:
                cur = conn.execute("DELETE FROM um_items WHERE id = ? AND user_id = ?", (memory_id, uid))
                if self._fts_available:
                    conn.execute("DELETE FROM um_fts WHERE item_id = ? AND user_id = ?", (memory_id, str(uid)))
                conn.commit()
                deleted = cur.rowcount > 0
        if deleted:
            self._invalidate_user_cache(uid)
            self._bump_diag(uid, updates_count=1)
        return deleted

    def clear_user_memories(self, user_id: int) -> Dict[str, Any]:
        uid = int(user_id)
        with self._db_lock:
            with self._get_connection() as conn:
                c1 = conn.execute("DELETE FROM um_items WHERE user_id = ?", (uid,)).rowcount
                c2 = conn.execute("DELETE FROM um_projects WHERE user_id = ?", (uid,)).rowcount
                conn.execute("DELETE FROM um_feedback WHERE user_id = ?", (uid,))
                if self._fts_available:
                    conn.execute("DELETE FROM um_fts WHERE user_id = ?", (str(uid),))
                conn.execute("UPDATE um_user_settings SET style_profile_json = '{}' WHERE user_id = ?", (uid,))
                conn.commit()
        with self._working_lock:
            for k in [wk for wk in self._working_memory if wk[0] == uid]:
                self._working_memory.pop(k, None)
        self._invalidate_user_cache(uid)
        return {"status": "success", "deleted_items": int(c1 or 0), "deleted_projects": int(c2 or 0)}

    # ─── Layer D: User-Scoped Project Memory ───

    def upsert_project(
        self,
        user_id: int,
        project_name: str,
        project_dir: str = "",
        architecture: str = "",
        modules: Optional[List[str]] = None,
        decisions: Optional[List[str]] = None,
        known_bugs: Optional[List[str]] = None,
        completed_features: Optional[List[str]] = None,
        pending_tasks: Optional[List[str]] = None,
        last_working_state: str = "",
        status: str = "active",
    ) -> Dict[str, Any]:
        uid = int(user_id)
        pname = redact_secrets(str(project_name or "").strip())[:100]
        if not pname:
            return {"status": "error", "message": "project_name required"}
        settings = self.get_user_settings(uid)
        if not settings.get("learning_enabled", True) or self.is_excluded(uid, project_name=pname):
            return {"status": "skipped", "reason": "paused_or_excluded"}

        now = _utc_iso()
        with self._db_lock:
            with self._get_connection() as conn:
                ex = conn.execute(
                    "SELECT * FROM um_projects WHERE user_id = ? AND LOWER(project_name) = LOWER(?)",
                    (uid, pname),
                ).fetchone()

                def _merge_list(old_enc: str, add_vals: Optional[List[str]]) -> str:
                    cur_list: List[str] = []
                    if old_enc:
                        try:
                            cur_list = json.loads(self._decrypt(uid, old_enc)) or []
                        except Exception:
                            cur_list = []
                    for item in (add_vals or []):
                        s = redact_secrets(str(item or "").strip())
                        if s and not contains_sensitive_secret(s)[0] and s not in cur_list:
                            cur_list.append(s[:180])
                    return self._encrypt(uid, json.dumps(cur_list[-20:]))

                if ex:
                    old_arch = self._decrypt(uid, ex["architecture_enc"])
                    arch_val = redact_secrets(architecture) if architecture else old_arch
                    old_state = self._decrypt(uid, ex["last_working_state_enc"])
                    state_val = redact_secrets(last_working_state) if last_working_state else old_state
                    conn.execute(
                        """
                        UPDATE um_projects SET
                            project_dir = ?, architecture_enc = ?, modules_enc = ?, decisions_enc = ?,
                            known_bugs_enc = ?, completed_enc = ?, pending_enc = ?, last_working_state_enc = ?,
                            status = ?, updated_at = ?
                        WHERE id = ? AND user_id = ?
                        """,
                        (
                            project_dir or ex["project_dir"],
                            self._encrypt(uid, arch_val),
                            _merge_list(ex["modules_enc"], modules),
                            _merge_list(ex["decisions_enc"], decisions),
                            _merge_list(ex["known_bugs_enc"], known_bugs),
                            _merge_list(ex["completed_enc"], completed_features),
                            _merge_list(ex["pending_enc"], pending_tasks),
                            self._encrypt(uid, state_val),
                            status or ex["status"],
                            now,
                            ex["id"],
                            uid,
                        ),
                    )
                    pid = ex["id"]
                else:
                    pid = f"proj_{uuid.uuid4().hex[:12]}"
                    conn.execute(
                        """
                        INSERT INTO um_projects (
                            id, user_id, project_name, project_dir, architecture_enc, modules_enc,
                            decisions_enc, known_bugs_enc, completed_enc, pending_enc,
                            last_working_state_enc, status, confidence, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.9, ?, ?)
                        """,
                        (
                            pid, uid, pname, project_dir,
                            self._encrypt(uid, redact_secrets(architecture or "")),
                            _merge_list("", modules),
                            _merge_list("", decisions),
                            _merge_list("", known_bugs),
                            _merge_list("", completed_features),
                            _merge_list("", pending_tasks),
                            self._encrypt(uid, redact_secrets(last_working_state or "")),
                            status, now, now,
                        ),
                    )
                conn.commit()
        self._invalidate_user_cache(uid)
        return {"status": "success", "id": pid, "project_name": pname}

    def list_projects(self, user_id: int, limit: int = 20) -> List[Dict[str, Any]]:
        uid = int(user_id)
        with self._db_lock:
            with self._get_connection() as conn:
                rows = conn.execute(
                    "SELECT * FROM um_projects WHERE user_id = ? ORDER BY updated_at DESC LIMIT ?",
                    (uid, limit),
                ).fetchall()
        out = []
        for r in rows:
            def _jl(enc_col):
                try:
                    return json.loads(self._decrypt(uid, r[enc_col]) or "[]")
                except Exception:
                    return []
            out.append({
                "id": r["id"],
                "project_name": r["project_name"],
                "project_dir": r["project_dir"],
                "architecture": self._decrypt(uid, r["architecture_enc"]),
                "modules": _jl("modules_enc"),
                "decisions": _jl("decisions_enc"),
                "known_bugs": _jl("known_bugs_enc"),
                "completed_features": _jl("completed_enc"),
                "pending_tasks": _jl("pending_enc"),
                "last_working_state": self._decrypt(uid, r["last_working_state_enc"]),
                "status": r["status"],
                "confidence": round(float(r["confidence"] or 0.9), 2),
                "updated_at": r["updated_at"],
            })
        return out

    # ─── Hybrid Retrieval (Keyword + FTS5 + Cosine Vector + Recency + Project/History) ───

    def _needs_memory_context(self, query: str) -> Tuple[bool, bool, bool]:
        """Returns (needs_retrieval, wants_project_continuation, wants_past_chat_recall)."""
        q = str(query or "").strip().lower()
        if not q:
            return False, False, False
        # Trivial greetings / bare math don't need full history dump, though style preferences still help if learned
        proj_signals = (
            "continue my previous project", "continue the project", "previous project",
            "same project", "project we built", "remember how we built", "last working state",
            "where we left off", "known bugs", "architecture", "our app", "my app", "my project",
        )
        history_signals = (
            "last time", "earlier", "we decided", "did i ask", "you forgot",
            "remember what", "previously", "before", "same settings", "like before",
        )
        wants_proj = any(s in q for s in proj_signals)
        wants_hist = any(s in q for s in history_signals)
        return True, wants_proj, wants_hist

    def retrieve_context(
        self,
        user_id: int,
        query: str,
        mode: str = "normal",
        conversation_id: str = "",
        project_hint: str = "",
        limit: int = 6,
    ) -> Dict[str, Any]:
        """
        Bounded hybrid retrieval strictly isolated to user_id.
        Returns retrieved items, projects, relevant historical chat snippets, and timing diagnostics.
        """
        t0 = time.perf_counter()
        uid = int(user_id)
        q_str = str(query or "").strip()
        cache_key = (uid, q_str[:160].lower(), str(mode or "normal").lower(), str(conversation_id or ""), limit)
        with self._cache_lock:
            cached = self._query_cache.get(cache_key)
            if cached and (time.time() - cached["ts"]) < 20.0:
                res = dict(cached["data"])
                res["cache_hit"] = True
                return res

        try:
            settings = self.get_user_settings(uid)
            _, wants_proj, wants_hist = self._needs_memory_context(q_str)
            q_tokens = set(_tokenize(q_str))
            q_tri = _char_trigrams(q_str)
            now_dt = datetime.datetime.now(datetime.timezone.utc)

            candidate_ids: List[str] = []
            fts_rank: Dict[str, float] = {}
            rows = []

            with self._db_lock:
                with self._get_connection() as conn:
                    # 1. FTS5 pre-filter ordered by BM25 relevance when query tokens exist
                    if self._fts_available and q_tokens:
                        safe_terms = [re.sub(r"[^a-zA-Z0-9\u0900-\u097F_]", "", t) for t in list(q_tokens)[:8]]
                        fts_q = " OR ".join(f'"{t}"*' for t in safe_terms if len(t) >= 2)
                        if fts_q:
                            try:
                                frows = conn.execute(
                                    "SELECT item_id, bm25(um_fts) AS rank FROM um_fts WHERE user_id = ? AND um_fts MATCH ? ORDER BY rank ASC LIMIT 40",
                                    (str(uid), fts_q),
                                ).fetchall()
                                for idx_f, fr in enumerate(frows):
                                    candidate_ids.append(fr["item_id"])
                                    fts_rank[fr["item_id"]] = max(0.1, 1.0 - (idx_f * 0.02))
                            except Exception:
                                pass

                    # 2. Always include pinned/high-confidence user preferences/rules + recent items (bounded <= 60 rows)
                    pinned_rows = conn.execute(
                        "SELECT * FROM um_items WHERE user_id = ? AND suppressed = 0 AND (pinned = 1 OR category IN ('rule', 'preference', 'coding_style', 'language')) ORDER BY confidence DESC, updated_at DESC LIMIT 25",
                        (uid,),
                    ).fetchall()
                    recent_rows = conn.execute(
                        "SELECT * FROM um_items WHERE user_id = ? AND suppressed = 0 ORDER BY updated_at DESC LIMIT 35",
                        (uid,),
                    ).fetchall()

                    fts_rows = []
                    if candidate_ids:
                        placeholders = ",".join("?" for _ in candidate_ids)
                        fts_rows = conn.execute(
                            f"SELECT * FROM um_items WHERE user_id = ? AND suppressed = 0 AND id IN ({placeholders})",
                            [uid, *candidate_ids],
                        ).fetchall()

                    seen_ids = set()
                    for r in [*fts_rows, *pinned_rows, *recent_rows]:
                        if r["id"] not in seen_ids:
                            seen_ids.add(r["id"])
                            rows.append(r)

            excluded_convs = set(settings.get("excluded_conversations") or [])
            excluded_projs = {p.lower() for p in (settings.get("excluded_projects") or [])}

            scored = []
            for r in rows:
                if r["conversation_id"] and r["conversation_id"] in excluded_convs:
                    continue
                if r["project_name"] and r["project_name"].lower() in excluded_projs:
                    continue
                # Isolate Grok Abuse tone rules outside grok_abuse mode
                content = self._decrypt(uid, r["content_enc"])
                if not content:
                    continue
                if mode not in ("grok_abuse", "abuse"):
                    if any(bad in content.lower() for bad in ("profanity", "abuse mode", "bhenchod", "madarchod", "chutiya", "vulgar", "swear")):
                        continue

                c_tri = _char_trigrams(content)
                c_tok = set(_tokenize(f"{r['title']} {content} {r['project_name']}"))
                overlap = (len(q_tokens & c_tok) / max(1, len(q_tokens))) if q_tokens else 0.0
                vec_sim = _cosine_similarity(q_tri, c_tri) if q_str else 0.0
                fts_sc = fts_rank.get(r["id"], 0.0)

                # Recency decay
                try:
                    upd_dt = datetime.datetime.strptime(r["updated_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
                    age_days = max(0.0, (now_dt - upd_dt).total_seconds() / 86400.0)
                except Exception:
                    age_days = 7.0
                recency_sc = 1.0 / (1.0 + age_days / 14.0)

                conf = float(r["confidence"] or 0.8)
                core_pref_bonus = 0.28 if (r["category"] in ("rule", "preference", "coding_style", "language") and conf >= 0.8) else 0.0
                same_proj_bonus = 0.35 if (project_hint and r["project_name"] and project_hint.lower() in r["project_name"].lower()) else 0.0
                same_conv_bonus = 0.15 if (conversation_id and r["conversation_id"] == conversation_id) else 0.0

                total_sc = (
                    (overlap * 2.2)
                    + (vec_sim * 1.4)
                    + (fts_sc * 0.9)
                    + (recency_sc * 0.35)
                    + (conf * 0.4)
                    + core_pref_bonus
                    + same_proj_bonus
                    + same_conv_bonus
                )
                # Keep core high-confidence rules/preferences + strong query matches
                if total_sc >= 0.72 or (r["pinned"] and conf >= 0.85) or (overlap > 0 or vec_sim >= 0.16):
                    scored.append((total_sc, {
                        "id": r["id"],
                        "layer": r["layer"],
                        "category": r["category"],
                        "title": r["title"],
                        "content": content,
                        "confidence": round(conf, 2),
                        "source_type": r["source_type"],
                        "project_name": r["project_name"],
                        "updated_at": r["updated_at"],
                        "score": round(total_sc, 3),
                    }))

            scored.sort(key=lambda x: x[0], reverse=True)
            selected_items = [x[1] for x in scored[:limit]]

            # Retrieve matching projects when relevant or requested
            all_projs = [p for p in self.list_projects(uid, limit=10) if p["project_name"].lower() not in excluded_projs]
            matched_projs = []
            for p in all_projs:
                p_txt = f"{p['project_name']} {p['architecture']} {' '.join(p['modules'])} {' '.join(p['pending_tasks'])}".lower()
                p_toks = set(_tokenize(p_txt))
                if wants_proj or (project_hint and project_hint.lower() in p["project_name"].lower()) or (q_tokens & p_toks):
                    matched_projs.append(p)
            if wants_proj and not matched_projs and all_projs:
                matched_projs = all_projs[:2]

            # Retrieve strictly user-scoped past conversation excerpts if relevant or explicitly recalled
            past_excerpts = self._search_user_conversations(
                uid,
                q_str,
                exclude_conv_id=conversation_id,
                excluded_convs=excluded_convs,
                wants_last_chat=wants_hist,
                limit=3,
            )

            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            self._bump_diag(
                uid,
                last_retrieval_ms=elapsed_ms,
                last_retrieved_count=len(selected_items) + len(matched_projs) + len(past_excerpts),
                total_retrievals=1,
            )

            res = {
                "items": selected_items,
                "projects": matched_projs[:2],
                "past_conversations": past_excerpts,
                "style_profile": settings.get("style_profile") or {},
                "working": self.get_working_memory(uid, conversation_id),
                "retrieval_ms": elapsed_ms,
                "retrieved_count": len(selected_items) + len(matched_projs) + len(past_excerpts),
                "cache_hit": False,
            }
            with self._cache_lock:
                self._query_cache[cache_key] = {"ts": time.time(), "data": dict(res)}
                self._query_cache.move_to_end(cache_key)
                while len(self._query_cache) > 64:
                    self._query_cache.popitem(last=False)
            return res
        except Exception as e:
            self._bump_diag(uid, failures_count=1)
            return {
                "items": [],
                "projects": [],
                "past_conversations": [],
                "style_profile": {},
                "working": {},
                "retrieval_ms": round((time.perf_counter() - t0) * 1000, 2),
                "retrieved_count": 0,
                "error": str(e),
            }

    def _search_user_conversations(
        self,
        user_id: int,
        query: str,
        exclude_conv_id: str = "",
        excluded_convs: Optional[set] = None,
        wants_last_chat: bool = False,
        limit: int = 3,
    ) -> List[Dict[str, str]]:
        """Strictly user_id-isolated conversation search inside adeet_memory.db."""
        uid = int(user_id)
        excluded = excluded_convs or set()
        tokens = set(_tokenize(query))
        if not tokens and not wants_last_chat:
            return []
        try:
            with self._db_lock:
                with self._get_connection() as conn:
                    rows = conn.execute(
                        """
                        SELECT m.conversation_id, c.title, m.role, m.content, m.created_at
                        FROM messages m
                        JOIN conversations c ON c.id = m.conversation_id
                        WHERE m.user_id = ? AND c.user_id = ? AND c.deleted_at IS NULL
                          AND (? = '' OR m.conversation_id != ?)
                        ORDER BY m.created_at DESC
                        LIMIT 150
                        """,
                        (uid, uid, str(exclude_conv_id or ""), str(exclude_conv_id or "")),
                    ).fetchall()
        except Exception:
            return []

        if wants_last_chat and not tokens:
            # Recall the most recent user message / conversation topic
            out = []
            seen = set()
            for r in rows:
                cid = r["conversation_id"]
                if cid in excluded or cid in seen or r["role"] != "user":
                    continue
                txt = str(r["content"] or "").strip().replace("\n", " ")
                if len(txt) < 4:
                    continue
                seen.add(cid)
                out.append({
                    "conversation_id": cid,
                    "title": r["title"] or "Previous Chat",
                    "role": r["role"],
                    "excerpt": (txt[:220] + "...") if len(txt) > 220 else txt,
                })
                if len(out) >= limit:
                    break
            return out

        scored = []
        seen_c = set()
        for idx, r in enumerate(rows):
            cid = r["conversation_id"]
            if cid in excluded:
                continue
            txt = str(r["content"] or "").strip()
            if len(txt) < 6:
                continue
            low = txt.lower()
            hits = sum(1 for tok in tokens if tok in low)
            if hits <= 0:
                continue
            scored.append((hits, -idx, cid, r["title"] or "Previous Chat", r["role"], txt))

        scored.sort(reverse=True)
        out = []
        for _, _, cid, title, role, txt in scored:
            if cid in seen_c:
                continue
            seen_c.add(cid)
            sn = txt.replace("\n", " ")
            if len(sn) > 220:
                sn = sn[:220] + "..."
            out.append({"conversation_id": cid, "title": title, "role": role, "excerpt": sn})
            if len(out) >= limit:
                break
        if wants_last_chat and not out:
            for r in rows:
                cid = r["conversation_id"]
                if cid in excluded or cid in seen_c or r["role"] != "user":
                    continue
                txt = str(r["content"] or "").strip().replace("\n", " ")
                if len(txt) < 4:
                    continue
                seen_c.add(cid)
                out.append({
                    "conversation_id": cid,
                    "title": r["title"] or "Previous Chat",
                    "role": r["role"],
                    "excerpt": (txt[:220] + "...") if len(txt) > 220 else txt,
                })
                if len(out) >= limit:
                    break
        return out

    def format_prompt_context(
        self,
        user_id: int,
        query: str,
        mode: str = "normal",
        conversation_id: str = "",
        compact: bool = False,
        cross_chat_snippets: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """
        Formats concise, relevant memory context across ALL modes and ALL providers
        (including compact=True for local Ollama Qwen2.5-Coder 3B).
        """
        uid = int(user_id)
        ctx = self.retrieve_context(
            uid,
            query=query,
            mode=mode,
            conversation_id=conversation_id,
            limit=4 if compact else 7,
        )
        items = ctx.get("items") or []
        projs = ctx.get("projects") or []
        past_chats = ctx.get("past_conversations") or []
        style = ctx.get("style_profile") or {}
        working = ctx.get("working") or {}

        # Merge legacy cross_chat_snippets ONLY if not already present (never bypass exclusions)
        excluded_convs = set(self.get_user_settings(uid).get("excluded_conversations") or [])
        if cross_chat_snippets:
            seen_cids = {p.get("conversation_id") for p in past_chats}
            for sn in cross_chat_snippets:
                cid = sn.get("conversation_id")
                if cid and (cid in excluded_convs or cid in seen_cids):
                    continue
                past_chats.append(sn)

        if not (items or projs or past_chats or style or working.get("temp_instructions")):
            return ""

        lines = ["[USER MEMORY & CONTINUITY CONTEXT — Scoped Strictly to Active User]:"]
        if style:
            st_parts = []
            if style.get("preferred_length"):
                st_parts.append(f"response_length={style['preferred_length']}")
            if style.get("preferred_language"):
                st_parts.append(f"language={style['preferred_language']}")
            if style.get("coding_style"):
                st_parts.append(f"coding_style={style['coding_style']}")
            if st_parts:
                lines.append("• Personalization Profile: " + ", ".join(st_parts))

        if items:
            lines.append("• Relevant Saved Preferences, Corrections & Memories:")
            for it in items[: (4 if compact else 7)]:
                tag = f"{it['layer']}/{it['category']}"
                lines.append(f"  - [{tag}] {it['content'][:220]}")

        if projs:
            lines.append("• Active User Project State:")
            for pr in projs[: (1 if compact else 2)]:
                parts = [f"Project '{pr['project_name']}' ({pr['status']})"]
                if pr.get("architecture"):
                    parts.append(f"Arch: {pr['architecture'][:110]}")
                if pr.get("modules"):
                    parts.append(f"Files/Modules: {', '.join(pr['modules'][:5])}")
                if pr.get("pending_tasks"):
                    parts.append(f"Pending: {'; '.join(pr['pending_tasks'][:3])}")
                if pr.get("last_working_state"):
                    parts.append(f"Last state: {pr['last_working_state'][:100]}")
                lines.append("  - " + " | ".join(parts))

        if past_chats:
            lines.append("• Relevant Past Conversations (User-Isolated):")
            for pc in past_chats[: (2 if compact else 3)]:
                ex = str(pc.get("excerpt") or "")[: (140 if compact else 220)]
                lines.append(f"  - [{pc.get('title') or 'Past Chat'}]: {ex}")

        if working.get("temp_instructions"):
            lines.append("• Current Chat Working Instructions: " + "; ".join(working["temp_instructions"][-2:]))

        lines.append("[END USER MEMORY]")
        return "\n".join(lines)

    # ─── Continuous Learning & Correction Engine ───

    def enqueue_turn(
        self,
        user_id: int,
        user_msg: str,
        ai_reply: str = "",
        conversation_id: str = "",
        mode: str = "normal",
        provider: str = "",
        project_name: str = "",
        api_key: Optional[str] = None,
    ) -> None:
        if not user_id or not user_msg:
            return
        # Update fast working memory synchronously so immediate follow-up turns see it
        self.update_working_memory(user_id, conversation_id=conversation_id, topic=user_msg[:120])
        try:
            self._bg_queue.put_nowait({
                "kind": "turn",
                "user_id": int(user_id),
                "user_msg": user_msg,
                "ai_reply": ai_reply,
                "conversation_id": str(conversation_id or ""),
                "mode": str(mode or "normal"),
                "provider": str(provider or ""),
                "project_name": str(project_name or ""),
                "api_key": api_key,
            })
        except queue.Full:
            pass

    def _record_or_promote_repeated(self, user_id: int, key: str, content: str, category: str = "preference") -> bool:
        """Separates one-off requests from recurring user patterns; promotes after 2+ occurrences."""
        uid = int(user_id)
        with self._repeat_lock:
            umap = self._repeat_tracker.setdefault(uid, {})
            entry = umap.get(key) or {"count": 0, "text": content}
            entry["count"] += 1
            entry["text"] = content
            umap[key] = entry
            return entry["count"] >= 2

    def learn_from_turn(
        self,
        user_id: int,
        user_msg: str,
        ai_reply: str = "",
        conversation_id: str = "",
        mode: str = "normal",
        provider: str = "",
        project_name: str = "",
        api_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        uid = int(user_id)
        msg = str(user_msg or "").strip()
        if not msg:
            return {"status": "empty"}
        settings = self.get_user_settings(uid)
        if not settings.get("learning_enabled", True):
            return {"status": "skipped", "reason": "learning_paused"}
        if self.is_excluded(uid, conversation_id=conversation_id, project_name=project_name):
            return {"status": "skipped", "reason": "excluded"}
        if contains_sensitive_secret(msg)[0]:
            return {"status": "rejected", "reason": "sensitive_content"}

        low = msg.lower()
        actions_taken = []

        # 1. Explicit memorization / rule / permanent instruction ("remember that...", "from now on...", "always...", "never...")
        explicit_mem = (
            "remember that", "remember this", "keep in mind", "always remember",
            "don't forget", "dont forget", "yaad rakhna", "hamesha yaad rakh",
            "from now on", "always use", "never use", "prefer ", "i prefer ",
            "stop using", "don't use", "dont use", "make sure you always",
        )
        if any(p in low for p in explicit_mem):
            cleaned = msg
            for p in ("remember that", "remember this", "keep in mind", "always remember", "yaad rakhna"):
                cleaned = re.sub(re.escape(p), "", cleaned, flags=re.IGNORECASE)
            cleaned = cleaned.strip(" :,-.")
            if len(cleaned) >= 6:
                cat = "rule" if any(w in low for w in ("never", "always", "don't", "dont", "stop", "from now on")) else "preference"
                res = self.add_memory(
                    uid, cleaned, layer="semantic", category=cat,
                    source_type="explicit_instruction", source_ref=f"{mode}/{provider}",
                    conversation_id=conversation_id, project_name=project_name,
                    confidence=0.95, pinned=True,
                )
                actions_taken.append(res)

        # 2. Explicit correction learning ("no, use...", "wrong, it should be...", "actually...", "correction:")
        correction_triggers = (
            "that's wrong", "thats wrong", "you are wrong", "incorrect,",
            "no, use", "no use ", "actually,", "correction:", "instead use",
            "don't do that", "fix that mistake", "galat hai",
        )
        if any(t in low for t in correction_triggers):
            res = self.add_memory(
                uid, f"User correction: {msg[:260]}", layer="semantic", category="rule",
                source_type="correction", source_ref=f"{mode}/{provider}",
                conversation_id=conversation_id, project_name=project_name,
                confidence=0.96, pinned=True,
            )
            actions_taken.append(res)

        # 3. Temporary one-off vs repeated coding/response preference detection
        if any(p in low for p in ("complete python code", "full python code", "with explanations", "step-by-step explanation")):
            explicit_perm = any(w in low for w in ("always", "prefer", "usually", "every time"))
            promoted = explicit_perm or self._record_or_promote_repeated(uid, "pref:complete_python_exp", msg[:180])
            if promoted:
                actions_taken.append(self.add_memory(
                    uid,
                    "Prefers complete runnable Python code with clear explanations.",
                    layer="semantic", category="coding_style",
                    source_type="pattern", conversation_id=conversation_id,
                    confidence=0.9, pinned=True, slot_key="pref:code_completeness",
                ))
                self._update_style_profile(uid, coding_style="complete_code_with_explanations")
            else:
                self.update_working_memory(uid, conversation_id, temp_instruction=msg[:160])

        # Response length style (only promote if explicit "always/prefer" or repeated)
        if any(p in low for p in ("keep answers short", "be concise", "short answers", "brief answers")):
            if any(w in low for w in ("always", "prefer", "usually")) or self._record_or_promote_repeated(uid, "pref:short", "short"):
                actions_taken.append(self.add_memory(
                    uid, "Prefers concise, short responses.", layer="semantic", category="preference",
                    source_type="style", conversation_id=conversation_id, confidence=0.88, pinned=True, slot_key="pref:response_length",
                ))
                self._update_style_profile(uid, preferred_length="concise")
        elif any(p in low for p in ("detailed explanation", "explain in detail", "comprehensive answer")):
            if any(w in low for w in ("always", "prefer", "usually")) or self._record_or_promote_repeated(uid, "pref:detailed", "detailed"):
                actions_taken.append(self.add_memory(
                    uid, "Prefers detailed, thorough explanations.", layer="semantic", category="preference",
                    source_type="style", conversation_id=conversation_id, confidence=0.88, pinned=True, slot_key="pref:response_length",
                ))
                self._update_style_profile(uid, preferred_length="detailed")

        # 4. Language preference detection (only explicit or repeated Hinglish/Hindi cues)
        if any(p in low for p in ("reply in hindi", "talk in hindi", "speak hindi", "hindi me bol")):
            actions_taken.append(self.add_memory(
                uid, "Prefers responses in Hindi.", layer="semantic", category="language",
                source_type="language", conversation_id=conversation_id, confidence=0.94, pinned=True, slot_key="pref:language",
            ))
            self._update_style_profile(uid, preferred_language="Hindi")
        elif any(p in low for p in ("reply in english", "english only", "speak english")):
            actions_taken.append(self.add_memory(
                uid, "Prefers responses in English.", layer="semantic", category="language",
                source_type="language", conversation_id=conversation_id, confidence=0.94, pinned=True, slot_key="pref:language",
            ))
            self._update_style_profile(uid, preferred_language="English")

        # 5. Procedural workflow extraction ("first ... then ...", "workflow:")
        if any(p in low for p in ("my workflow is", "our workflow", "always run tests after", "first plan then", "before editing")):
            actions_taken.append(self.add_memory(
                uid, f"Preferred workflow: {msg[:240]}", layer="procedural", category="workflow",
                source_type="workflow", conversation_id=conversation_id, project_name=project_name, confidence=0.88,
            ))

        # 6. Project state extraction (named project + architecture/bugs/tasks)
        m_proj = re.search(
            r"(?:project(?:\s+named|\s+called)?|working on|building)\s+['\"]?([a-zA-Z0-9_\- ]{3,40})['\"]?",
            msg,
            re.IGNORECASE,
        )
        proj_detected = (m_proj.group(1).strip() if m_proj else project_name or "").strip()
        if proj_detected and proj_detected.lower() not in ("it", "this", "that", "a new", "my previous"):
            if not self.is_excluded(uid, project_name=proj_detected):
                stack_hits = [s for s in ("python", "fastapi", "flask", "django", "react", "typescript", "sqlite", "postgres", "html", "css", "luau", "roblox") if s in low]
                pending = [msg[:180]] if any(w in low for w in ("todo", "next", "need to", "pending", "later")) else None
                bugs = [msg[:180]] if any(w in low for w in ("bug", "error", "broken", "issue")) else None
                done_feat = [msg[:180]] if any(w in low for w in ("completed", "finished", "working", "implemented")) else None
                self.upsert_project(
                    uid,
                    project_name=proj_detected,
                    architecture=", ".join(stack_hits) if stack_hits else "",
                    known_bugs=bugs,
                    completed_features=done_feat,
                    pending_tasks=pending,
                    last_working_state=f"Discussed in {mode} mode: {msg[:140]}",
                )
                actions_taken.append(self.add_memory(
                    uid,
                    f"Project '{proj_detected}': {msg[:220]}",
                    layer="project", category="project_state", title=f"Project: {proj_detected}",
                    source_type="project_tracking", conversation_id=conversation_id, project_name=proj_detected,
                    confidence=0.88,
                ))

        # 7. Episodic milestone if significant bug resolved or task completed
        if any(w in low for w in ("it worked", "that fixed it", "bug is fixed", "problem solved", "chal gaya")):
            actions_taken.append(self.add_memory(
                uid, f"Resolved task/fix verified by user: {msg[:200]}", layer="episodic", category="troubleshooting",
                source_type="outcome", conversation_id=conversation_id, project_name=proj_detected, confidence=0.86,
            ))

        return {"status": "processed", "actions": len(actions_taken)}

    # ─── Consent-Gated Incremental Historical Conversation Indexing ───

    def enqueue_historical_index(self, user_id: int, max_convs: int = 40) -> None:
        uid = int(user_id)
        try:
            self._bg_queue.put_nowait({"kind": "history_index", "user_id": uid, "max_convs": max_convs})
        except queue.Full:
            pass

    def index_historical_conversations(self, user_id: int, max_convs: int = 40) -> Dict[str, Any]:
        return self._run_historical_index(int(user_id), max_convs=max_convs)

    def _run_historical_index(self, user_id: int, max_convs: int = 40) -> Dict[str, Any]:
        uid = int(user_id)
        settings = self.get_user_settings(uid)
        if not settings.get("historical_consent", False):
            return {"status": "consent_required", "message": "User consent is required before indexing historical conversations."}
        if not settings.get("learning_enabled", True):
            return {"status": "paused", "message": "Automatic learning is currently paused."}

        self._indexing_active[uid] = True
        self._bump_diag(uid, indexing_status="indexing")
        excluded_convs = set(settings.get("excluded_conversations") or [])
        indexed_count = 0
        memories_added = 0

        try:
            with self._db_lock:
                with self._get_connection() as conn:
                    convs = conn.execute(
                        "SELECT id, title, updated_at FROM conversations WHERE user_id = ? AND deleted_at IS NULL ORDER BY updated_at DESC LIMIT ?",
                        (uid, max_convs),
                    ).fetchall()
                    conv_msgs_map: Dict[str, tuple] = {}
                    for cv in convs:
                        cid = cv["id"]
                        if cid in excluded_convs:
                            continue
                        msgs = conn.execute(
                            "SELECT role, content, created_at FROM messages WHERE user_id = ? AND conversation_id = ? ORDER BY created_at ASC LIMIT 24",
                            (uid, cid),
                        ).fetchall()
                        if msgs:
                            conv_msgs_map[cid] = (cv["title"] or "Conversation", "normal", msgs)

            for cid, (ctitle, cmode, msgs) in conv_msgs_map.items():
                user_turns = [str(m["content"] or "").strip() for m in msgs if m["role"] == "user" and str(m["content"] or "").strip()]
                if not user_turns:
                    continue
                indexed_count += 1
                # Run continuous turn extractor on user's past turns to harvest preferences/projects cleanly
                for u_txt in user_turns:
                    res = self.learn_from_turn(uid, u_txt, conversation_id=cid, mode=cmode, project_name="")
                    memories_added += int(res.get("actions") or 0)

                # Store compact episodic summary per substantive historical conversation
                joined_preview = " | ".join(u[:110] for u in user_turns[:3])
                if not contains_sensitive_secret(joined_preview)[0] and len(joined_preview) >= 12:
                    ep_res = self.add_memory(
                        uid,
                        f"Conversation '{ctitle}' ({cmode} mode): {joined_preview[:260]}",
                        layer="episodic",
                        category="conversation_history",
                        title=ctitle[:72],
                        source_type="historical_index",
                        source_ref=cid,
                        conversation_id=cid,
                        confidence=0.78,
                    )
                    if ep_res.get("status") == "created":
                        memories_added += 1

            now = _utc_iso()
            with self._db_lock:
                with self._get_connection() as conn:
                    conn.execute(
                        "UPDATE um_user_settings SET last_indexed_at = ? WHERE user_id = ?",
                        (now, uid),
                    )
                    conn.commit()
            self._bump_diag(uid, indexing_status="idle", indexed_conversations=indexed_count)
            self._invalidate_user_cache(uid)
            return {
                "status": "success",
                "indexed_conversations": indexed_count,
                "memories_added": memories_added,
                "last_indexed_at": now,
            }
        except Exception as e:
            self._bump_diag(uid, indexing_status=f"error:{type(e).__name__}", failures_count=1)
            return {"status": "error", "message": str(e)}
        finally:
            self._indexing_active[uid] = False

    # ─── Response Feedback Learning ───

    def record_feedback(
        self,
        user_id: int,
        rating: str,
        conversation_id: str = "",
        message_ref: str = "",
        provider: str = "",
        mode: str = "",
        reason: str = "",
        correction_text: str = "",
    ) -> Dict[str, Any]:
        uid = int(user_id)
        rat = str(rating or "").strip().lower()
        if rat not in FEEDBACK_RATINGS:
            return {"status": "error", "message": f"Invalid rating. Allowed: {', '.join(FEEDBACK_RATINGS)}"}

        fid = f"fb_{uuid.uuid4().hex[:12]}"
        clean_corr = redact_secrets(str(correction_text or "").strip())
        clean_reason = redact_secrets(str(reason or "").strip())
        now = _utc_iso()

        with self._db_lock:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO um_feedback (id, user_id, conversation_id, message_ref, provider, mode, rating, reason, correction_text, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (fid, uid, str(conversation_id or ""), str(message_ref or "")[:80], str(provider or ""), str(mode or ""), rat, clean_reason[:200], clean_corr[:400], now),
                )
                conn.commit()

        # Careful adaptation: distinguish style preferences & explicit corrections from bare negative ratings
        learned = []
        settings = self.get_user_settings(uid)
        if settings.get("learning_enabled", True) and not self.is_excluded(uid, conversation_id=conversation_id):
            if rat == "too_long":
                self._update_style_profile(uid, preferred_length="concise")
                learned.append(self.add_memory(
                    uid, "Feedback preference: Keep responses shorter and more concise.",
                    layer="semantic", category="preference", source_type="feedback",
                    conversation_id=conversation_id, confidence=0.88, pinned=True, slot_key="pref:response_length",
                ))
            elif rat == "too_short":
                self._update_style_profile(uid, preferred_length="detailed")
                learned.append(self.add_memory(
                    uid, "Feedback preference: Provide fuller, more detailed explanations.",
                    layer="semantic", category="preference", source_type="feedback",
                    conversation_id=conversation_id, confidence=0.88, pinned=True, slot_key="pref:response_length",
                ))
            elif rat == "wrong_tone":
                learned.append(self.add_memory(
                    uid, f"Tone feedback ({mode}): {clean_reason or 'Adjust tone to match the active mode respectfully.'}",
                    layer="semantic", category="preference", source_type="feedback",
                    conversation_id=conversation_id, confidence=0.82,
                ))
            elif rat == "wrong_coding_approach" and (clean_corr or clean_reason):
                learned.append(self.add_memory(
                    uid, f"Coding approach feedback: {(clean_corr or clean_reason)[:240]}",
                    layer="procedural", category="coding_style", source_type="feedback",
                    conversation_id=conversation_id, confidence=0.90, pinned=True,
                ))
            elif rat == "incorrect" and clean_corr:
                learned.append(self.add_memory(
                    uid, f"User correction from feedback: {clean_corr[:260]}",
                    layer="semantic", category="rule", source_type="feedback_correction",
                    conversation_id=conversation_id, confidence=0.95, pinned=True,
                ))
            # Note: bare 'not_helpful' or 'incorrect' without correction_text is logged in um_feedback ONLY,
            # NOT turned into a fabricated factual memory!

        self._invalidate_user_cache(uid)
        return {"status": "success", "id": fid, "rating": rat, "learned_updates": len(learned)}

    # ─── Legacy Creator Migration (One-Time Non-Destructive Copy Into Creator User Namespace) ───

    def migrate_legacy_creator_if_needed(self, creator_user_id: int) -> Dict[str, Any]:
        uid = int(creator_user_id)
        settings = self.get_user_settings(uid)
        if settings.get("legacy_migrated"):
            return {"status": "already_migrated"}

        migrated_items = 0
        mem_path = get_memory_path()
        if os.path.exists(mem_path):
            try:
                with open(mem_path, "r", encoding="utf-8") as f:
                    legacy = json.load(f) or {}
                cat_map = {
                    "rules_and_corrections": ("semantic", "rule", 0.92, True),
                    "speech_patterns": ("semantic", "speech_pattern", 0.85, False),
                    "user_preferences": ("semantic", "preference", 0.90, True),
                    "coding_style": ("procedural", "coding_style", 0.92, True),
                    "conquered_bugs": ("episodic", "troubleshooting", 0.85, False),
                    "project_knowledge": ("project", "project_state", 0.88, False),
                    "architectural_principles": ("procedural", "architecture", 0.90, True),
                    "learned_facts": ("semantic", "fact", 0.80, False),
                }
                for key, (lay, cat, conf, pin) in cat_map.items():
                    for item in legacy.get(key) or []:
                        txt = item.get("content", "") if isinstance(item, dict) else str(item)
                        if txt:
                            r = self.add_memory(
                                uid, txt, layer=lay, category=cat,
                                source_type="legacy_migration", confidence=conf, pinned=pin,
                                bypass_learning_pause=True,
                            )
                            if r.get("status") == "created":
                                migrated_items += 1
            except Exception:
                pass

        # Also copy legacy unscoped project_memory rows ONLY for Creator (their own prior local desktop projects)
        try:
            with self._db_lock:
                with self._get_connection() as conn:
                    has_pm = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='project_memory'").fetchone()
                    if has_pm:
                        prows = conn.execute("SELECT * FROM project_memory").fetchall()
                        for pr in prows:
                            def _jl(s):
                                try:
                                    return json.loads(s or "[]")
                                except Exception:
                                    return []
                            self.upsert_project(
                                uid,
                                project_name=pr["project_name"],
                                project_dir=pr["project_dir"],
                                architecture=f"{pr['tech_stack'] or ''}: {pr['requirements'] or ''}".strip(": "),
                                completed_features=_jl(pr["implemented_features"]),
                                pending_tasks=_jl(pr["pending_tasks"]),
                                known_bugs=_jl(pr["known_errors"]),
                                last_working_state=f"Build: {pr['last_build_status'] or 'unknown'} | Tests: {pr['last_test_results'] or ''}",
                            )
                conn.execute("UPDATE um_user_settings SET legacy_migrated = 1 WHERE user_id = ?", (uid,))
                conn.commit()
        except Exception:
            with self._db_lock:
                with self._get_connection() as conn:
                    conn.execute("UPDATE um_user_settings SET legacy_migrated = 1 WHERE user_id = ?", (uid,))
                    conn.commit()

        return {"status": "migrated", "items": migrated_items}
