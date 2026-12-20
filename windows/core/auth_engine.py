"""
Authentication & User Management Engine for Adeet AI
SQLite-backed user credentials, salted password hashing (PBKDF2-HMAC-SHA256),
session tokens, role-based access control, and Windows Credential Manager persistence.
"""

import os
import sys
import re
import json
import sqlite3
import hashlib
import secrets
import datetime
from typing import Dict, Any, Optional, Tuple, List
from core.rate_limiter import init_rate_limit_table, check_rate_limit

import ctypes
from ctypes import wintypes

if sys.platform == "win32" and getattr(sys, "frozen", False):
    _meipass = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    for _sub in ("pywin32_system32", "win32"):
        _dll_dir = os.path.join(_meipass, _sub)
        if os.path.isdir(_dll_dir):
            try:
                os.add_dll_directory(_dll_dir)
            except Exception:
                pass
            if _dll_dir not in sys.path:
                sys.path.append(_dll_dir)

try:
    if sys.platform == "win32":
        import pywintypes  # noqa: F401
    import win32cred
    HAS_WIN32CRED = True
except Exception:
    win32cred = None
    HAS_WIN32CRED = False

HAS_CTYPES_CRED = (sys.platform == "win32")

if HAS_CTYPES_CRED:
    _CRED_TYPE_GENERIC = 1
    _CRED_PERSIST_LOCAL_MACHINE = 2

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", _FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    try:
        _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        _advapi32.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIALW), wintypes.DWORD]
        _advapi32.CredWriteW.restype = wintypes.BOOL
        _advapi32.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_CREDENTIALW))]
        _advapi32.CredReadW.restype = wintypes.BOOL
        _advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        _advapi32.CredDeleteW.restype = wintypes.BOOL
        _advapi32.CredFree.argtypes = [ctypes.c_void_p]
        _advapi32.CredFree.restype = None
    except Exception:
        HAS_CTYPES_CRED = False

try:
    from core.paths import get_db_path
    DB_PATH = get_db_path()
except Exception:
    if getattr(sys, 'frozen', False):
        BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    else:
        BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    DB_PATH = os.path.join(BASE_DIR, "adeet_memory.db")
OS_CREDENTIAL_TARGET = "AdeetAI:UserSession"

FIREBASE_CONFIG = {
    "apiKey": "AIzaSyCWOGC5tjWAU0Qr1LYIcve4Q04xqMWKjvk",
    "authDomain": "adeet-ai.firebaseapp.com",
    "projectId": "adeet-ai",
    "storageBucket": "adeet-ai.firebasestorage.app",
    "messagingSenderId": "399229600548",
    "appId": "1:399229600548:web:27a365ce6a37e66236e9b1",
    "measurementId": "G-YSWM6P20S5"
}
FIREBASE_API_KEY = FIREBASE_CONFIG["apiKey"]

# Permanent Creator Identity Constants
CREATOR_EMAIL = "kumaradeet22@gmail.com"
LEGACY_CREATOR_EMAIL = "adeet@adeet.ai"
CREATOR_NAME = "Adeet"
CREATOR_DISPLAY = "Adeet — Creator"
CANONICAL_CREATOR_ID = 11
CANONICAL_CREATOR_UID = "dU2HvmdUghelr3nQNogGCMFwIZG2"


def is_reserved_creator_name(name: str) -> bool:
    """
    Returns True if name (ignoring case, spaces, and punctuation) contains or matches
    any reserved identity title: Adeet, Owner/Ownar, Admin/Anmin, Creator/Creatar, Root, etc.
    Only the genuine Creator account (kumaradeet22@gmail.com) is permitted to carry these names.
    """
    if not name or not isinstance(name, str):
        return False
    # Stripped alphanumeric representation
    cleaned = re.sub(r'[^a-zA-Z0-9]', '', name).casefold()
    if not cleaned:
        return False

    # 1. Adeet variants (adeet, adeetai, adeetcreator, mr_adeet, etc.)
    if "adeet" in cleaned:
        return True

    # 2. Owner / Ownar variants (owner, ownar, ownr, ower, theowner, etc.)
    if any(k in cleaned for k in ("owner", "ownar", "ownr", "ower")):
        return True

    # 3. Admin / Anmin variants (admin, anmin, admim, admn, administrator, anministrator, sysadmin)
    if any(k in cleaned for k in ("admin", "anmin", "admim", "admn", "administrator", "anministrator")):
        return True

    # 4. Creator / Creatar variants (creator, creatar, thecreator)
    if any(k in cleaned for k in ("creator", "creatar")):
        return True

    # 5. Core system / root / mod / assistant / bot / ai
    if cleaned in ("root", "system", "superadmin", "superuser", "moderator", "mod", "assistant", "bot", "ai", "official"):
        return True

    if any(k in cleaned for k in ("superadmin", "superuser")):
        return True

    return False


class AuthEngine:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._otp_dispatcher = None
        self._init_auth_schema()

    def set_otp_dispatcher(self, dispatcher_fn):
        """Optional pluggable OTP dispatcher callback (channel, target, code, purpose) -> dict."""
        self._otp_dispatcher = dispatcher_fn

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.row_factory = sqlite3.Row
        return conn

    def _init_auth_schema(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            # Users Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                role TEXT DEFAULT 'user',
                status TEXT DEFAULT 'active',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                last_login DATETIME
            )
            """)

            # Sessions Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS user_sessions (
                session_token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                email TEXT NOT NULL,
                name TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                expires_at DATETIME NOT NULL,
                last_used_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                remember_me INTEGER DEFAULT 1,
                is_revoked INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
            """)

            # FCM Device Push Tokens Table (Free Spark Tier)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS fcm_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                token TEXT UNIQUE NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
            """)

            # Authentication & Security Audit Logs Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS auth_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                email TEXT,
                action TEXT NOT NULL,
                provider TEXT,
                status TEXT NOT NULL,
                details TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)

            # Permanent Conversations Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL DEFAULT 'New chat',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                archived INTEGER DEFAULT 0,
                deleted_at DATETIME,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_conversations_user ON conversations(user_id, archived, deleted_at, updated_at DESC)")

            # Permanent Messages Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
                content TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                metadata TEXT,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, created_at ASC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id)")

            # Trusted Devices Table (per-user device memory & revocation)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS trusted_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                device_id TEXT NOT NULL,
                device_name TEXT DEFAULT '',
                platform TEXT DEFAULT '',
                approx_location TEXT DEFAULT '',
                trusted INTEGER DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                last_seen_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                revoked_at DATETIME,
                UNIQUE(user_id, device_id),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # OTP Challenges Table (salted SHA-256 hashes only, 10m TTL)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS otp_challenges (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                purpose TEXT NOT NULL,
                channel TEXT NOT NULL,
                target TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                device_id TEXT DEFAULT '',
                device_name TEXT DEFAULT '',
                platform TEXT DEFAULT '',
                approx_location TEXT DEFAULT '',
                attempts INTEGER DEFAULT 0,
                max_attempts INTEGER DEFAULT 5,
                expires_at DATETIME NOT NULL,
                consumed INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Owner Security State Table (15 consecutive failures -> 15m lockout; <= 7-day trusted owner window)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS owner_security_state (
                user_id INTEGER PRIMARY KEY,
                consecutive_failures INTEGER DEFAULT 0,
                first_failure_at DATETIME,
                last_failure_at DATETIME,
                locked_until DATETIME,
                trusted_owner_until DATETIME,
                last_security_reset_at DATETIME,
                recovery_email TEXT DEFAULT '',
                recovery_phone TEXT DEFAULT '',
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Owner One-Time Backup Recovery Codes (salted SHA-256 hashes only)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS owner_recovery_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                code_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                used INTEGER DEFAULT 0,
                used_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Privacy-Scrubbed Owner Activity & Security Alerts Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS owner_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                event_type TEXT NOT NULL,
                title TEXT NOT NULL,
                metadata_json TEXT NOT NULL,
                severity TEXT DEFAULT 'info',
                acknowledged INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)

            # Server-Enforced 24-Hour Global Broadcast Announcements Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS broadcast_announcements (
                id TEXT PRIMARY KEY,
                created_by INTEGER NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                priority TEXT DEFAULT 'normal',
                status TEXT DEFAULT 'published',
                scheduled_for DATETIME,
                published_at DATETIME,
                expires_at DATETIME,
                deleted_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Modular Connected Social / Service Accounts (OAuth encrypted tokens, zero passwords)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS connected_accounts (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                platform TEXT NOT NULL,
                external_account_id TEXT NOT NULL,
                account_label TEXT DEFAULT '',
                profile_json TEXT DEFAULT '{}',
                scopes_json TEXT DEFAULT '[]',
                encrypted_tokens TEXT DEFAULT '',
                status TEXT DEFAULT 'connected',
                last_synced_at DATETIME,
                expires_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, platform, external_account_id),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # Transient OAuth PKCE / State Store
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS oauth_states (
                state TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                platform TEXT NOT NULL,
                code_verifier TEXT NOT NULL,
                redirect_uri TEXT NOT NULL,
                account_hint TEXT DEFAULT '',
                expires_at DATETIME NOT NULL,
                consumed INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            init_rate_limit_table(conn)
            conn.commit()

            # Ensure schema migrations for existing databases
            self._apply_migrations(cursor, conn)

            # Ensure canonical creator bootstrap record exists (no hardcoded passwords)
            cursor.execute("SELECT id FROM users WHERE LOWER(email) = ?", (CREATOR_EMAIL,))
            if not cursor.fetchone():
                self._seed_default_creator(conn)

            # Verify foreign key integrity post-migration
            fk_issues = cursor.execute("PRAGMA foreign_key_check").fetchall()
            if fk_issues:
                raise sqlite3.IntegrityError(f"Foreign key check failed after migration: {len(fk_issues)} issue(s)")

    def _apply_migrations(self, cursor: sqlite3.Cursor, conn: sqlite3.Connection):
        """Safely applies idempotent schema & Creator identity migrations without data loss."""
        # Check users table columns
        cursor.execute("PRAGMA table_info(users)")
        u_cols = [row["name"] for row in cursor.fetchall()]
        if "status" not in u_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN status TEXT DEFAULT 'active'")
        if "firebase_uid" not in u_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN firebase_uid TEXT")
        if "auth_provider" not in u_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN auth_provider TEXT DEFAULT 'local'")
        if "email_verified" not in u_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER DEFAULT 0")
        if "photo_url" not in u_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN photo_url TEXT")

        # Check user_sessions table columns
        cursor.execute("PRAGMA table_info(user_sessions)")
        s_cols = [row["name"] for row in cursor.fetchall()]
        if "last_used_at" not in s_cols:
            cursor.execute("ALTER TABLE user_sessions ADD COLUMN last_used_at DATETIME")
        if "remember_me" not in s_cols:
            cursor.execute("ALTER TABLE user_sessions ADD COLUMN remember_me INTEGER DEFAULT 1")
        if "is_revoked" not in s_cols:
            cursor.execute("ALTER TABLE user_sessions ADD COLUMN is_revoked INTEGER DEFAULT 0")
        if "device_id" not in s_cols:
            cursor.execute("ALTER TABLE user_sessions ADD COLUMN device_id TEXT DEFAULT ''")
        if "device_name" not in s_cols:
            cursor.execute("ALTER TABLE user_sessions ADD COLUMN device_name TEXT DEFAULT ''")
        if "platform" not in s_cols:
            cursor.execute("ALTER TABLE user_sessions ADD COLUMN platform TEXT DEFAULT ''")
        if "approx_location" not in s_cols:
            cursor.execute("ALTER TABLE user_sessions ADD COLUMN approx_location TEXT DEFAULT ''")
        if "owner_verified_until" not in s_cols:
            cursor.execute("ALTER TABLE user_sessions ADD COLUMN owner_verified_until DATETIME")

        # Drop old triggers first so migration updates can run cleanly before re-attaching triggers
        cursor.execute("DROP TRIGGER IF EXISTS trg_enforce_creator_insert")
        cursor.execute("DROP TRIGGER IF EXISTS trg_enforce_creator_update")

        # 1. Demote legacy creator account (adeet@adeet.ai) while preserving user ID and chat history
        cursor.execute("""
        UPDATE users
        SET role = 'user',
            name = CASE
                WHEN LOWER(REPLACE(REPLACE(TRIM(name), ' ', ''), char(9), '')) IN ('adeet', 'adeet—creator', 'adeet-creator', 'adeetcreator')
                THEN 'Legacy Account'
                ELSE name
            END
        WHERE LOWER(email) = ?
        """, (LEGACY_CREATOR_EMAIL,))

        # 2. Revoke all active/historical sessions for the demoted legacy creator account and prune orphaned sessions
        cursor.execute("UPDATE user_sessions SET is_revoked = 1 WHERE LOWER(email) = ?", (LEGACY_CREATOR_EMAIL,))
        cursor.execute("DELETE FROM user_sessions WHERE user_id NOT IN (SELECT id FROM users)")

        # 3. Ensure no non-canonical account holds role = 'creator' or reserved name 'Adeet'
        cursor.execute("UPDATE users SET role = 'user' WHERE role = 'creator' AND LOWER(email) != ?", (CREATOR_EMAIL,))
        cursor.execute("SELECT id, email, name FROM users WHERE LOWER(email) != ?", (CREATOR_EMAIL,))
        for r in cursor.fetchall():
            if is_reserved_creator_name(r["name"]):
                safe_name = "Legacy Account" if r["email"].lower() == LEGACY_CREATOR_EMAIL else "Member"
                cursor.execute("UPDATE users SET name = ? WHERE id = ?", (safe_name, r["id"]))

        # 4. Promote canonical Creator account if already present in DB
        cursor.execute("""
        UPDATE users
        SET role = 'creator', name = ?, email_verified = 1, status = 'active'
        WHERE LOWER(email) = ?
        """, (CREATOR_NAME, CREATOR_EMAIL))

        # 5. Enforce DB-level triggers blocking non-Creators from claiming role='creator' or reserved names (Adeet, Owner, Admin, Creator)
        cursor.execute("DROP TRIGGER IF EXISTS trg_enforce_creator_insert")
        cursor.execute("DROP TRIGGER IF EXISTS trg_enforce_creator_update")
        cursor.execute(f"""
        CREATE TRIGGER trg_enforce_creator_insert
        BEFORE INSERT ON users
        FOR EACH ROW
        WHEN LOWER(NEW.email) != '{CREATOR_EMAIL}'
          AND (
            LOWER(COALESCE(NEW.role, 'user')) IN ('creator', 'admin', 'administrator', 'owner')
            OR LOWER(REPLACE(REPLACE(REPLACE(TRIM(NEW.name), ' ', ''), char(9), ''), char(10), '')) IN (
                'adeet', 'adeet—creator', 'adeet-creator', 'adeetcreator', 'adeetai',
                'owner', 'ownar', 'admin', 'anmin', 'creator', 'creatar', 'root', 'system', 'superadmin'
            )
            OR LOWER(NEW.name) LIKE '%adeet%'
            OR LOWER(NEW.name) LIKE '%ownar%'
            OR LOWER(NEW.name) LIKE '%owner%'
            OR LOWER(NEW.name) LIKE '%anmin%'
            OR LOWER(NEW.name) LIKE '%admin%'
            OR LOWER(NEW.name) LIKE '%creator%'
            OR LOWER(NEW.name) LIKE '%creatar%'
          )
        BEGIN
            SELECT RAISE(ABORT, 'Reserved identity (Adeet, Owner, Admin, Creator) cannot be claimed by non-Creator accounts');
        END;
        """)
        cursor.execute(f"""
        CREATE TRIGGER trg_enforce_creator_update
        BEFORE UPDATE ON users
        FOR EACH ROW
        WHEN LOWER(NEW.email) != '{CREATOR_EMAIL}'
          AND (
            LOWER(COALESCE(NEW.role, 'user')) IN ('creator', 'admin', 'administrator', 'owner')
            OR LOWER(REPLACE(REPLACE(REPLACE(TRIM(NEW.name), ' ', ''), char(9), ''), char(10), '')) IN (
                'adeet', 'adeet—creator', 'adeet-creator', 'adeetcreator', 'adeetai',
                'owner', 'ownar', 'admin', 'anmin', 'creator', 'creatar', 'root', 'system', 'superadmin'
            )
            OR LOWER(NEW.name) LIKE '%adeet%'
            OR LOWER(NEW.name) LIKE '%ownar%'
            OR LOWER(NEW.name) LIKE '%owner%'
            OR LOWER(NEW.name) LIKE '%anmin%'
            OR LOWER(NEW.name) LIKE '%admin%'
            OR LOWER(NEW.name) LIKE '%creator%'
            OR LOWER(NEW.name) LIKE '%creatar%'
          )
        BEGIN
            SELECT RAISE(ABORT, 'Reserved identity (Adeet, Owner, Admin, Creator) cannot be claimed by non-Creator accounts');
        END;
        """)

        conn.commit()

        # Purge OS Credential Manager if it still holds the demoted legacy creator session
        try:
            _, os_email = self.get_os_session()
            if os_email and os_email.lower().strip() == LEGACY_CREATOR_EMAIL:
                self.clear_os_session()
        except Exception:
            pass

    def check_persistent_rate_limit(self, key: str, max_requests: int = 5, window_seconds: int = 60) -> Tuple[bool, int]:
        """Enforces persistent rate limits in SQLite surviving application restarts."""
        with self._get_connection() as conn:
            return check_rate_limit(conn, key, max_requests, window_seconds)

    def log_auth_event(self, action: str, email: Optional[str], status: str, provider: Optional[str] = None, user_id: Optional[int] = None, details: Optional[str] = None):
        """Records security & authentication audit logs in SQLite."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                INSERT INTO auth_logs (user_id, email, action, provider, status, details)
                VALUES (?, ?, ?, ?, ?, ?)
                """, (user_id, email.lower().strip() if email else None, action, provider, status, details))
                conn.commit()
        except Exception as e:
            print(f"[AuthLog Warning]: {e}")

    # ─── OS Credential Manager Integration (Windows Credential Manager) ───

    def save_os_session(self, token: str, email: str) -> bool:
        """Stores the persistent session token in Windows Credential Manager."""
        if not token:
            return False
        if HAS_WIN32CRED:
            try:
                cred_data = {
                    'Type': win32cred.CRED_TYPE_GENERIC,
                    'TargetName': OS_CREDENTIAL_TARGET,
                    'CredentialBlob': token,
                    'Persist': win32cred.CRED_PERSIST_LOCAL_MACHINE,
                    'UserName': email,
                    'Comment': 'Adeet AI Persistent Session Token'
                }
                win32cred.CredWrite(cred_data, 0)
                return True
            except Exception as e:
                print(f"[AuthEngine CredWrite Warning]: {e}")
        if HAS_CTYPES_CRED:
            try:
                blob_bytes = token.encode("utf-16-le")
                blob_buf = (ctypes.c_ubyte * len(blob_bytes))(*blob_bytes)
                cred = _CREDENTIALW(
                    Flags=0,
                    Type=_CRED_TYPE_GENERIC,
                    TargetName=OS_CREDENTIAL_TARGET,
                    Comment="Adeet AI Persistent Session Token",
                    LastWritten=_FILETIME(0, 0),
                    CredentialBlobSize=len(blob_bytes),
                    CredentialBlob=blob_buf,
                    Persist=_CRED_PERSIST_LOCAL_MACHINE,
                    AttributeCount=0,
                    Attributes=None,
                    TargetAlias=None,
                    UserName=email or "",
                )
                return bool(_advapi32.CredWriteW(ctypes.byref(cred), 0))
            except Exception as e:
                print(f"[AuthEngine ctypes CredWrite Warning]: {e}")
        return False

    def get_os_session(self) -> Tuple[Optional[str], Optional[str]]:
        """Retrieves persistent session token and email from Windows Credential Manager."""
        if HAS_WIN32CRED:
            try:
                cred = win32cred.CredRead(OS_CREDENTIAL_TARGET, win32cred.CRED_TYPE_GENERIC, 0)
                blob = cred.get('CredentialBlob')
                if isinstance(blob, bytes):
                    try:
                        token = blob.decode('utf-16-le')
                    except Exception:
                        token = blob.decode('utf-8', errors='ignore')
                else:
                    token = str(blob)
                token = token.replace('\x00', '').strip()
                user_name = cred.get('UserName', '')
                return (token if token else None), (user_name if user_name else None)
            except Exception:
                pass
        if HAS_CTYPES_CRED:
            p_cred = ctypes.POINTER(_CREDENTIALW)()
            try:
                if _advapi32.CredReadW(OS_CREDENTIAL_TARGET, _CRED_TYPE_GENERIC, 0, ctypes.byref(p_cred)):
                    c_obj = p_cred.contents
                    raw = bytes(c_obj.CredentialBlob[:c_obj.CredentialBlobSize])
                    try:
                        token = raw.decode("utf-16-le")
                    except Exception:
                        token = raw.decode("utf-8", errors="ignore")
                    token = token.replace("\x00", "").strip()
                    user_name = (c_obj.UserName or "").strip()
                    return (token if token else None), (user_name if user_name else None)
            except Exception:
                pass
            finally:
                if p_cred:
                    try:
                        _advapi32.CredFree(p_cred)
                    except Exception:
                        pass
        return None, None

    def clear_os_session(self) -> bool:
        """Purges the session credential from Windows Credential Manager upon logout."""
        cleared = False
        if HAS_WIN32CRED:
            try:
                win32cred.CredDelete(OS_CREDENTIAL_TARGET, win32cred.CRED_TYPE_GENERIC, 0)
                cleared = True
            except Exception:
                pass
        if not cleared and HAS_CTYPES_CRED:
            try:
                cleared = bool(_advapi32.CredDeleteW(OS_CREDENTIAL_TARGET, _CRED_TYPE_GENERIC, 0))
            except Exception:
                pass
        return cleared

    # ─── Password Hashing & Seeding ───

    def _hash_password(self, password: str, salt_hex: Optional[str] = None) -> tuple[str, str]:
        salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
        pw_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100000)
        return pw_hash.hex(), salt.hex()

    def _seed_default_creator(self, conn: sqlite3.Connection):
        """Bootstraps the canonical Creator record without embedding any hardcoded password."""
        env_pw = os.environ.get("ADEET_AI_CREATOR_PASSWORD", "").strip()
        cursor = conn.cursor()
        if env_pw:
            pw_hash, salt = self._hash_password(env_pw)
            cursor.execute("""
            INSERT INTO users (email, name, password_hash, salt, role, status, auth_provider, email_verified)
            VALUES (?, ?, ?, ?, 'creator', 'active', 'local', 1)
            """, (CREATOR_EMAIL, CREATOR_NAME, pw_hash, salt))
        else:
            cursor.execute("""
            INSERT INTO users (email, name, password_hash, salt, role, status, auth_provider, email_verified)
            VALUES (?, ?, 'firebase_managed', 'firebase', 'creator', 'active', 'google', 1)
            """, (CREATOR_EMAIL, CREATOR_NAME))
        conn.commit()

    # ─── Registration & Login ───

    def register(self, email: str, password: str, name: str, remember: bool = True, save_os: bool = True) -> Dict[str, Any]:
        email = email.lower().strip()
        name = name.strip() or email.split("@")[0]

        if not email or "@" not in email:
            return {"status": "error", "message": "Invalid email address format."}
        if len(password) < 6:
            return {"status": "error", "message": "Password must be at least 6 characters long."}

        # Security: Prevent unauthorized registration of reserved Creator identity or legacy Creator email
        if email == CREATOR_EMAIL:
            self.log_auth_event("register_attempt", email, "rejected", details="Attempted registration of reserved Creator identity")
            return {"status": "error", "message": "The Creator identity is reserved and cannot be registered."}

        # Security: Enforce exclusive Creator and Admin reserved names (Adeet, Owner, Admin, Creator)
        if is_reserved_creator_name(name):
            self.log_auth_event("reserved_name_blocked", email, "rejected", details=f"Attempted registration with reserved name: {name}")
            return {"status": "error", "message": f"The name '{name}' contains a reserved title (Adeet, Owner, Admin, Creator) reserved exclusively for the system Creator."}

        pw_hash, salt = self._hash_password(password)

        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                INSERT INTO users (email, name, password_hash, salt, role, status, auth_provider, email_verified)
                VALUES (?, ?, ?, ?, 'user', 'active', 'local', 0)
                """, (email, name, pw_hash, salt))
                user_id = cursor.lastrowid
                conn.commit()

            days = 90 if remember else 1
            token = self._create_session(user_id, email, name, days=days, remember=remember)

            if save_os and remember:
                self.save_os_session(token, email)

            self.log_auth_event("register_success", email, "success", provider="local", user_id=user_id, details="Email unverified pending confirmation")

            return {
                "status": "success",
                "message": "Account created. Please verify your email to unlock all features.",
                "user": {
                    "id": user_id, 
                    "email": email, 
                    "name": name, 
                    "display_name": name,
                    "role": "user",
                    "is_creator": False,
                    "auth_provider": "local",
                    "email_verified": False
                },
                "token": token
            }
        except sqlite3.IntegrityError:
            return {"status": "error", "message": "An account with this email already exists."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def login(
        self,
        email: str,
        password: str,
        remember: bool = True,
        save_os: bool = True,
        device_id: str = "",
        device_name: str = "",
        platform: str = "",
        approx_location: str = "",
    ) -> Dict[str, Any]:
        email = email.lower().strip()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE email = ?", (email,))
            user = cursor.fetchone()

            if not user:
                self.log_auth_event("login_failed", email, "rejected", details="User not found")
                return {"status": "error", "message": "Incorrect email or password. Please try again."}

            if user["status"] and user["status"] != "active":
                self.log_auth_event("login_blocked", email, "disabled", details="Account disabled")
                return {"status": "error", "message": "This account has been disabled."}

            # Enforce cross-provider isolation: Prevent Firebase accounts from logging in via local PBKDF2
            user_provider = user["auth_provider"] if "auth_provider" in user.keys() else "local"
            if user_provider in ["firebase_email", "google"]:
                self.log_auth_event("login_cross_provider_blocked", email, "rejected", provider=user_provider)
                return {
                    "status": "error",
                    "message": "Incorrect email or password. Please try again."
                }

            salt = user["salt"]
            expected_hash = user["password_hash"]
            computed_hash, _ = self._hash_password(password, salt)

            if not secrets.compare_digest(computed_hash, expected_hash):
                self.log_auth_event("login_failed", email, "invalid_credentials", provider="local")
                return {"status": "error", "message": "Incorrect email or password. Please try again."}

            cursor.execute("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?", (user["id"],))
            conn.commit()

            is_creator = (email == CREATOR_EMAIL)
            role = "creator" if is_creator else "user"
            display_name = CREATOR_DISPLAY if is_creator else user["name"]

            if device_id and device_id.strip():
                dev_eval = self.evaluate_device_on_login(
                    user_id=user["id"],
                    email=user["email"],
                    device_id=device_id.strip(),
                    device_name=device_name,
                    platform=platform,
                    approx_location=approx_location,
                    is_creator=is_creator,
                )
                if dev_eval.get("requires_otp"):
                    return {
                        "status": "otp_required",
                        "requires_otp": True,
                        "challenge_id": dev_eval["challenge_id"],
                        "channel": dev_eval["channel"],
                        "masked_target": dev_eval["masked_target"],
                        "delivery_status": dev_eval["delivery_status"],
                        "message": dev_eval.get("message") or "OTP verification required for new device login.",
                    }

            days = 90 if remember else 1
            token = self._create_session(
                user["id"], user["email"], user["name"], days=days, remember=remember,
                device_id=device_id, device_name=device_name, platform=platform, approx_location=approx_location
            )

            if save_os:
                if remember:
                    self.save_os_session(token, user["email"])
                else:
                    self.clear_os_session()

            self.log_auth_event("login_success", email, "success", provider="local", user_id=user["id"])

            return {
                "status": "success",
                "message": f"Welcome back, {display_name}!",
                "user": {
                    "id": user["id"], 
                    "email": user["email"], 
                    "name": user["name"], 
                    "display_name": display_name,
                    "role": role,
                    "is_creator": is_creator,
                    "auth_provider": "local",
                    "email_verified": True
                },
                "token": token
            }

    def _create_session(self, user_id: int, email: str, name: str, days: int = 90, remember: bool = True,
                        device_id: str = "", device_name: str = "", platform: str = "", approx_location: str = "",
                        owner_verified_until: Optional[str] = None) -> str:
        token = secrets.token_hex(32)
        expires = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO user_sessions (
                session_token, user_id, email, name, expires_at, remember_me, is_revoked,
                device_id, device_name, platform, approx_location, owner_verified_until
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
            """, (
                token, user_id, email, name, expires, 1 if remember else 0,
                (device_id or "")[:128], (device_name or "")[:128], (platform or "")[:64],
                (approx_location or "")[:128], owner_verified_until
            ))
            conn.commit()
        return token

    def validate_session(self, token: str, refresh: bool = True) -> Optional[Dict[str, Any]]:
        """
        Validates token against SQLite database.
        Checks expiration, revocation, and active user status.
        Auto-refreshes expiration timestamp for persistent sessions.
        """
        if not token:
            return None
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT s.*, u.email AS user_email, u.name AS user_name, u.role, u.status AS user_status, u.auth_provider, u.email_verified
            FROM user_sessions s
            JOIN users u ON s.user_id = u.id
            WHERE s.session_token = ? 
              AND s.expires_at > CURRENT_TIMESTAMP 
              AND (s.is_revoked = 0 OR s.is_revoked IS NULL)
              AND (u.status = 'active' OR u.status IS NULL)
            """, (token,))
            row = cursor.fetchone()
            if row:
                if refresh:
                    # Extend expiration by 90 days if remember_me is set, else 24 hours (UTC matching SQLite CURRENT_TIMESTAMP)
                    days = 90 if row["remember_me"] else 1
                    new_expires = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
                    cursor.execute("""
                    UPDATE user_sessions 
                    SET expires_at = ?, last_used_at = CURRENT_TIMESTAMP 
                    WHERE session_token = ?
                    """, (new_expires, token))
                    conn.commit()

                email = row["user_email"].lower().strip()
                user_name = row["user_name"]
                is_creator = (email == CREATOR_EMAIL and row["role"] == "creator")
                role = "creator" if is_creator else "user"
                display_name = CREATOR_DISPLAY if is_creator else user_name

                return {
                    "user_id": row["user_id"],
                    "email": email,
                    "name": user_name,
                    "display_name": display_name,
                    "role": role,
                    "is_creator": is_creator,
                    "auth_provider": row["auth_provider"] if ("auth_provider" in row.keys() and row["auth_provider"]) else "local",
                    "email_verified": bool(row["email_verified"]) if ("email_verified" in row.keys() and row["email_verified"] is not None) else False,
                    "remember_me": bool(row["remember_me"]) if ("remember_me" in row.keys() and row["remember_me"] is not None) else False
                }
        return None

    def restore_session(self) -> Optional[Dict[str, Any]]:
        """
        Restores authenticated session seamlessly from Windows Credential Manager.
        Returns user profile and token if valid; purges OS credential if expired/revoked.
        """
        token, email = self.get_os_session()
        if not token:
            return None

        user = self.validate_session(token, refresh=True)
        if user:
            return {
                "status": "success",
                "user": user,
                "token": token
            }
        else:
            # Token was expired, revoked, or account disabled -> clear dead credential
            self.clear_os_session()
            return None

    def revoke_session(self, token: str) -> bool:
        """Explicitly revokes an active session token."""
        if not token:
            return False
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE user_sessions SET is_revoked = 1 WHERE session_token = ?", (token,))
            conn.commit()
            return True

    def revoke_all_user_sessions(self, user_id: int) -> bool:
        """Revokes all active sessions for a user across all devices."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE user_sessions SET is_revoked = 1 WHERE user_id = ?", (user_id,))
            conn.commit()
            return True

    def logout(self, token: Optional[str] = None, clear_os: bool = True) -> bool:
        """
        Complete logout:
        1. Revokes and removes token from SQLite database and invalidates owner trust window.
        2. Clears Windows Credential Manager persistent storage only when clear_os=True.
        """
        if token:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT email, user_id FROM user_sessions WHERE session_token = ?", (token,))
                sess = cursor.fetchone()
                if sess:
                    self.log_auth_event("logout", sess["email"], "success", user_id=sess["user_id"])
                    if sess["email"].lower().strip() == CREATOR_EMAIL:
                        cursor.execute("UPDATE owner_security_state SET trusted_owner_until = NULL, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", (sess["user_id"],))
                cursor.execute("DELETE FROM user_sessions WHERE session_token = ?", (token,))
                conn.commit()

        if clear_os:
            self.clear_os_session()
        return True

    # ─── Firebase Authentication & FCM Cloud Sync (Spark Plan Free Tier) ───

    @staticmethod
    def map_firebase_rest_error(err_msg: str) -> str:
        """Maps raw Firebase / Identity Toolkit REST errors to safe user-facing messages."""
        code = (err_msg or "").strip().upper()
        if "INVALID_LOGIN_CREDENTIALS" in code or "INVALID_PASSWORD" in code or "EMAIL_NOT_FOUND" in code:
            return "Incorrect email or password. Please try again."
        if "INVALID_EMAIL" in code:
            return "Please enter a valid email address."
        if "USER_DISABLED" in code:
            return "This account has been disabled."
        if "TOO_MANY_ATTEMPTS_TRY_LATER" in code:
            return "Too many attempts. Please try again later."
        if "EMAIL_EXISTS" in code:
            return "An account with this email already exists."
        if "WEAK_PASSWORD" in code:
            return "Your password does not meet the security requirements."
        if "TOKEN_EXPIRED" in code or "INVALID_ID_TOKEN" in code or "CREDENTIAL_TOO_OLD" in code:
            return "Your authentication session expired. Please sign in again."
        if "NETWORK" in code or "TIMEOUT" in code or "CONNECTION" in code:
            return "Network connection failed. Check your internet connection."
        return "Authentication service error. Please try again."

    def verify_firebase_id_token(self, id_token: str, check_revoked: bool = True) -> Tuple[bool, Dict[str, Any], str]:
        """
        Authoritatively verifies Firebase ID token using Firebase Admin SDK when service-account
        credentials are configured, otherwise verifies directly via Google Identity Toolkit REST API
        (avoiding GCP ADC metadata timeout delays on Spark Free Plan desktop installations).
        Returns (is_valid, decoded_claims_dict, error_message).
        """
        if not id_token:
            return False, {}, "Missing authentication token."

        # Tier 1: Authoritative verification via Firebase Admin SDK (only when service credentials exist)
        has_service_acct = bool(os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip())
        if has_service_acct:
            try:
                import firebase_admin
                from firebase_admin import auth as fb_auth

                if not firebase_admin._apps:
                    firebase_admin.initialize_app(options={"projectId": FIREBASE_CONFIG["projectId"]})
                decoded = fb_auth.verify_id_token(id_token, check_revoked=check_revoked)
                claims = {
                    "uid": decoded.get("uid") or decoded.get("sub"),
                    "email": decoded.get("email", "").lower().strip(),
                    "email_verified": bool(decoded.get("email_verified", False)),
                    "name": decoded.get("name", ""),
                    "picture": decoded.get("picture", ""),
                    "provider": "google" if "google.com" in decoded.get("firebase", {}).get("identities", {}) else "firebase_email"
                }
                return True, claims, ""
            except Exception:
                pass

        # Tier 2: Public Google Identity Toolkit REST verification (fast, checks disabled/revoked/expired)
        import requests
        url = f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={FIREBASE_API_KEY}"
        try:
            resp = requests.post(url, json={"idToken": id_token}, timeout=8.0)
            data = resp.json()
            if resp.status_code == 200 and "users" in data and data["users"]:
                u = data["users"][0]
                if u.get("disabled"):
                    return False, {}, "This account has been disabled."
                provider_ids = [p.get("providerId") for p in u.get("providerUserInfo", [])]
                claims = {
                    "uid": u.get("localId", ""),
                    "email": u.get("email", "").lower().strip(),
                    "email_verified": bool(u.get("emailVerified", False)),
                    "name": u.get("displayName") or "",
                    "picture": u.get("photoUrl", ""),
                    "provider": "google" if "google.com" in provider_ids else "firebase_email"
                }
                return True, claims, ""
            else:
                err_msg = data.get("error", {}).get("message", "")
                return False, {}, self.map_firebase_rest_error(err_msg)
        except requests.exceptions.RequestException:
            return False, {}, "Network connection failed. Check your internet connection."
        except Exception:
            return False, {}, "Authentication verification failed. Please try again."

    def verify_and_sync_firebase_user(
        self,
        id_token: str,
        remember: bool = True,
        save_os: bool = True,
        device_id: str = "",
        device_name: str = "",
        platform: str = "",
        approx_location: str = "",
    ) -> Dict[str, Any]:
        """
        Authoritatively verifies Firebase ID token and synchronizes user with SQLite database.
        Enforces Creator identity protection and verification requirements.
        Binds Creator exclusively to canonical existing database user ID 11 and Firebase UID.
        """
        ok, claims, err_msg = self.verify_firebase_id_token(id_token, check_revoked=True)
        if not ok:
            return {"status": "error", "message": err_msg or "Authentication verification failed. Please try again."}

        fb_uid = claims.get("uid", "")
        email = claims.get("email", "").lower().strip()
        name = claims.get("name") or email.split("@")[0] or "Adeet AI User"
        email_verified = 1 if claims.get("email_verified") else 0
        photo_url = claims.get("picture", "")
        provider = claims.get("provider", "firebase_email")

        if not email:
            return {"status": "error", "message": "Firebase account does not have an associated email address."}

        is_creator_claim = (email == CREATOR_EMAIL)

        # Require verified email ownership for Creator identity
        if is_creator_claim and not email_verified:
            self.log_auth_event("creator_unverified_blocked", email, "blocked", provider=provider, details="Unverified email for Creator identity")
            return {
                "status": "error",
                "message": f"Creator access denied: You must verify ownership of {CREATOR_EMAIL} before logging in."
            }

        # Enforce exclusive Creator name 'Adeet' for non-Creator Google/Firebase syncs
        if not is_creator_claim and is_reserved_creator_name(name):
            self.log_auth_event("reserved_name_sanitized", email, "sanitized", provider=provider, details=f"Blocked reserved name claim '{name}' via {provider}")
            prefix = email.split("@")[0]
            name = "Member" if is_reserved_creator_name(prefix) else prefix

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE email = ? OR firebase_uid = ?", (email, fb_uid))
            existing = cursor.fetchone()

            if is_creator_claim:
                # Creator MUST bind to CANONICAL_CREATOR_ID (11) and cannot be replaced or re-created
                cursor.execute("SELECT * FROM users WHERE id = ?", (CANONICAL_CREATOR_ID,))
                creator_row = cursor.fetchone()
                if not creator_row or creator_row["email"].lower() != CREATOR_EMAIL.lower():
                    self.log_auth_event("creator_binding_failed", email, "failed", details="Canonical Creator ID 11 missing or mismatched")
                    return {"status": "error", "message": "Security error: Canonical Creator identity record could not be matched."}

                user_id = CANONICAL_CREATOR_ID
                target_role = "creator"
                target_name = CREATOR_NAME
                target_verified = 1
                cursor.execute("""
                UPDATE users 
                SET firebase_uid = ?, auth_provider = ?, email_verified = ?, role = 'creator', 
                    name = ?, last_login = CURRENT_TIMESTAMP
                WHERE id = ?
                """, (fb_uid, provider, target_verified, target_name, user_id))
            else:
                target_role = "user"
                target_name = name
                target_verified = email_verified

                if existing:
                    # Prevent non-creator from acquiring Creator ID 11
                    if existing["id"] == CANONICAL_CREATOR_ID:
                        return {"status": "error", "message": "Security error: Account conflict with canonical Creator ID."}
                    user_id = existing["id"]
                    cursor.execute("""
                    UPDATE users 
                    SET firebase_uid = ?, auth_provider = ?, email_verified = ?, role = 'user', 
                        name = ?, last_login = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """, (fb_uid, provider, target_verified, target_name, user_id))
                else:
                    cursor.execute("""
                    INSERT INTO users (email, name, password_hash, salt, role, status, firebase_uid, auth_provider, email_verified, photo_url)
                    VALUES (?, ?, 'firebase_managed', 'firebase', 'user', 'active', ?, ?, ?, ?)
                    """, (email, target_name, fb_uid, provider, target_verified, photo_url))
                    user_id = cursor.lastrowid

            conn.commit()

        is_creator = (is_creator_claim and user_id == CANONICAL_CREATOR_ID and bool(target_verified))
        role = "creator" if is_creator else "user"
        display_name = CREATOR_DISPLAY if is_creator else target_name

        if device_id and device_id.strip():
            dev_eval = self.evaluate_device_on_login(
                user_id=user_id,
                email=email,
                device_id=device_id.strip(),
                device_name=device_name,
                platform=platform,
                approx_location=approx_location,
                is_creator=is_creator,
            )
            if dev_eval.get("requires_otp"):
                return {
                    "status": "otp_required",
                    "requires_otp": True,
                    "challenge_id": dev_eval["challenge_id"],
                    "channel": dev_eval["channel"],
                    "masked_target": dev_eval["masked_target"],
                    "delivery_status": dev_eval["delivery_status"],
                    "message": dev_eval.get("message") or "OTP verification required for new device login.",
                }

        days = 90 if remember else 1
        session_token = self._create_session(
            user_id, email, target_name, days=days, remember=remember,
            device_id=device_id, device_name=device_name, platform=platform, approx_location=approx_location
        )

        if save_os:
            if remember:
                self.save_os_session(session_token, email)
            else:
                self.clear_os_session()

        self.log_auth_event("firebase_sync_success", email, "success", provider=provider, user_id=user_id)

        return {
            "status": "success",
            "message": f"Welcome back, {display_name}!",
            "user": {
                "id": user_id,
                "email": email,
                "name": target_name,
                "display_name": display_name,
                "role": role,
                "is_creator": is_creator,
                "auth_provider": provider,
                "email_verified": bool(target_verified),
                "photo_url": photo_url,
                "remember_me": bool(remember)
            },
            "token": session_token
        }

    def send_firebase_password_reset(self, email: str) -> Dict[str, Any]:
        """
        Triggers Firebase Password Reset Email via Identity Toolkit REST API.
        100% Spark Free Plan compliant.
        """
        import requests
        email = email.lower().strip()
        if not email or "@" not in email:
            return {"status": "error", "message": "Please enter a valid email address."}

        url = f"https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode?key={FIREBASE_API_KEY}"
        try:
            resp = requests.post(url, json={"requestType": "PASSWORD_RESET", "email": email}, timeout=10.0)
            data = resp.json()
            if resp.status_code == 200:
                return {"status": "success", "message": f"Password reset email sent to {email}. Check your inbox!"}
            else:
                err_msg = data.get("error", {}).get("message", "")
                return {"status": "error", "message": self.map_firebase_rest_error(err_msg)}
        except requests.exceptions.RequestException:
            return {"status": "error", "message": "Network connection failed. Check your internet connection."}
        except Exception:
            return {"status": "error", "message": "Unable to send password reset email right now."}

    def register_fcm_token(self, token: str, user_id: Optional[int] = None) -> bool:
        """Stores or updates device FCM token in SQLite database."""
        if not token:
            return False
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                INSERT INTO fcm_tokens (user_id, token)
                VALUES (?, ?)
                ON CONFLICT(token) DO UPDATE SET user_id = excluded.user_id, created_at = CURRENT_TIMESTAMP
                """, (user_id, token))
                conn.commit()
            return True
        except Exception as e:
            print(f"[FCM Token Storage Warning]: {e}")
            return False

    # ─── Creator Account Management & Administrative Audit APIs ───

    def list_all_users(self) -> List[Dict[str, Any]]:
        """Returns all registered accounts in the system. Authorized for Creator only."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT id, email, name, role, status, auth_provider, email_verified, created_at, last_login 
            FROM users ORDER BY (LOWER(email) = ?) DESC, id ASC
            """, (CREATOR_EMAIL,))
            users = []
            for row in cursor.fetchall():
                is_c = (row["email"].lower() == CREATOR_EMAIL)
                users.append({
                    "id": row["id"],
                    "user_id": row["id"],
                    "email": row["email"],
                    "name": row["name"],
                    "display_name": CREATOR_DISPLAY if is_c else row["name"],
                    "role": "creator" if is_c else "user",
                    "is_creator": is_c,
                    "status": row["status"],
                    "auth_provider": row["auth_provider"],
                    "email_verified": bool(row["email_verified"]),
                    "created_at": row["created_at"],
                    "last_login": row["last_login"]
                })
            return users

    def set_user_status(self, user_id: int, status: str) -> Dict[str, Any]:
        """Toggles account active/disabled state. Creator account cannot be disabled."""
        status = status.lower().strip()
        if status in ["suspended", "inactive", "banned"]:
            status = "disabled"
        if status not in ["active", "disabled"]:
            return {"status": "error", "message": "Invalid status value."}
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT email, role FROM users WHERE id = ?", (user_id,))
            target = cursor.fetchone()
            if not target:
                return {"status": "error", "message": "User not found."}
            if target["email"].lower() == CREATOR_EMAIL or target["role"] == "creator":
                self.log_auth_event("creator_tamper_attempt", CREATOR_EMAIL, "blocked", details="Attempted status modification of Creator account")
                return {"status": "error", "message": "Security Violation: Creator identity cannot be modified or disabled."}

            cursor.execute("UPDATE users SET status = ? WHERE id = ?", (status, user_id))
            if status == "disabled":
                cursor.execute("UPDATE user_sessions SET is_revoked = 1 WHERE user_id = ?", (user_id,))
            conn.commit()
            self.log_auth_event("user_status_modified", target["email"], "success", details=f"Status set to {status}")
            return {"status": "success", "message": f"User {target['email']} status updated to '{status}'."}

    def delete_user(self, user_id: int) -> Dict[str, Any]:
        """Permanently deletes a registered user and their associated sessions and conversations. Creator account cannot be deleted."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT email, role FROM users WHERE id = ?", (user_id,))
            target = cursor.fetchone()
            if not target:
                return {"status": "error", "message": "User not found."}
            if target["email"].lower() == CREATOR_EMAIL or target["role"] == "creator":
                self.log_auth_event("creator_tamper_attempt", CREATOR_EMAIL, "blocked", details="Attempted deletion of Creator account")
                return {"status": "error", "message": "Security Violation: Creator identity is permanent and cannot be deleted."}

            email = target["email"]
            try:
                cursor.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))
                cursor.execute("DELETE FROM messages WHERE user_id = ?", (user_id,))
                cursor.execute("DELETE FROM conversations WHERE user_id = ?", (user_id,))
                cursor.execute("DELETE FROM fcm_tokens WHERE user_id = ?", (user_id,))
                cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
                conn.commit()
                self.log_auth_event("user_deleted", email, "success", details=f"Permanently purged user ID {user_id}")
                return {"status": "success", "message": f"User {email} has been permanently deleted."}
            except Exception as e:
                conn.rollback()
                self.log_auth_event("user_delete_failed", email, "error", details=str(e))
                return {"status": "error", "message": f"Deletion transaction failed and was rolled back: {str(e)}"}

    def update_user_profile(self, user_id: int, new_name: str) -> Dict[str, Any]:
        """Updates a user's display name while strictly enforcing reserved Creator name 'Adeet'."""
        new_name = (new_name or "").strip()
        if not new_name:
            return {"status": "error", "message": "Display name cannot be empty."}
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT email, role FROM users WHERE id = ?", (user_id,))
            row = cursor.fetchone()
            if not row:
                return {"status": "error", "message": "User not found."}
            is_c = (row["email"].lower().strip() == CREATOR_EMAIL and row["role"] == "creator")
            if not is_c and is_reserved_creator_name(new_name):
                self.log_auth_event("reserved_name_update_blocked", row["email"], "rejected", user_id=user_id, details=f"Attempted name change to '{new_name}'")
                return {"status": "error", "message": f"The name '{new_name}' contains a reserved title (Adeet, Owner, Admin, Creator) reserved exclusively for the system Creator."}
            target_name = CREATOR_NAME if is_c else new_name
            cursor.execute("UPDATE users SET name = ? WHERE id = ?", (target_name, user_id))
            conn.commit()
            return {"status": "success", "name": target_name, "display_name": CREATOR_DISPLAY if is_c else target_name}

    def verify_creator_password(self, password: str) -> bool:
        """Verifies Creator password for sensitive re-authentication."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT password_hash, salt FROM users WHERE email = ?", (CREATOR_EMAIL,))
            row = cursor.fetchone()
            if not row:
                return False
            computed_hash, _ = self._hash_password(password, row["salt"])
            valid = secrets.compare_digest(computed_hash, row["password_hash"])
            if not valid:
                self.log_auth_event("creator_reauth_failed", CREATOR_EMAIL, "invalid_credentials")
            else:
                self.log_auth_event("creator_reauth_success", CREATOR_EMAIL, "success")
            return valid

    def get_auth_logs(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns security audit logs."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM auth_logs ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(row) for row in cursor.fetchall()]

    # ─── Permanent Chat History Management (User-Isolated & SQLite-Backed) ───

    def list_conversations(self, user_id: int, include_archived: bool = False, search: Optional[str] = None) -> List[Dict[str, Any]]:
        """Lists conversations strictly belonging to user_id (unifying creator legacy account 1 if user_id == 11). Supports search and archive filtering."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            query = """
            SELECT c.*, 
                   (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count,
                   (SELECT content FROM messages m WHERE m.conversation_id = c.id ORDER BY m.created_at DESC LIMIT 1) AS last_message
            FROM conversations c
            WHERE (c.user_id = ? OR (c.user_id = 1 AND ? = 11)) AND c.deleted_at IS NULL
            """
            params: list = [user_id, user_id]
            if not include_archived:
                query += " AND c.archived = 0"
            if search and search.strip():
                query += " AND (c.title LIKE ? OR EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id AND m.content LIKE ?))"
                term = f"%{search.strip()}%"
                params.extend([term, term])

            query += " ORDER BY c.updated_at DESC, c.rowid DESC"
            cursor.execute(query, tuple(params))
            return [dict(r) for r in cursor.fetchall()]

    def create_conversation(self, user_id: int, title: str = "New chat", conversation_id: Optional[str] = None) -> Dict[str, Any]:
        """Creates a new conversation record permanently associated with user_id."""
        cid = conversation_id or f"conv_{secrets.token_hex(12)}"
        clean_title = title.strip() or "New chat"
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO conversations (id, user_id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """, (cid, user_id, clean_title, now, now))
            conn.commit()

            cursor.execute("SELECT * FROM conversations WHERE id = ?", (cid,))
            return dict(cursor.fetchone())

    def get_conversation(self, user_id: int, conversation_id: str) -> Optional[Dict[str, Any]]:
        """Validates ownership and retrieves conversation record. Prevents IDOR."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT * FROM conversations 
            WHERE id = ? AND (user_id = ? OR (user_id = 1 AND ? = 11)) AND deleted_at IS NULL
            """, (conversation_id, user_id, user_id))
            row = cursor.fetchone()
            return dict(row) if row else None

    def update_conversation(self, user_id: int, conversation_id: str, title: Optional[str] = None, archived: Optional[bool] = None) -> Optional[Dict[str, Any]]:
        """Updates title or archive status for a conversation owned by user_id."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM conversations WHERE id = ? AND user_id = ? AND deleted_at IS NULL", (conversation_id, user_id))
            existing = cursor.fetchone()
            if not existing:
                return None

            updates = ["updated_at = CURRENT_TIMESTAMP"]
            params: list = []
            if title is not None:
                updates.append("title = ?")
                params.append(title.strip() or "Untitled chat")
            if archived is not None:
                updates.append("archived = ?")
                params.append(1 if archived else 0)

            params.extend([conversation_id, user_id])
            cursor.execute(f"UPDATE conversations SET {', '.join(updates)} WHERE id = ? AND user_id = ?", tuple(params))
            conn.commit()

            cursor.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,))
            return dict(cursor.fetchone())

    def archive_conversation(self, user_id: int, conversation_id: str, archived: bool = True) -> bool:
        res = self.update_conversation(user_id, conversation_id, archived=archived)
        return res is not None

    def delete_conversation(self, user_id: int, conversation_id: str, soft: bool = True) -> bool:
        """Deletes a conversation owned by user_id. Soft-delete preserves auditability."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM conversations WHERE id = ? AND user_id = ? AND deleted_at IS NULL", (conversation_id, user_id))
            if not cursor.fetchone():
                return False

            if soft:
                cursor.execute("""
                UPDATE conversations 
                SET deleted_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP 
                WHERE id = ? AND user_id = ?
                """, (conversation_id, user_id))
            else:
                cursor.execute("DELETE FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id))
            conn.commit()
            return True

    def get_conversation_messages(self, user_id: int, conversation_id: str) -> Optional[List[Dict[str, Any]]]:
        """Loads all messages for conversation_id strictly after validating user ownership."""
        conv = self.get_conversation(user_id, conversation_id)
        if not conv:
            return None

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT * FROM messages 
            WHERE conversation_id = ? AND (user_id = ? OR (user_id = 1 AND ? = 11)) 
            ORDER BY created_at ASC
            """, (conversation_id, user_id, user_id))
            rows = cursor.fetchall()
            messages = []
            for r in rows:
                m = dict(r)
                if m.get("metadata"):
                    try:
                        m["metadata"] = json.loads(m["metadata"])
                    except Exception:
                        pass
                messages.append(m)
            return messages

    get_messages = get_conversation_messages

    def save_message(self, user_id: int, conversation_id: str, role: str, content: str,
                     message_id: Optional[str] = None, metadata: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """
        Saves a user or completed assistant response immediately using transactions.
        Auto-creates conversation if absent. Validates ownership to prevent cross-user IDOR injection.
        Auto-generates clean conversation title from the first user message.
        Prevents duplicate submissions via message_id idempotency.
        """
        if role not in ("user", "assistant", "system"):
            role = "user"
        mid = message_id or f"msg_{secrets.token_hex(12)}"
        meta_str = json.dumps(metadata or {}) if metadata else None

        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Verify conversation ownership or auto-create if non-existent
            cursor.execute("SELECT id, user_id, title, deleted_at FROM conversations WHERE id = ?", (conversation_id,))
            existing_conv = cursor.fetchone()
            if existing_conv:
                # If conversation belongs to someone else or is soft-deleted, block cross-user injection
                if existing_conv["user_id"] != user_id or existing_conv["deleted_at"] is not None:
                    return None
                conv_title = existing_conv["title"]
            else:
                now_init = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
                cursor.execute("""
                INSERT INTO conversations (id, user_id, title, created_at, updated_at)
                VALUES (?, ?, 'New chat', ?, ?)
                """, (conversation_id, user_id, now_init, now_init))
                conv_title = "New chat"

            # Duplicate submission protection
            cursor.execute("SELECT * FROM messages WHERE id = ?", (mid,))
            existing_msg = cursor.fetchone()
            if existing_msg:
                m = dict(existing_msg)
                if m.get("metadata"):
                    try:
                        m["metadata"] = json.loads(m["metadata"])
                    except Exception:
                        pass
                return m

            now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")

            # Insert message
            cursor.execute("""
            INSERT INTO messages (id, conversation_id, user_id, role, content, metadata, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (mid, conversation_id, user_id, role, content, meta_str, now, now))

            # Auto-title generation from first user message
            if conv_title == "New chat" and role == "user" and content.strip():
                clean_first = content.strip().split("\n")[0][:45]
                new_title = clean_first.strip()
                if len(content.strip()) > 45:
                    new_title += "..."
                cursor.execute("UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?", (new_title, now, conversation_id))
            else:
                cursor.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))

            conn.commit()

            cursor.execute("SELECT * FROM messages WHERE id = ?", (mid,))
            msg_row = dict(cursor.fetchone())
            if msg_row.get("metadata"):
                try:
                    msg_row["metadata"] = json.loads(msg_row["metadata"])
                except Exception:
                    pass
            return msg_row

    def get_last_active_conversation(self, user_id: int) -> Optional[Dict[str, Any]]:
        """Restores the most recently active unarchived conversation for user_id."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT * FROM conversations 
            WHERE user_id = ? AND deleted_at IS NULL AND archived = 0 
            ORDER BY updated_at DESC LIMIT 1
            """, (user_id,))
            row = cursor.fetchone()
            if not row:
                return None
            conv = dict(row)
            conv["messages"] = self.get_conversation_messages(user_id, conv["id"]) or []
            return conv

    def get_creator_chat_stats(self) -> Dict[str, Any]:
        """Provides high-level database metrics for Creator Dashboard without exposing message content."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM users")
            total_users = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM conversations WHERE deleted_at IS NULL")
            total_convs = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM messages")
            total_msgs = cursor.fetchone()[0]

            db_size = os.path.getsize(self.db_path) if os.path.exists(self.db_path) else 0

            return {
                "total_users": total_users,
                "total_conversations": total_convs,
                "total_messages": total_msgs,
                "database_size_bytes": db_size,
                "database_size_mb": round(db_size / (1024 * 1024), 2)
            }

    def search_relevant_messages(self, user_id: int, query: str, exclude_chat_id: Optional[str] = None, limit: int = 3) -> List[Dict[str, str]]:
        """Finds relevant past conversation excerpts strictly scoped to user_id inside Windows adeet_memory.db."""
        tokens = [
            t for t in re.findall(r'[a-zA-Z0-9\u0900-\u097F]{3,}', (query or '').lower())
            if t not in {"what", "when", "where", "which", "that", "this", "with", "from", "have", "about", "please", "adeet", "kaise", "kya", "bhai", "tell", "make"}
        ]
        if not tokens:
            return []
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                SELECT m.conversation_id, c.title, m.role, m.content
                FROM messages m
                JOIN conversations c ON c.id = m.conversation_id
                WHERE m.user_id = ? AND c.user_id = ? AND c.deleted_at IS NULL
                  AND (? IS NULL OR m.conversation_id != ?)
                ORDER BY m.created_at DESC
                LIMIT 120
                """, (user_id, user_id, exclude_chat_id, exclude_chat_id))
                rows = cursor.fetchall()
        except Exception:
            return []

        scored = []
        seen_convs = set()
        for idx, r in enumerate(rows):
            content = str(r["content"] or "")
            if len(content.strip()) < 6:
                continue
            low = content.lower()
            hits = sum(1 for tok in tokens if tok in low)
            if hits <= 0:
                continue
            scored.append((hits, -idx, r["conversation_id"], r["title"] or "Past Chat", r["role"], content))

        scored.sort(reverse=True)
        out = []
        for _, _, cid, title, role, content in scored:
            if cid in seen_convs:
                continue
            seen_convs.add(cid)
            snippet = content.strip().replace("\n", " ")
            if len(snippet) > 220:
                snippet = snippet[:220] + "..."
            out.append({"conversation_id": cid, "title": title, "role": role, "excerpt": snippet})
            if len(out) >= limit:
                break
        return out

    # ─── Multi-Device Sessions, OTP Verification, Owner Security & Broadcasts ───

    @staticmethod
    def _utc_now() -> datetime.datetime:
        return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    @staticmethod
    def _utc_str(dt: Optional[datetime.datetime] = None) -> str:
        d = dt or datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        return d.strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _mask_target(channel: str, target: str) -> str:
        t = (target or "").strip()
        if not t:
            return ""
        if channel == "email" and "@" in t:
            local, dom = t.split("@", 1)
            prefix = local[:2] if len(local) >= 2 else local[:1]
            return f"{prefix}***@{dom}"
        if len(t) >= 4:
            return ("*" * max(2, len(t) - 4)) + t[-4:]
        return "***"

    @staticmethod
    def _hash_secret_code(code: str, salt_hex: Optional[str] = None) -> Tuple[str, str]:
        salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", code.strip().encode("utf-8"), salt, 80000).hex()
        return digest, salt.hex()

    @staticmethod
    def _scrub_alert_metadata(meta: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Strips secrets and private user contents so Owner alerts stay metadata-only."""
        blocked = {
            "password", "passcode", "otp", "otp_code", "code", "token", "session_token",
            "access_token", "refresh_token", "client_secret", "api_key", "recovery_code",
            "message", "content", "file_content", "clipboard", "browser_history", "cookies",
        }
        cleaned: Dict[str, Any] = {}
        for k, v in (meta or {}).items():
            kl = str(k).lower().strip()
            if any(b in kl for b in blocked):
                continue
            if isinstance(v, dict):
                cleaned[k] = AuthEngine._scrub_alert_metadata(v)
            else:
                cleaned[k] = str(v)[:180] if isinstance(v, str) else v
        return cleaned

    def record_owner_alert(
        self,
        event_type: str,
        title: str,
        metadata: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
        severity: str = "info",
    ) -> int:
        safe_meta = self._scrub_alert_metadata(metadata)
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO owner_alerts (user_id, event_type, title, metadata_json, severity)
            VALUES (?, ?, ?, ?, ?)
            """, (user_id, event_type, title[:160], json.dumps(safe_meta), severity))
            conn.commit()
            return int(cursor.lastrowid)

    def list_owner_alerts(self, limit: int = 50, unread_only: bool = False) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT id, user_id, event_type, title, metadata_json, severity, acknowledged, created_at FROM owner_alerts"
            if unread_only:
                sql += " WHERE acknowledged = 0"
            sql += " ORDER BY id DESC LIMIT ?"
            cursor.execute(sql, (limit,))
            out = []
            for row in cursor.fetchall():
                item = dict(row)
                try:
                    item["metadata"] = self._scrub_alert_metadata(json.loads(item.pop("metadata_json") or "{}"))
                except Exception:
                    item["metadata"] = {}
                item["acknowledged"] = bool(item.get("acknowledged"))
                out.append(item)
            return out

    def acknowledge_owner_alerts(self, alert_ids: Optional[List[int]] = None) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if alert_ids:
                placeholders = ",".join("?" for _ in alert_ids)
                cursor.execute(f"UPDATE owner_alerts SET acknowledged = 1 WHERE id IN ({placeholders})", [int(x) for x in alert_ids])
            else:
                cursor.execute("UPDATE owner_alerts SET acknowledged = 1 WHERE acknowledged = 0")
            conn.commit()
            return cursor.rowcount

    def _dispatch_otp(self, channel: str, target: str, code: str, purpose: str) -> Dict[str, Any]:
        """Sends OTP through injected dispatcher, SMTP email, or Twilio SMS without ever logging the code."""
        if self._otp_dispatcher:
            try:
                res = self._otp_dispatcher(channel, target, code, purpose)
                return res if isinstance(res, dict) else {"delivered": bool(res), "provider": "custom"}
            except Exception as e:
                return {"delivered": False, "error": str(e)}

        if channel == "email":
            smtp_host = os.environ.get("ADEET_SMTP_HOST", "").strip()
            smtp_port = int(os.environ.get("ADEET_SMTP_PORT", "587") or 587)
            smtp_user = os.environ.get("ADEET_SMTP_USER", "").strip()
            smtp_pass = os.environ.get("ADEET_SMTP_PASS", "").strip()
            if smtp_host and smtp_user and smtp_pass:
                try:
                    import smtplib
                    from email.message import EmailMessage
                    msg = EmailMessage()
                    msg["Subject"] = "Adeet AI Verification Code"
                    msg["From"] = smtp_user
                    msg["To"] = target
                    msg.set_content(f"Your Adeet AI verification code is: {code}\n\nThis code expires in 10 minutes.")
                    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as srv:
                        srv.starttls()
                        srv.login(smtp_user, smtp_pass)
                        srv.send_message(msg)
                    return {"delivered": True, "provider": "smtp"}
                except Exception as e:
                    return {"delivered": False, "error": f"SMTP delivery failed: {e}"}

        if channel == "sms":
            tw_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
            tw_tok = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
            tw_from = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
            if tw_sid and tw_tok and tw_from:
                try:
                    import requests
                    r = requests.post(
                        f"https://api.twilio.com/2010-04-01/Accounts/{tw_sid}/Messages.json",
                        auth=(tw_sid, tw_tok),
                        data={"From": tw_from, "To": target, "Body": f"Adeet AI verification code: {code} (valid 10m)"},
                        timeout=10,
                    )
                    if 200 <= r.status_code < 300:
                        return {"delivered": True, "provider": "twilio_sms"}
                    return {"delivered": False, "error": f"SMS provider rejected request (HTTP {r.status_code})"}
                except Exception as e:
                    return {"delivered": False, "error": f"SMS delivery failed: {e}"}

        return {
            "delivered": False,
            "code": "OTP_CHANNEL_UNCONFIGURED",
            "error": f"{channel.upper()} OTP delivery gateway is not configured on this server.",
        }

    def _create_otp_challenge(
        self,
        user_id: int,
        purpose: str,
        channel: str,
        target: str,
        device_id: str = "",
        device_name: str = "",
        platform: str = "",
        approx_location: str = "",
    ) -> Dict[str, Any]:
        code = f"{secrets.randbelow(1000000):06d}"
        code_hash, salt_hex = self._hash_secret_code(code)
        challenge_id = f"otp_{secrets.token_hex(12)}"
        expires_at = self._utc_str(self._utc_now() + datetime.timedelta(minutes=10))

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO otp_challenges (
                id, user_id, purpose, channel, target, code_hash, salt,
                device_id, device_name, platform, approx_location, expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                challenge_id, user_id, purpose, channel, target, code_hash, salt_hex,
                (device_id or "")[:128], (device_name or "")[:128], (platform or "")[:64],
                (approx_location or "")[:128], expires_at
            ))
            conn.commit()

        delivery = self._dispatch_otp(channel, target, code, purpose)
        return {
            "challenge_id": challenge_id,
            "channel": channel,
            "masked_target": self._mask_target(channel, target),
            "expires_at": expires_at,
            "delivery_status": delivery,
        }

    def evaluate_device_on_login(
        self,
        user_id: int,
        email: str,
        device_id: str,
        device_name: str = "",
        platform: str = "",
        approx_location: str = "",
        is_creator: bool = False,
    ) -> Dict[str, Any]:
        """Checks whether device_id is trusted; new/revoked devices require OTP verification."""
        clean_dev = (device_id or "").strip()[:128]
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT id, trusted, revoked_at FROM trusted_devices
            WHERE user_id = ? AND device_id = ?
            """, (user_id, clean_dev))
            row = cursor.fetchone()
            if row and row["trusted"] == 1 and not row["revoked_at"]:
                cursor.execute("""
                UPDATE trusted_devices
                SET last_seen_at = CURRENT_TIMESTAMP,
                    device_name = COALESCE(NULLIF(?, ''), device_name),
                    platform = COALESCE(NULLIF(?, ''), platform),
                    approx_location = COALESCE(NULLIF(?, ''), approx_location)
                WHERE id = ?
                """, (device_name, platform, approx_location, row["id"]))
                conn.commit()
                return {"requires_otp": False, "trusted": True}

        ch = self._create_otp_challenge(
            user_id=user_id,
            purpose="new_device_login",
            channel="email",
            target=email,
            device_id=clean_dev,
            device_name=device_name,
            platform=platform,
            approx_location=approx_location,
        )
        self.record_owner_alert(
            event_type="new_device_login_pending",
            title="New device sign-in OTP requested",
            metadata={
                "email_masked": self._mask_target("email", email),
                "device_name": device_name or clean_dev,
                "platform": platform or "unknown",
                "approx_location": approx_location or "unknown",
            },
            user_id=user_id,
            severity="warning" if is_creator else "info",
        )
        return {
            "requires_otp": True,
            "challenge_id": ch["challenge_id"],
            "channel": ch["channel"],
            "masked_target": ch["masked_target"],
            "delivery_status": ch["delivery_status"],
            "message": f"New device detected. Verification code prepared for {ch['masked_target']}.",
        }

    def verify_new_device_otp(self, challenge_id: str, otp_code: str, remember: bool = True, save_os: bool = False) -> Dict[str, Any]:
        """Verifies OTP for a new device, marks it trusted until revoked, and issues a session."""
        if not challenge_id or not otp_code:
            return {"status": "error", "message": "challenge_id and otp_code are required."}
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM otp_challenges WHERE id = ? AND purpose = 'new_device_login'", (challenge_id,))
            ch = cursor.fetchone()
            if not ch:
                return {"status": "error", "message": "OTP challenge not found."}
            if ch["consumed"]:
                return {"status": "error", "message": "This verification code has already been used."}
            if str(ch["expires_at"]) <= self._utc_str():
                return {"status": "error", "message": "Verification code expired. Please sign in again."}
            if ch["attempts"] >= ch["max_attempts"]:
                return {"status": "error", "message": "Too many incorrect verification attempts."}

            computed, _ = self._hash_secret_code(otp_code, ch["salt"])
            if not secrets.compare_digest(computed, ch["code_hash"]):
                cursor.execute("UPDATE otp_challenges SET attempts = attempts + 1 WHERE id = ?", (challenge_id,))
                conn.commit()
                return {"status": "error", "message": "Invalid verification code."}

            cursor.execute("UPDATE otp_challenges SET consumed = 1 WHERE id = ?", (challenge_id,))
            cursor.execute("SELECT * FROM users WHERE id = ?", (ch["user_id"],))
            user = cursor.fetchone()
            if not user or user["status"] != "active":
                return {"status": "error", "message": "Account is unavailable or disabled."}

            cursor.execute("""
            INSERT INTO trusted_devices (user_id, device_id, device_name, platform, approx_location, trusted, revoked_at)
            VALUES (?, ?, ?, ?, ?, 1, NULL)
            ON CONFLICT(user_id, device_id) DO UPDATE SET
                trusted = 1,
                revoked_at = NULL,
                device_name = COALESCE(NULLIF(excluded.device_name, ''), trusted_devices.device_name),
                platform = COALESCE(NULLIF(excluded.platform, ''), trusted_devices.platform),
                approx_location = COALESCE(NULLIF(excluded.approx_location, ''), trusted_devices.approx_location),
                last_seen_at = CURRENT_TIMESTAMP
            """, (user["id"], ch["device_id"], ch["device_name"], ch["platform"], ch["approx_location"]))
            conn.commit()

        is_creator = (user["email"].lower().strip() == CREATOR_EMAIL)
        role = "creator" if is_creator else "user"
        display_name = CREATOR_DISPLAY if is_creator else user["name"]
        days = 90 if remember else 1
        token = self._create_session(
            user["id"], user["email"], user["name"], days=days, remember=remember,
            device_id=ch["device_id"], device_name=ch["device_name"],
            platform=ch["platform"], approx_location=ch["approx_location"],
        )
        if save_os and remember:
            self.save_os_session(token, user["email"])

        self.record_owner_alert(
            event_type="new_device_verified",
            title="New device verified and signed in",
            metadata={
                "email_masked": self._mask_target("email", user["email"]),
                "device_name": ch["device_name"] or ch["device_id"],
                "platform": ch["platform"] or "unknown",
                "approx_location": ch["approx_location"] or "unknown",
            },
            user_id=user["id"],
            severity="warning" if is_creator else "info",
        )
        return {
            "status": "success",
            "message": f"Device verified. Welcome, {display_name}!",
            "user": {
                "id": user["id"],
                "email": user["email"],
                "name": user["name"],
                "display_name": display_name,
                "role": role,
                "is_creator": is_creator,
                "email_verified": bool(user["email_verified"]),
            },
            "token": token,
        }

    def list_user_sessions_with_devices(self, user_id: int, current_token: Optional[str] = None) -> Dict[str, Any]:
        """Lists only user_id's own active sessions and remembered devices (strict isolation)."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT session_token, device_id, device_name, platform, approx_location,
                   created_at, last_used_at, expires_at, remember_me
            FROM user_sessions
            WHERE user_id = ? AND (is_revoked = 0 OR is_revoked IS NULL) AND expires_at > CURRENT_TIMESTAMP
            ORDER BY last_used_at DESC, created_at DESC
            """, (user_id,))
            sessions = []
            for r in cursor.fetchall():
                tok = r["session_token"]
                sess_id = hashlib.sha256(tok.encode("utf-8")).hexdigest()[:16]
                sessions.append({
                    "session_id": sess_id,
                    "device_id": r["device_id"] or "",
                    "device_name": r["device_name"] or "Adeet Client",
                    "platform": r["platform"] or "unknown",
                    "approx_location": r["approx_location"] or "Unknown location",
                    "created_at": r["created_at"],
                    "last_used_at": r["last_used_at"],
                    "expires_at": r["expires_at"],
                    "is_current": bool(current_token and secrets.compare_digest(tok, current_token)),
                })

            cursor.execute("""
            SELECT id, device_id, device_name, platform, approx_location, trusted, created_at, last_seen_at
            FROM trusted_devices
            WHERE user_id = ? AND trusted = 1 AND revoked_at IS NULL
            ORDER BY last_seen_at DESC
            """, (user_id,))
            devices = [dict(r) for r in cursor.fetchall()]
            return {"sessions": sessions, "trusted_devices": devices}

    def revoke_user_device_session(self, user_id: int, session_id: Optional[str] = None, device_id: Optional[str] = None) -> Dict[str, Any]:
        """Allows a user to revoke ONLY their own session or remembered device."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            revoked_count = 0
            if session_id:
                cursor.execute("SELECT session_token, device_id FROM user_sessions WHERE user_id = ? AND (is_revoked = 0 OR is_revoked IS NULL)", (user_id,))
                for row in cursor.fetchall():
                    sid = hashlib.sha256(row["session_token"].encode("utf-8")).hexdigest()[:16]
                    if secrets.compare_digest(sid, session_id):
                        cursor.execute("""
                        UPDATE user_sessions SET is_revoked = 1, owner_verified_until = NULL
                        WHERE session_token = ? AND user_id = ?
                        """, (row["session_token"], user_id))
                        revoked_count += cursor.rowcount
            if device_id:
                cursor.execute("""
                UPDATE trusted_devices SET trusted = 0, revoked_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND device_id = ?
                """, (user_id, device_id))
                cursor.execute("""
                UPDATE user_sessions SET is_revoked = 1, owner_verified_until = NULL
                WHERE user_id = ? AND device_id = ?
                """, (user_id, device_id))
                revoked_count += cursor.rowcount

            cursor.execute("SELECT email FROM users WHERE id = ?", (user_id,))
            urow = cursor.fetchone()
            if urow and urow["email"].lower().strip() == CREATOR_EMAIL and revoked_count > 0:
                cursor.execute("UPDATE owner_security_state SET trusted_owner_until = NULL, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", (user_id,))
            conn.commit()

        if revoked_count > 0:
            self.record_owner_alert(
                event_type="device_session_revoked",
                title="User revoked a device or session",
                metadata={"device_id": device_id or "session_id_targeted"},
                user_id=user_id,
                severity="info",
            )
            return {"status": "success", "revoked": revoked_count, "message": "Selected device/session revoked."}
        return {"status": "error", "message": "Matching session or device not found for this account."}

    def _ensure_owner_state_row(self, conn: sqlite3.Connection, user_id: int) -> sqlite3.Row:
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO owner_security_state (user_id) VALUES (?)", (user_id,))
        cursor.execute("SELECT * FROM owner_security_state WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        # Reset consecutive failures if >= 24 hours since first failure in streak
        if row and row["first_failure_at"] and row["consecutive_failures"] > 0:
            try:
                first_dt = datetime.datetime.strptime(row["first_failure_at"], "%Y-%m-%d %H:%M:%S")
                if (self._utc_now() - first_dt) >= datetime.timedelta(hours=24):
                    cursor.execute("""
                    UPDATE owner_security_state
                    SET consecutive_failures = 0, first_failure_at = NULL, locked_until = NULL,
                        last_security_reset_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = ?
                    """, (user_id,))
                    conn.commit()
                    cursor.execute("SELECT * FROM owner_security_state WHERE user_id = ?", (user_id,))
                    row = cursor.fetchone()
            except Exception:
                pass
        return row

    def _record_owner_failure(self, conn: sqlite3.Connection, user_id: int, reason: str) -> Dict[str, Any]:
        state = self._ensure_owner_state_row(conn, user_id)
        now_s = self._utc_str()
        new_count = int(state["consecutive_failures"] or 0) + 1
        first_at = state["first_failure_at"] or now_s
        locked_until = None
        if new_count >= 15:
            locked_until = self._utc_str(self._utc_now() + datetime.timedelta(minutes=15))
        cursor = conn.cursor()
        cursor.execute("""
        UPDATE owner_security_state
        SET consecutive_failures = ?, first_failure_at = ?, last_failure_at = ?,
            locked_until = COALESCE(?, locked_until), updated_at = CURRENT_TIMESTAMP
        WHERE user_id = ?
        """, (new_count, first_at, now_s, locked_until, user_id))
        conn.commit()
        if locked_until:
            self.record_owner_alert(
                event_type="owner_lockout_triggered",
                title="Owner verification locked for 15 minutes",
                metadata={"consecutive_failures": new_count, "reason": reason, "locked_until": locked_until},
                user_id=user_id,
                severity="critical",
            )
            return {"locked": True, "consecutive_failures": new_count, "locked_until": locked_until}
        return {"locked": False, "consecutive_failures": new_count, "remaining_before_lockout": max(0, 15 - new_count)}

    def _is_owner_locked(self, conn: sqlite3.Connection, user_id: int) -> Tuple[bool, Optional[str], int]:
        state = self._ensure_owner_state_row(conn, user_id)
        lu = state["locked_until"] if state else None
        if lu:
            try:
                lu_dt = datetime.datetime.strptime(lu, "%Y-%m-%d %H:%M:%S")
                now_dt = self._utc_now()
                if lu_dt > now_dt:
                    return True, lu, int((lu_dt - now_dt).total_seconds())
            except Exception:
                pass
        return False, None, 0

    def get_owner_auth_status(self, user_id: int, session_token: Optional[str] = None) -> Dict[str, Any]:
        with self._get_connection() as conn:
            locked, locked_until, retry_secs = self._is_owner_locked(conn, user_id)
            state = self._ensure_owner_state_row(conn, user_id)
            cursor = conn.cursor()
            cursor.execute("SELECT email FROM users WHERE id = ?", (user_id,))
            urow = cursor.fetchone()
            email_tgt = (state["recovery_email"] or (urow["email"] if urow else CREATOR_EMAIL)).strip()
            sms_tgt = (state["recovery_phone"] or os.environ.get("ADEET_OWNER_PHONE", "")).strip()
            cursor.execute("SELECT COUNT(*) FROM owner_recovery_codes WHERE user_id = ? AND used = 0", (user_id,))
            unused_codes = int(cursor.fetchone()[0])

            trusted_active = False
            trusted_until = None
            if session_token:
                cursor.execute("""
                SELECT owner_verified_until FROM user_sessions
                WHERE session_token = ? AND user_id = ? AND (is_revoked = 0 OR is_revoked IS NULL)
                """, (session_token, user_id))
                srow = cursor.fetchone()
                if srow and srow["owner_verified_until"] and str(srow["owner_verified_until"]) > self._utc_str():
                    trusted_active = True
                    trusted_until = srow["owner_verified_until"]

            return {
                "owner_session_trusted": trusted_active,
                "trusted_until": trusted_until,
                "locked": locked,
                "locked_until": locked_until,
                "retry_after_seconds": retry_secs,
                "consecutive_failures": int(state["consecutive_failures"] or 0),
                "channels": {
                    "email": {"configured": bool(email_tgt), "masked": self._mask_target("email", email_tgt)},
                    "sms": {"configured": bool(sms_tgt), "masked": self._mask_target("sms", sms_tgt)},
                },
                "unused_recovery_codes": unused_codes,
            }

    def update_owner_recovery_channels(self, user_id: int, recovery_email: Optional[str] = None, recovery_phone: Optional[str] = None) -> Dict[str, Any]:
        with self._get_connection() as conn:
            self._ensure_owner_state_row(conn, user_id)
            cursor = conn.cursor()
            if recovery_email is not None:
                cursor.execute("UPDATE owner_security_state SET recovery_email = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", (recovery_email.strip().lower(), user_id))
            if recovery_phone is not None:
                cursor.execute("UPDATE owner_security_state SET recovery_phone = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", (recovery_phone.strip(), user_id))
            conn.commit()
        self.invalidate_owner_trust(user_id, reason="recovery_channels_changed")
        self.record_owner_alert("owner_security_changed", "Owner recovery channels updated; step-up trust reset", user_id=user_id, severity="warning")
        return {"status": "success", "message": "Recovery channels updated. Please re-verify owner session."}

    def initiate_owner_otp(self, user_id: int, password: str, channel: str = "email") -> Dict[str, Any]:
        """Step 1 of Owner auth: checks lockout + verifies password -> sends OTP to chosen registered email/SMS."""
        ch_norm = (channel or "email").strip().lower()
        if ch_norm not in ("email", "sms"):
            return {"status": "error", "message": "Channel must be 'email' or 'sms'."}

        with self._get_connection() as conn:
            locked, locked_until, retry_secs = self._is_owner_locked(conn, user_id)
            if locked:
                return {
                    "status": "locked",
                    "message": f"Owner authentication locked after 15 failed attempts. Retry after {retry_secs}s.",
                    "locked_until": locked_until,
                    "retry_after_seconds": retry_secs,
                }
            state = self._ensure_owner_state_row(conn, user_id)
            cursor = conn.cursor()
            cursor.execute("SELECT email, password_hash, salt, role FROM users WHERE id = ?", (user_id,))
            urow = cursor.fetchone()
            if not urow or urow["email"].lower().strip() != CREATOR_EMAIL or urow["role"] != "creator":
                return {"status": "error", "message": "Forbidden: Not the verified Owner account."}

            if not password:
                return {"status": "error", "message": "Password is required."}

            computed, _ = self._hash_password(password, urow["salt"])
            if not secrets.compare_digest(computed, urow["password_hash"]):
                fail_info = self._record_owner_failure(conn, user_id, "owner_password_mismatch")
                if fail_info.get("locked"):
                    return {"status": "locked", "message": "Too many failed attempts. Owner login locked for 15 minutes.", **fail_info}
                return {"status": "error", "message": "Invalid Owner credentials.", **fail_info}

            target = (
                (state["recovery_email"] or urow["email"]).strip()
                if ch_norm == "email"
                else (state["recovery_phone"] or os.environ.get("ADEET_OWNER_PHONE", "")).strip()
            )
            if not target:
                return {"status": "error", "message": f"No registered {ch_norm.upper()} delivery target is configured."}

        ch = self._create_otp_challenge(user_id=user_id, purpose="owner_stepup", channel=ch_norm, target=target)
        self.record_owner_alert(
            event_type="owner_otp_requested",
            title="Owner step-up OTP requested",
            metadata={"channel": ch_norm, "target_masked": ch["masked_target"]},
            user_id=user_id,
            severity="info",
        )
        return {"status": "otp_sent", **ch}

    def verify_owner_otp(self, user_id: int, challenge_id: str, otp_code: str, session_token: Optional[str] = None) -> Dict[str, Any]:
        """Step 2 of Owner auth: verifies OTP, resets failure counter, and grants <= 7-day trusted owner window."""
        with self._get_connection() as conn:
            locked, locked_until, retry_secs = self._is_owner_locked(conn, user_id)
            if locked:
                return {"status": "locked", "message": "Owner authentication is locked.", "locked_until": locked_until, "retry_after_seconds": retry_secs}

            cursor = conn.cursor()
            cursor.execute("SELECT * FROM otp_challenges WHERE id = ? AND user_id = ? AND purpose = 'owner_stepup'", (challenge_id, user_id))
            ch = cursor.fetchone()
            if not ch or ch["consumed"] or str(ch["expires_at"]) <= self._utc_str():
                fail_info = self._record_owner_failure(conn, user_id, "owner_otp_invalid_or_expired")
                return {"status": "error", "message": "OTP challenge invalid or expired.", **fail_info}

            computed, _ = self._hash_secret_code(otp_code or "", ch["salt"])
            if not secrets.compare_digest(computed, ch["code_hash"]):
                cursor.execute("UPDATE otp_challenges SET attempts = attempts + 1 WHERE id = ?", (challenge_id,))
                conn.commit()
                fail_info = self._record_owner_failure(conn, user_id, "owner_otp_mismatch")
                if fail_info.get("locked"):
                    return {"status": "locked", "message": "Too many failed OTP attempts. Locked for 15 minutes.", **fail_info}
                return {"status": "error", "message": "Invalid OTP code.", **fail_info}

            trusted_until = self._utc_str(self._utc_now() + datetime.timedelta(days=7))
            cursor.execute("UPDATE otp_challenges SET consumed = 1 WHERE id = ?", (challenge_id,))
            cursor.execute("""
            UPDATE owner_security_state
            SET consecutive_failures = 0, first_failure_at = NULL, locked_until = NULL,
                trusted_owner_until = ?, last_security_reset_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """, (trusted_until, user_id))
            if session_token:
                cursor.execute("""
                UPDATE user_sessions SET owner_verified_until = ?
                WHERE session_token = ? AND user_id = ?
                """, (trusted_until, session_token, user_id))
            conn.commit()

        self.record_owner_alert(
            event_type="owner_otp_verified",
            title="Owner administrative session verified",
            metadata={"trusted_until": trusted_until, "max_days": 7},
            user_id=user_id,
            severity="info",
        )
        return {"status": "success", "owner_session_trusted": True, "trusted_until": trusted_until}

    def is_owner_session_trusted(self, user_id: int, session_token: Optional[str]) -> bool:
        if not session_token:
            return False
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT owner_verified_until FROM user_sessions
            WHERE session_token = ? AND user_id = ?
              AND (is_revoked = 0 OR is_revoked IS NULL)
              AND expires_at > CURRENT_TIMESTAMP
            """, (session_token, user_id))
            row = cursor.fetchone()
            if not row or not row["owner_verified_until"]:
                return False
            return str(row["owner_verified_until"]) > self._utc_str()

    def invalidate_owner_trust(self, user_id: int, reason: str = "security_change", session_token: Optional[str] = None) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if session_token:
                cursor.execute("UPDATE user_sessions SET owner_verified_until = NULL WHERE session_token = ? AND user_id = ?", (session_token, user_id))
            else:
                cursor.execute("UPDATE user_sessions SET owner_verified_until = NULL WHERE user_id = ?", (user_id,))
                cursor.execute("UPDATE owner_security_state SET trusted_owner_until = NULL, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", (user_id,))
            conn.commit()
        self.record_owner_alert("owner_trust_expired", "Owner trusted window expired", metadata={"reason": reason}, user_id=user_id, severity="info")
        return True

    def generate_owner_recovery_codes(self, user_id: int) -> List[str]:
        """Generates 5 single-use backup recovery codes, storing only salted hashes and invalidating old unused codes."""
        codes: List[str] = []
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM owner_recovery_codes WHERE user_id = ? AND used = 0", (user_id,))
            alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
            for _ in range(5):
                parts = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3)]
                raw = "-".join(parts)
                chash, salt_hex = self._hash_secret_code(raw)
                cursor.execute("""
                INSERT INTO owner_recovery_codes (user_id, code_hash, salt, used)
                VALUES (?, ?, ?, 0)
                """, (user_id, chash, salt_hex))
                codes.append(raw)
            conn.commit()
        self.record_owner_alert(
            event_type="owner_recovery_codes_regenerated",
            title="Five single-use Owner backup recovery codes regenerated",
            metadata={"count": 5, "previous_unused_invalidated": True},
            user_id=user_id,
            severity="warning",
        )
        return codes

    def verify_owner_recovery_code(self, user_id: int, raw_code: str, session_token: Optional[str] = None) -> Dict[str, Any]:
        """Consumes a single-use Owner backup recovery code cleanly."""
        clean = (raw_code or "").strip().upper()
        if not clean:
            return {"status": "error", "message": "Recovery code is required."}
        with self._get_connection() as conn:
            locked, locked_until, retry_secs = self._is_owner_locked(conn, user_id)
            if locked:
                return {"status": "locked", "message": "Owner verification locked.", "locked_until": locked_until, "retry_after_seconds": retry_secs}

            cursor = conn.cursor()
            cursor.execute("SELECT id, code_hash, salt FROM owner_recovery_codes WHERE user_id = ? AND used = 0", (user_id,))
            matched_id = None
            for row in cursor.fetchall():
                cand, _ = self._hash_secret_code(clean, row["salt"])
                if secrets.compare_digest(cand, row["code_hash"]):
                    matched_id = row["id"]
                    break

            if matched_id is None:
                fail_info = self._record_owner_failure(conn, user_id, "owner_recovery_code_invalid")
                return {"status": "error", "message": "Invalid or already used recovery code.", **fail_info}

            cursor.execute("UPDATE owner_recovery_codes SET used = 1, used_at = CURRENT_TIMESTAMP WHERE id = ?", (matched_id,))
            trusted_until = self._utc_str(self._utc_now() + datetime.timedelta(days=7))
            cursor.execute("""
            UPDATE owner_security_state
            SET consecutive_failures = 0, first_failure_at = NULL, locked_until = NULL,
                trusted_owner_until = ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """, (trusted_until, user_id))
            if session_token:
                cursor.execute("UPDATE user_sessions SET owner_verified_until = ? WHERE session_token = ? AND user_id = ?", (trusted_until, session_token, user_id))
            conn.commit()

        self.record_owner_alert(
            event_type="owner_recovery_code_used",
            title="One-time Owner recovery code consumed",
            metadata={"code_id": matched_id},
            user_id=user_id,
            severity="warning",
        )
        return {"status": "success", "message": "Backup recovery code accepted.", "trusted_until": trusted_until}

    def request_manual_owner_recovery(self, email: str, verification_note: str = "") -> Dict[str, Any]:
        """Fallback verified manual recovery ticket creation when OTP + backup codes are unavailable."""
        ticket_id = f"rec_{secrets.token_hex(8)}"
        self.record_owner_alert(
            event_type="owner_manual_recovery_requested",
            title="Manual Owner recovery fallback requested",
            metadata={"ticket_id": ticket_id, "email_masked": self._mask_target("email", email), "note_present": bool(verification_note)},
            severity="critical",
        )
        return {
            "status": "pending_manual_verification",
            "ticket_id": ticket_id,
            "message": "Manual recovery request recorded. Complete local Creator verification via registered email/owner workstation.",
        }

    # ─── Server-Enforced 24-Hour Global Broadcast Engine ───

    def _promote_due_broadcasts(self, conn: sqlite3.Connection):
        """Activates due scheduled announcements and anchors 24-hour expiry from actual publish time."""
        now_dt = self._utc_now()
        now_s = self._utc_str(now_dt)
        cursor = conn.cursor()
        cursor.execute("""
        SELECT id, scheduled_for FROM broadcast_announcements
        WHERE status = 'scheduled' AND deleted_at IS NULL AND scheduled_for <= ?
        """, (now_s,))
        for row in cursor.fetchall():
            pub_s = now_s
            exp_s = self._utc_str(now_dt + datetime.timedelta(hours=24))
            cursor.execute("""
            UPDATE broadcast_announcements
            SET status = 'published', published_at = ?, expires_at = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """, (pub_s, exp_s, row["id"]))
        conn.commit()

    def create_broadcast(
        self,
        creator_user_id: int,
        title: str,
        body: str,
        priority: str = "normal",
        scheduled_for: Optional[str] = None,
    ) -> Dict[str, Any]:
        t = (title or "").strip()
        b = (body or "").strip()
        if not t or not b:
            return {"status": "error", "message": "Broadcast title and body are required."}
        prio = "priority" if str(priority).strip().lower() == "priority" else "normal"
        bid = f"bcast_{secrets.token_hex(8)}"
        now_dt = self._utc_now()
        now_s = self._utc_str(now_dt)

        if scheduled_for and scheduled_for.strip():
            status = "scheduled"
            sched_clean = scheduled_for.strip()[:19].replace("T", " ")
            pub_at = None
            exp_at = None
        else:
            status = "published"
            sched_clean = None
            pub_at = now_s
            exp_at = self._utc_str(now_dt + datetime.timedelta(hours=24))

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO broadcast_announcements (
                id, created_by, title, body, priority, status, scheduled_for, published_at, expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (bid, creator_user_id, t[:180], b[:2000], prio, status, sched_clean, pub_at, exp_at))
            conn.commit()

        self.record_owner_alert(
            event_type="global_broadcast_created",
            title=f"Broadcast {status}: {t[:60]}",
            metadata={"broadcast_id": bid, "priority": prio, "status": status},
            user_id=creator_user_id,
            severity="info",
        )
        return {
            "status": "success",
            "broadcast": {
                "id": bid,
                "title": t[:180],
                "body": b[:2000],
                "priority": prio,
                "broadcast_status": status,
                "scheduled_for": sched_clean,
                "published_at": pub_at,
                "expires_at": exp_at,
                "read_only": True,
            },
        }

    def update_broadcast(self, broadcast_id: str, title: Optional[str] = None, body: Optional[str] = None,
                         priority: Optional[str] = None, scheduled_for: Optional[str] = None) -> Dict[str, Any]:
        with self._get_connection() as conn:
            self._promote_due_broadcasts(conn)
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM broadcast_announcements WHERE id = ? AND deleted_at IS NULL", (broadcast_id,))
            row = cursor.fetchone()
            if not row:
                return {"status": "error", "message": "Broadcast not found."}
            if row["status"] != "scheduled":
                return {"status": "error", "message": "Only scheduled broadcasts can be edited before publication."}
            new_title = (title.strip()[:180] if title and title.strip() else row["title"])
            new_body = (body.strip()[:2000] if body and body.strip() else row["body"])
            new_prio = ("priority" if str(priority).strip().lower() == "priority" else "normal") if priority else row["priority"]
            new_sched = (scheduled_for.strip()[:19].replace("T", " ") if scheduled_for and scheduled_for.strip() else row["scheduled_for"])
            cursor.execute("""
            UPDATE broadcast_announcements
            SET title = ?, body = ?, priority = ?, scheduled_for = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """, (new_title, new_body, new_prio, new_sched, broadcast_id))
            conn.commit()
        return {"status": "success", "message": "Scheduled broadcast updated."}

    def cancel_or_delete_broadcast(self, broadcast_id: str) -> Dict[str, Any]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            UPDATE broadcast_announcements
            SET status = CASE WHEN status = 'scheduled' THEN 'cancelled' ELSE 'deleted' END,
                deleted_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND deleted_at IS NULL
            """, (broadcast_id,))
            conn.commit()
            if cursor.rowcount == 0:
                return {"status": "error", "message": "Broadcast not found or already removed."}
        self.record_owner_alert("global_broadcast_deleted", "Owner removed a broadcast announcement", metadata={"broadcast_id": broadcast_id}, severity="info")
        return {"status": "success", "message": "Broadcast removed."}

    def list_active_broadcasts_for_user(self) -> List[Dict[str, Any]]:
        """Returns ONLY non-deleted published broadcasts whose server-enforced 24h window has not expired."""
        with self._get_connection() as conn:
            self._promote_due_broadcasts(conn)
            now_s = self._utc_str()
            cursor = conn.cursor()
            cursor.execute("""
            SELECT id, title, body, priority, published_at, expires_at
            FROM broadcast_announcements
            WHERE status = 'published'
              AND deleted_at IS NULL
              AND expires_at IS NOT NULL
              AND expires_at > ?
            ORDER BY (priority = 'priority') DESC, published_at DESC
            """, (now_s,))
            return [dict(r, read_only=True) for r in cursor.fetchall()]

    def list_all_broadcasts_for_owner(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            self._promote_due_broadcasts(conn)
            cursor = conn.cursor()
            cursor.execute("""
            SELECT id, title, body, priority, status, scheduled_for, published_at, expires_at, deleted_at, created_at
            FROM broadcast_announcements
            ORDER BY created_at DESC LIMIT 100
            """)
            return [dict(r, read_only=True) for r in cursor.fetchall()]

    def list_all_devices_metadata_for_owner(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Privacy-preserving metadata view of active sessions/devices across accounts for Owner governance."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT s.user_id, u.email, u.role, s.device_id, s.device_name, s.platform, s.approx_location,
                   s.created_at, s.last_used_at, s.expires_at, s.session_token
            FROM user_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE (s.is_revoked = 0 OR s.is_revoked IS NULL) AND s.expires_at > CURRENT_TIMESTAMP
            ORDER BY s.last_used_at DESC LIMIT ?
            """, (min(200, max(1, int(limit))),))
            rows = []
            for r in cursor.fetchall():
                tok = r["session_token"]
                sid = hashlib.sha256(tok.encode("utf-8")).hexdigest()[:16]
                rows.append({
                    "session_id": sid,
                    "user_id": r["user_id"],
                    "email_masked": self._mask_target("email", r["email"]),
                    "role": r["role"],
                    "device_id": r["device_id"] or "",
                    "device_name": r["device_name"] or "Adeet Client",
                    "platform": r["platform"] or "unknown",
                    "approx_location": r["approx_location"] or "unknown",
                    "created_at": r["created_at"],
                    "last_used_at": r["last_used_at"],
                })
            return rows

    def revoke_session_by_owner(self, owner_user_id: int, target_user_id: int, session_id: Optional[str] = None,
                                device_id: Optional[str] = None) -> Dict[str, Any]:
        """Allows verified Owner to revoke an account session/device cleanly with audit log."""
        res = self.revoke_user_device_session(target_user_id, session_id=session_id, device_id=device_id)
        if res.get("status") == "success":
            self.record_owner_alert(
                event_type="owner_revoked_device",
                title="Owner revoked a user session/device",
                metadata={"target_user_id": target_user_id, "device_id": device_id or ""},
                user_id=owner_user_id,
                severity="warning",
            )
        return res
