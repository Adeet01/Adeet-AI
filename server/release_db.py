"""
ADEET AI — OFFICIAL RELEASE & UPDATE DATABASE ENGINE
Provides SQLite relational persistence for application releases, files, download telemetry,
audit logs, and update events with full ACID transaction support.
"""

import os
import sqlite3
import hashlib
import time
from typing import Dict, List, Optional, Tuple, Any

DB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
DEFAULT_DB_PATH = os.path.join(DB_DIR, "releases.db")

CANONICAL_CREATOR_EMAIL = "kumaradeet22@gmail.com"
CANONICAL_CREATOR_ID = 11
CANONICAL_CREATOR_NAME = "Adeet — Creator"


class ReleaseDatabase:
    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = db_path
        dirname = os.path.dirname(self.db_path)
        if dirname:
            os.makedirs(dirname, exist_ok=True)
        self._init_schema()

    def get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # 1. Users Table (Aligned with core identity)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                is_creator INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)

            # 2. Creator Permissions
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS creator_permissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                permission TEXT NOT NULL,
                granted_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)

            # 3. Application Releases
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS application_releases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                version TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                release_notes TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft', -- draft, published, withdrawn
                is_mandatory INTEGER DEFAULT 0,
                min_supported_version TEXT DEFAULT '1.0.0',
                published_at DATETIME,
                creator_id INTEGER NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (creator_id) REFERENCES users(id)
            )
            """)

            # 4. Release Platforms
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS release_platforms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform_key TEXT UNIQUE NOT NULL, -- windows, macos, android
                display_name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'available', -- available, coming_soon, deprecated
                icon TEXT NOT NULL
            )
            """)

            # 5. Release Files
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS release_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                release_id INTEGER NOT NULL,
                platform TEXT NOT NULL, -- windows, macos, android
                arch TEXT NOT NULL,     -- x64, arm64, universal
                filename TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                sha256_hash TEXT NOT NULL,
                download_url TEXT NOT NULL,
                storage_provider TEXT DEFAULT 'local', -- local, s3, r2, github
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (release_id) REFERENCES application_releases(id) ON DELETE CASCADE,
                UNIQUE (release_id, platform, arch)
            )
            """)

            # 6. Download Telemetry Events
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS download_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                release_file_id INTEGER NOT NULL,
                platform TEXT NOT NULL,
                arch TEXT NOT NULL,
                ip_hash TEXT NOT NULL,
                user_agent TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (release_file_id) REFERENCES release_files(id) ON DELETE CASCADE
            )
            """)

            # 7. Publishing Audit Logs
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS publishing_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                release_id INTEGER,
                details TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (creator_id) REFERENCES users(id)
            )
            """)

            # 8. Update Check Events
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS update_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                current_version TEXT NOT NULL,
                platform TEXT NOT NULL,
                arch TEXT NOT NULL,
                ip_hash TEXT NOT NULL,
                update_offered INTEGER DEFAULT 0,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)

            # Indices
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_releases_status ON application_releases(status, published_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_files_rel_plat ON release_files(release_id, platform, arch)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_downloads_plat ON download_events(platform, timestamp)")

            # Seed default platforms
            platforms = [
                ("windows", "Windows", "available", "⊞"),
                ("macos", "macOS", "coming_soon", ""),
                ("android", "Android", "coming_soon", "🤖")
            ]
            for p_key, p_name, p_status, p_icon in platforms:
                cursor.execute("""
                INSERT OR IGNORE INTO release_platforms (platform_key, display_name, status, icon)
                VALUES (?, ?, ?, ?)
                """, (p_key, p_name, p_status, p_icon))

            # Seed Canonical Creator (User ID 11)
            cursor.execute("""
            INSERT OR IGNORE INTO users (id, email, name, role, is_creator)
            VALUES (?, ?, ?, 'creator', 1)
            """, (CANONICAL_CREATOR_ID, CANONICAL_CREATOR_EMAIL, CANONICAL_CREATOR_NAME))

            conn.commit()

    # --- Query Methods ---

    def get_latest_update(self, platform: str, arch: str, current_version: str) -> Dict[str, Any]:
        """Returns authoritative update information for client applications."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            # Fetch latest published release for platform and arch
            query = """
            SELECT r.id, r.version, r.title, r.release_notes, r.is_mandatory, r.min_supported_version,
                   f.filename, f.file_size, f.sha256_hash, f.download_url
            FROM application_releases r
            JOIN release_files f ON r.id = f.release_id
            WHERE r.status = 'published' AND f.platform = ? AND (f.arch = ? OR f.arch = 'universal')
            ORDER BY r.published_at DESC, r.id DESC
            LIMIT 1
            """
            cursor.execute(query, (platform.lower(), arch.lower()))
            row = cursor.fetchone()

            if not row:
                return {
                    "available": False,
                    "platform": platform,
                    "arch": arch,
                    "message": "No published release found for this platform and architecture."
                }

            latest_version = row["version"]
            # Semver comparison
            is_newer = self._compare_versions(latest_version, current_version) > 0

            return {
                "available": is_newer,
                "latest_version": latest_version,
                "current_version": current_version,
                "title": row["title"],
                "release_notes": row["release_notes"],
                "download_url": row["download_url"],
                "filename": row["filename"],
                "file_size": row["file_size"],
                "sha256": row["sha256_hash"],
                "mandatory": bool(row["is_mandatory"]),
                "minimum_supported_version": row["min_supported_version"]
            }

    def list_published_releases(self, platform: Optional[str] = None) -> List[Dict[str, Any]]:
        """Lists all published releases with file metadata."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            query = """
            SELECT r.id, r.version, r.title, r.release_notes, r.is_mandatory, r.published_at,
                   f.id as file_id, f.platform, f.arch, f.filename, f.file_size, f.sha256_hash, f.download_url
            FROM application_releases r
            LEFT JOIN release_files f ON r.id = f.release_id
            WHERE r.status = 'published'
            """
            params = []
            if platform:
                query += " AND f.platform = ?"
                params.append(platform.lower())
            query += " ORDER BY r.published_at DESC"

            cursor.execute(query, params)
            rows = cursor.fetchall()

            releases = {}
            for r in rows:
                rid = r["id"]
                if rid not in releases:
                    releases[rid] = {
                        "id": rid,
                        "version": r["version"],
                        "title": r["title"],
                        "release_notes": r["release_notes"],
                        "is_mandatory": bool(r["is_mandatory"]),
                        "published_at": r["published_at"],
                        "files": []
                    }
                if r["file_id"]:
                    releases[rid]["files"].append({
                        "file_id": r["file_id"],
                        "platform": r["platform"],
                        "arch": r["arch"],
                        "filename": r["filename"],
                        "file_size": r["file_size"],
                        "sha256": r["sha256_hash"],
                        "download_url": r["download_url"]
                    })
            return list(releases.values())

    def get_release_by_id(self, release_id: int) -> Optional[Dict[str, Any]]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM application_releases WHERE id = ?", (release_id,))
            rel = cursor.fetchone()
            if not rel:
                return None
            result = dict(rel)
            cursor.execute("SELECT * FROM release_files WHERE release_id = ?", (release_id,))
            result["files"] = [dict(f) for f in cursor.fetchall()]
            return result

    def create_release(self, version: str, title: str, release_notes: str, creator_id: int,
                       is_mandatory: bool = False, min_version: str = "1.0.0") -> Tuple[bool, Any]:
        """Creates a new release record in draft status."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("""
                INSERT INTO application_releases (version, title, release_notes, is_mandatory, min_supported_version, creator_id, status)
                VALUES (?, ?, ?, ?, ?, ?, 'draft')
                """, (version.strip(), title.strip(), release_notes.strip(), 1 if is_mandatory else 0, min_version.strip(), creator_id))
                release_id = cursor.lastrowid
                self._log_audit(cursor, creator_id, "CREATE_RELEASE_DRAFT", release_id, f"Created draft v{version}")
                conn.commit()
                return True, release_id
            except sqlite3.IntegrityError as e:
                return False, f"Release version already exists: {str(e)}"

    def add_release_file(self, release_id: int, platform: str, arch: str, filename: str,
                         file_size: int, sha256_hash: str, download_url: str,
                         storage_provider: str = "local") -> Tuple[bool, Any]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("""
                INSERT OR REPLACE INTO release_files (release_id, platform, arch, filename, file_size, sha256_hash, download_url, storage_provider)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (release_id, platform.lower(), arch.lower(), filename, file_size, sha256_hash, download_url, storage_provider))
                file_id = cursor.lastrowid
                conn.commit()
                return True, file_id
            except Exception as e:
                return False, str(e)

    def publish_release(self, release_id: int, creator_id: int) -> Tuple[bool, str]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            # Verify files exist
            cursor.execute("SELECT count(*) FROM release_files WHERE release_id = ?", (release_id,))
            if cursor.fetchone()[0] == 0:
                return False, "Cannot publish release without at least one application build file attached."

            cursor.execute("""
            UPDATE application_releases 
            SET status = 'published', published_at = CURRENT_TIMESTAMP 
            WHERE id = ? AND creator_id = ?
            """, (release_id, creator_id))

            if cursor.rowcount == 0:
                return False, "Release not found or unauthorized."

            self._log_audit(cursor, creator_id, "PUBLISH_RELEASE", release_id, f"Published release ID {release_id}")
            conn.commit()
            return True, "Release successfully published."

    def withdraw_release(self, release_id: int, creator_id: int) -> Tuple[bool, str]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT status FROM application_releases WHERE id = ? AND creator_id = ?", (release_id, creator_id))
            row = cursor.fetchone()
            if not row:
                return False, "Release not found or unauthorized."
            if row[0] != "published":
                return False, f"Cannot withdraw release in '{row[0]}' state; only published releases can be withdrawn."
            cursor.execute("""
            UPDATE application_releases 
            SET status = 'withdrawn' 
            WHERE id = ? AND creator_id = ?
            """, (release_id, creator_id))
            if cursor.rowcount == 0:
                return False, "Release not found or unauthorized."
            self._log_audit(cursor, creator_id, "WITHDRAW_RELEASE", release_id, f"Withdrew release ID {release_id}")
            conn.commit()
            return True, "Release marked as withdrawn."

    def record_download(self, file_id: int, platform: str, arch: str, ip: str, user_agent: str):
        ip_hash = hashlib.sha256(ip.encode("utf-8")).hexdigest()[:16]
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO download_events (release_file_id, platform, arch, ip_hash, user_agent)
            VALUES (?, ?, ?, ?, ?)
            """, (file_id, platform.lower(), arch.lower(), ip_hash, user_agent[:255] if user_agent else ""))
            conn.commit()

    def record_update_check(self, current_version: str, platform: str, arch: str, ip: str, update_offered: bool):
        ip_hash = hashlib.sha256(ip.encode("utf-8")).hexdigest()[:16]
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO update_events (current_version, platform, arch, ip_hash, update_offered)
            VALUES (?, ?, ?, ?, ?)
            """, (current_version, platform.lower(), arch.lower(), ip_hash, 1 if update_offered else 0))
            conn.commit()

    def get_dashboard_stats(self) -> Dict[str, Any]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            # Total downloads
            cursor.execute("SELECT count(*) FROM download_events")
            total_dl = cursor.fetchone()[0]

            # Downloads per platform
            cursor.execute("SELECT platform, count(*) as count FROM download_events GROUP BY platform")
            by_platform = {row["platform"]: row["count"] for row in cursor.fetchall()}

            # Published releases count
            cursor.execute("SELECT count(*) FROM application_releases WHERE status = 'published'")
            published_releases = cursor.fetchone()[0]

            # Latest published release
            cursor.execute("SELECT version, title, published_at FROM application_releases WHERE status = 'published' ORDER BY published_at DESC LIMIT 1")
            latest = cursor.fetchone()
            latest_info = dict(latest) if latest else None

            # Total update checks
            cursor.execute("SELECT count(*) FROM update_events")
            total_update_checks = cursor.fetchone()[0]

            # Recent audit logs
            cursor.execute("SELECT action, release_id, details, timestamp FROM publishing_logs ORDER BY timestamp DESC LIMIT 10")
            recent_logs = [dict(row) for row in cursor.fetchall()]

            # Platform statuses
            cursor.execute("SELECT platform_key, display_name, status, icon FROM release_platforms")
            platforms = [dict(row) for row in cursor.fetchall()]

            return {
                "total_downloads": total_dl,
                "platform_downloads": {
                    "windows": by_platform.get("windows", 0),
                    "macos": by_platform.get("macos", 0),
                    "android": by_platform.get("android", 0)
                },
                "published_releases_count": published_releases,
                "latest_release": latest_info,
                "total_update_checks": total_update_checks,
                "recent_activity": recent_logs,
                "platform_support": platforms
            }

    def _log_audit(self, cursor: sqlite3.Cursor, creator_id: int, action: str, release_id: Optional[int], details: str):
        cursor.execute("""
        INSERT INTO publishing_logs (creator_id, action, release_id, details)
        VALUES (?, ?, ?, ?)
        """, (creator_id, action, release_id, details))

    @staticmethod
    def _compare_versions(v1: str, v2: str) -> int:
        """Compares two semver strings: returns 1 if v1 > v2, -1 if v1 < v2, 0 if equal."""
        def parse(v):
            parts = []
            for p in v.strip().lstrip("v").split("."):
                try:
                    parts.append(int(p))
                except ValueError:
                    parts.append(0)
            while len(parts) < 3:
                parts.append(0)
            return parts[:3]
        p1 = parse(v1)
        p2 = parse(v2)
        if p1 > p2:
            return 1
        elif p1 < p2:
            return -1
        return 0
