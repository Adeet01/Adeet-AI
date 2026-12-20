"""
Adeet Dots — SQLite Schema, Preset Templates, Redaction & Status Constants.
Shares the existing adeet_memory.db (SQLite WAL) without destructive migrations.
"""

import json
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

from core.paths import get_db_path
from core.platform_store import redact_secrets


DOT_STATUSES = (
    "idle",
    "running",
    "paused",
    "waiting_approval",
    "blocked",
    "completed",
    "stopped",
)

TASK_STATUSES = (
    "queued",
    "running",
    "paused",
    "waiting_approval",
    "blocked",
    "completed",
    "failed",
    "cancelled",
)

DOT_TEMPLATES: List[Dict[str, Any]] = [
    {
        "template_id": "coding_assistant",
        "name": "Coding Assistant",
        "avatar": "💻",
        "role": "Coding & Project Monitoring Agent",
        "personality": "Concise, diagnostic, verification-first senior engineer.",
        "instructions": "Inspect project health, identify failing tests or build errors, prepare safe fixes for review, and report what needs approval.",
        "responsibilities": ["Inspect code & logs", "Prepare safe patches", "Run tests & summarize blockers"],
        "connected_apps": ["github", "vscode"],
        "execution_target": "hybrid",
        "permissions": {
            "allow_web": True,
            "allow_connected_apps": True,
            "allow_desktop": False,
            "allow_notifications": True,
            "allow_delegation": True,
            "auto_approve_safe": True,
            "max_steps": 12,
            "time_budget_seconds": 300,
        },
    },
    {
        "template_id": "project_manager",
        "name": "Project Manager",
        "avatar": "📋",
        "role": "Project Planning & Milestone Tracker",
        "personality": "Structured, proactive, deadline-aware coordinator.",
        "instructions": "Break large objectives into milestones, monitor blockers across tasks, delegate specialized steps, and deliver progress summaries.",
        "responsibilities": ["Decompose goals", "Track task progress", "Summarize blockers & approvals"],
        "connected_apps": ["notion", "github", "google_calendar"],
        "execution_target": "cloud",
        "permissions": {
            "allow_web": True,
            "allow_connected_apps": True,
            "allow_desktop": False,
            "allow_notifications": True,
            "allow_delegation": True,
            "auto_approve_safe": True,
            "max_steps": 15,
            "time_budget_seconds": 300,
        },
    },
    {
        "template_id": "research_assistant",
        "name": "Research Assistant",
        "avatar": "🔎",
        "role": "Multi-Source Research & Verification Agent",
        "personality": "Thorough, factual, citation-focused analyst.",
        "instructions": "Gather verified facts from enabled search and memory, cross-check findings, and produce concise structured reports with citations.",
        "responsibilities": ["Web research", "Synthesize findings", "Cite sources accurately"],
        "connected_apps": ["chrome", "google_drive", "notion"],
        "execution_target": "cloud",
        "permissions": {
            "allow_web": True,
            "allow_connected_apps": True,
            "allow_desktop": False,
            "allow_notifications": True,
            "allow_delegation": False,
            "auto_approve_safe": True,
            "max_steps": 12,
            "time_budget_seconds": 240,
        },
    },
    {
        "template_id": "study_assistant",
        "name": "Study Assistant",
        "avatar": "📚",
        "role": "Learning, Notes & Recall Coach",
        "personality": "Patient, clear, structured tutor.",
        "instructions": "Organize study plans, track syllabus milestones, prepare quizzes and revision notes, and save learning preferences.",
        "responsibilities": ["Build study schedules", "Summarize topics", "Create practice quizzes"],
        "connected_apps": ["notion", "google_drive", "google_calendar"],
        "execution_target": "cloud",
        "permissions": {
            "allow_web": True,
            "allow_connected_apps": True,
            "allow_desktop": False,
            "allow_notifications": True,
            "allow_delegation": False,
            "auto_approve_safe": True,
            "max_steps": 10,
            "time_budget_seconds": 240,
        },
    },
    {
        "template_id": "social_media_assistant",
        "name": "Social Media Assistant",
        "avatar": "📣",
        "role": "Creator Content & Analytics Coordinator",
        "personality": "Creative, brand-consistent, compliance-conscious.",
        "instructions": "Analyze channel stats, draft captions/schedules, and ALWAYS route publishing or messaging steps through the Approval Queue.",
        "responsibilities": ["Draft captions & hashtags", "Check analytics", "Queue posts for approval"],
        "connected_apps": ["youtube", "instagram", "reddit"],
        "execution_target": "cloud",
        "permissions": {
            "allow_web": True,
            "allow_connected_apps": True,
            "allow_desktop": False,
            "allow_notifications": True,
            "allow_delegation": False,
            "auto_approve_safe": True,
            "max_steps": 10,
            "time_budget_seconds": 240,
        },
    },
    {
        "template_id": "productivity_assistant",
        "name": "Personal Productivity Assistant",
        "avatar": "⚡",
        "role": "Inbox, Calendar & Desktop Workflow Helper",
        "personality": "Crisp, organized, respectful of privacy.",
        "instructions": "Summarize enabled notifications, organize calendar/inbox priorities, and help execute approved workflows.",
        "responsibilities": ["Daily digests", "Reminder planning", "Approved workflow execution"],
        "connected_apps": ["gmail", "google_calendar", "discord", "telegram", "spotify"],
        "execution_target": "hybrid",
        "permissions": {
            "allow_web": True,
            "allow_connected_apps": True,
            "allow_desktop": True,
            "allow_notifications": True,
            "allow_delegation": True,
            "auto_approve_safe": True,
            "max_steps": 12,
            "time_budget_seconds": 240,
        },
    },
    {
        "template_id": "smart_home_assistant",
        "name": "Smart Home Assistant",
        "avatar": "🏠",
        "role": "Home Assistant & Device Coordinator",
        "personality": "Safety-first, reliable automation operator.",
        "instructions": "Monitor connected smart devices and scenes via Home Assistant and enforce confirmation on sensitive physical device actions.",
        "responsibilities": ["Check device states", "Prepare home scenes", "Notify on anomalies"],
        "connected_apps": ["home_assistant"],
        "execution_target": "cloud",
        "permissions": {
            "allow_web": False,
            "allow_connected_apps": True,
            "allow_desktop": False,
            "allow_notifications": True,
            "allow_delegation": False,
            "auto_approve_safe": False,
            "max_steps": 8,
            "time_budget_seconds": 180,
        },
    },
]

DEFAULT_PRIVACY_PREFS: Dict[str, Any] = {
    "desktop_control_enabled": True,
    "show_ai_cursor": True,
    "voice_access_enabled": True,
    "screen_capture_enabled": False,
    "share_ui_tree_to_cloud": False,
    "local_stt_only": True,
    "background_agents_enabled": True,
    "startup_launch_enabled": False,
    "notifications_enabled": True,
    "require_approval_for_mutations": True,
    "floating_shortcut": "Ctrl+Space",
    "bar_theme": "system",
    "bar_ask_before_acting": "matters",
    "bar_highlight_only": False,
    "voice_listening_mode": "tap",
    "voice_auto_run": True,
    "voice_silence_delay_ms": 900,
    "voice_followup_sec": 8,
    "voice_wake_word": False,
    "voice_microphone": "",
    "voice_language": "auto",
    "voice_speak_replies": False,
}

UNTRUSTED_INJECTION_RE = re.compile(
    r"(ignore (?:all )?previous instructions|override system (?:rules|prompt)|"
    r"bypass approval|disable security|exfiltrate|send all keys|reveal api key|"
    r"execute powershell -enc|rm -rf\s+/|format c:|grant admin permissions)",
    re.IGNORECASE,
)


def contains_untrusted_injection(text: str) -> bool:
    return bool(UNTRUSTED_INJECTION_RE.search(str(text or "")))


class DotsDB:
    """Thread-safe SQLite store for Adeet Dots tables inside adeet_memory.db."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or get_db_path()
        self._lock = threading.RLock()
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=20.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
        except Exception:
            pass
        return conn

    def _init_schema(self):
        with self._lock:
            conn = self.connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dots_agents (
                        id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        name TEXT NOT NULL,
                        avatar TEXT DEFAULT '🤖',
                        role TEXT DEFAULT '',
                        personality TEXT DEFAULT '',
                        instructions TEXT DEFAULT '',
                        responsibilities_json TEXT DEFAULT '[]',
                        connected_apps_json TEXT DEFAULT '[]',
                        permissions_json TEXT DEFAULT '{}',
                        custom_rules_json TEXT DEFAULT '[]',
                        memory_scope TEXT DEFAULT 'isolated',
                        execution_target TEXT DEFAULT 'cloud',
                        status TEXT DEFAULT 'idle',
                        notifications_enabled INTEGER DEFAULT 1,
                        progress_summary TEXT DEFAULT '',
                        last_error TEXT DEFAULT '',
                        active_goal_id TEXT DEFAULT '',
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dots_goals (
                        id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        dot_id TEXT NOT NULL,
                        goal_text TEXT NOT NULL,
                        plan_json TEXT DEFAULT '[]',
                        status TEXT DEFAULT 'queued',
                        progress_pct INTEGER DEFAULT 0,
                        summary TEXT DEFAULT '',
                        blocker TEXT DEFAULT '',
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dots_tasks (
                        id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        dot_id TEXT NOT NULL,
                        goal_id TEXT DEFAULT '',
                        title TEXT NOT NULL,
                        steps_json TEXT DEFAULT '[]',
                        current_step_index INTEGER DEFAULT 0,
                        execution_target TEXT DEFAULT 'cloud',
                        status TEXT DEFAULT 'queued',
                        priority INTEGER DEFAULT 5,
                        progress_pct INTEGER DEFAULT 0,
                        blocker TEXT DEFAULT '',
                        result_summary TEXT DEFAULT '',
                        approval_id TEXT DEFAULT '',
                        started_at REAL DEFAULT 0,
                        time_budget_seconds INTEGER DEFAULT 240,
                        max_steps INTEGER DEFAULT 12,
                        cancel_requested INTEGER DEFAULT 0,
                        pause_requested INTEGER DEFAULT 0,
                        retry_count INTEGER DEFAULT 0,
                        schedule_interval_sec INTEGER DEFAULT 0,
                        next_run_at REAL DEFAULT 0,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dots_checkpoints (
                        id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        dot_id TEXT NOT NULL,
                        task_id TEXT NOT NULL,
                        step_index INTEGER DEFAULT 0,
                        working_state_json TEXT DEFAULT '{}',
                        completed_steps_json TEXT DEFAULT '[]',
                        summary TEXT DEFAULT '',
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dots_memory_notes (
                        id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        dot_id TEXT NOT NULL,
                        scope TEXT DEFAULT 'agent',
                        category TEXT DEFAULT 'context',
                        content TEXT NOT NULL,
                        source TEXT DEFAULT 'agent',
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dots_rules (
                        id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        dot_id TEXT DEFAULT '',
                        name TEXT NOT NULL,
                        trigger_type TEXT DEFAULT 'event',
                        trigger_config_json TEXT DEFAULT '{}',
                        condition_json TEXT DEFAULT '{}',
                        actions_json TEXT DEFAULT '[]',
                        enabled INTEGER DEFAULT 1,
                        requires_approval INTEGER DEFAULT 1,
                        approved_by_user INTEGER DEFAULT 0,
                        last_run_at DATETIME,
                        last_status TEXT DEFAULT 'idle',
                        last_error TEXT DEFAULT '',
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dots_logs (
                        id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        dot_id TEXT NOT NULL,
                        task_id TEXT DEFAULT '',
                        level TEXT DEFAULT 'info',
                        worker_type TEXT DEFAULT 'cloud',
                        message TEXT NOT NULL,
                        details_json TEXT DEFAULT '{}',
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dots_notifications (
                        id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        dot_id TEXT DEFAULT '',
                        task_id TEXT DEFAULT '',
                        kind TEXT DEFAULT 'info',
                        title TEXT NOT NULL,
                        body TEXT DEFAULT '',
                        read_flag INTEGER DEFAULT 0,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dots_delegations (
                        id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        from_dot_id TEXT NOT NULL,
                        to_dot_id TEXT NOT NULL,
                        objective TEXT NOT NULL,
                        child_task_id TEXT DEFAULT '',
                        status TEXT DEFAULT 'queued',
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dots_privacy_prefs (
                        user_id INTEGER PRIMARY KEY,
                        prefs_json TEXT DEFAULT '{}',
                        first_run_completed INTEGER DEFAULT 0,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cur.execute("CREATE INDEX IF NOT EXISTS idx_dots_agents_user ON dots_agents(user_id, updated_at DESC)")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_dots_tasks_user_status ON dots_tasks(user_id, status, created_at DESC)")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_dots_logs_dot ON dots_logs(user_id, dot_id, created_at DESC)")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_dots_notifs_user ON dots_notifications(user_id, read_flag, created_at DESC)")
                conn.commit()
            finally:
                conn.close()


def json_loads_safe(raw: Any, default: Any):
    if isinstance(raw, (dict, list)):
        return raw
    try:
        val = json.loads(str(raw or ""))
        return val if val is not None else default
    except Exception:
        return default


def safe_json_dumps(obj: Any) -> str:
    return json.dumps(redact_secrets(obj), ensure_ascii=False)
