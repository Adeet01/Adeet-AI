"""
SQLite Persistent Storage & Local Cache Engine
Persistent local storage for conversation sessions, web scraping cache,
API responses, system events, and permanent memory storage.
"""

import os
import json
import sqlite3
import datetime
from typing import Dict, Any, List, Optional

try:
    from core.paths import get_db_path
    DB_PATH = get_db_path()
except Exception:
    DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "adeet_memory.db")


class LocalStorageEngine:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._init_schema()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # 1. Permanent Knowledge & Memory Store
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_store (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                key TEXT UNIQUE NOT NULL,
                value TEXT NOT NULL,
                metadata TEXT,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)

            # 2. Web Scraping & URL Cache
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS web_cache (
                url TEXT PRIMARY KEY,
                title TEXT,
                clean_text TEXT,
                media_json TEXT,
                links_json TEXT,
                scraped_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)

            # 3. HTTP / API Request Log & Response Cache
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS api_cache (
                endpoint_key TEXT PRIMARY KEY,
                method TEXT,
                response_data TEXT,
                status_code INTEGER,
                cached_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)

            # 4. Chat History & Dialogue Archive
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS chat_archive (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                role TEXT,
                content TEXT,
                mode TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """)

            conn.commit()

    # ─── Knowledge & Key-Value Operations ───

    def set_memory(self, category: str, key: str, value: Any, metadata: Optional[Dict[str, Any]] = None):
        val_str = json.dumps(value) if isinstance(value, (dict, list)) else str(value)
        meta_str = json.dumps(metadata or {})
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO knowledge_store (category, key, value, metadata, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET
                category=excluded.category,
                value=excluded.value,
                metadata=excluded.metadata,
                updated_at=CURRENT_TIMESTAMP
            """, (category, key, val_str, meta_str))
            conn.commit()

    def get_memory(self, key: str) -> Optional[Any]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM knowledge_store WHERE key = ?", (key,))
            row = cursor.fetchone()
            if row:
                try:
                    return json.loads(row["value"])
                except Exception:
                    return row["value"]
            return None

    def list_memories(self, category: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if category:
                cursor.execute("SELECT * FROM knowledge_store WHERE category = ? ORDER BY updated_at DESC LIMIT ?", (category, limit))
            else:
                cursor.execute("SELECT * FROM knowledge_store ORDER BY updated_at DESC LIMIT ?", (limit,))
            rows = cursor.fetchall()
            return [dict(r) for r in rows]

    # ─── Web Scraping Cache ───

    def cache_scraped_page(self, url: str, data: Dict[str, Any]):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO web_cache (url, title, clean_text, media_json, links_json, scraped_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(url) DO UPDATE SET
                title=excluded.title,
                clean_text=excluded.clean_text,
                media_json=excluded.media_json,
                links_json=excluded.links_json,
                scraped_at=CURRENT_TIMESTAMP
            """, (
                url,
                data.get("title", ""),
                data.get("text", "")[:35000],
                json.dumps(data.get("media", [])),
                json.dumps(data.get("links", []))
            ))
            conn.commit()

    def get_cached_page(self, url: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM web_cache WHERE url = ?", (url,))
            row = cursor.fetchone()
            if row:
                return {
                    "url": row["url"],
                    "title": row["title"],
                    "text": row["clean_text"],
                    "media": json.loads(row["media_json"] or "[]"),
                    "links": json.loads(row["links_json"] or "[]"),
                    "scraped_at": row["scraped_at"],
                    "cached": True
                }
            return None

    # ─── Chat Dialogue Archive ───

    def archive_chat_message(self, session_id: str, role: str, content: str, mode: str = "normal"):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO chat_archive (session_id, role, content, mode, created_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (session_id, role, content, mode))
            conn.commit()

    def get_recent_chat_archive(self, session_id: Optional[str] = None, limit: int = 30) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if session_id:
                cursor.execute("SELECT * FROM chat_archive WHERE session_id = ? ORDER BY id DESC LIMIT ?", (session_id, limit))
            else:
                cursor.execute("SELECT * FROM chat_archive ORDER BY id DESC LIMIT ?", (limit,))
            rows = cursor.fetchall()
            return [dict(r) for r in reversed(rows)]
