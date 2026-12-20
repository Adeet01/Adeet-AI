"""
Persistent Rate Limiter backed by SQLite database.
Tracks request timestamps per IP and Action so that rate limits survive application restarts.
"""

import time
import sqlite3
from typing import Tuple


def init_rate_limit_table(conn: sqlite3.Connection):
    conn.execute("""
    CREATE TABLE IF NOT EXISTS rate_limits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL,
        timestamp REAL NOT NULL
    )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rate_limits_key ON rate_limits(key, timestamp)")
    conn.commit()


def check_rate_limit(conn: sqlite3.Connection, key: str, max_requests: int, window_seconds: int) -> Tuple[bool, int]:
    """
    Returns (is_allowed, retry_after_seconds).
    Prunes records older than window_seconds.
    """
    now = time.time()
    cutoff = now - window_seconds

    cursor = conn.cursor()
    # Prune old records
    cursor.execute("DELETE FROM rate_limits WHERE key = ? AND timestamp < ?", (key, cutoff))

    # Count recent requests
    cursor.execute("SELECT count(*) FROM rate_limits WHERE key = ? AND timestamp >= ?", (key, cutoff))
    count = cursor.fetchone()[0]

    if count >= max_requests:
        # Find oldest in window to compute retry after
        cursor.execute("SELECT timestamp FROM rate_limits WHERE key = ? AND timestamp >= ? ORDER BY timestamp ASC LIMIT 1", (key, cutoff))
        oldest = cursor.fetchone()[0]
        retry_after = max(1, int(oldest + window_seconds - now))
        conn.commit()
        return False, retry_after

    # Record request
    cursor.execute("INSERT INTO rate_limits (key, timestamp) VALUES (?, ?)", (key, now))
    conn.commit()
    return True, 0
