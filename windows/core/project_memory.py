"""
Adeet AI — Persistent Project Memory & Development Continuation
Maintains structured tracking of project state across sessions:
- Project architecture and directory locations
- Requirements, completed milestones, and pending tasks
- Build logs, test verification records, and known issues
- Zero secret storage policy (never persists API keys, passwords, or tokens)
"""

import os
import json
import sqlite3
import time
from typing import Dict, Any, List, Optional
from core.paths import get_db_path

class ProjectMemory:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or get_db_path()
        self._init_schema()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self):
        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS project_memory (
                    project_name TEXT PRIMARY KEY,
                    project_dir TEXT NOT NULL,
                    tech_stack TEXT,
                    requirements TEXT,
                    implemented_features TEXT,
                    pending_tasks TEXT,
                    known_errors TEXT,
                    last_build_status TEXT,
                    last_test_results TEXT,
                    created_at TEXT,
                    updated_at TEXT
                )
            """)
            conn.commit()

    def save_project(self, project_name: str, project_dir: str,
                     tech_stack: str = "python",
                     requirements: str = "",
                     implemented_features: Optional[List[str]] = None,
                     pending_tasks: Optional[List[str]] = None,
                     known_errors: Optional[List[str]] = None,
                     last_build_status: str = "pending",
                     last_test_results: str = "") -> Dict[str, Any]:
        """Saves or updates state for an active development project."""
        now_str = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
        features_json = json.dumps(implemented_features or [])
        tasks_json = json.dumps(pending_tasks or [])
        errors_json = json.dumps(known_errors or [])

        with self._get_connection() as conn:
            conn.execute("""
                INSERT INTO project_memory (
                    project_name, project_dir, tech_stack, requirements,
                    implemented_features, pending_tasks, known_errors,
                    last_build_status, last_test_results, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_name) DO UPDATE SET
                    project_dir = excluded.project_dir,
                    tech_stack = excluded.tech_stack,
                    requirements = excluded.requirements,
                    implemented_features = excluded.implemented_features,
                    pending_tasks = excluded.pending_tasks,
                    known_errors = excluded.known_errors,
                    last_build_status = excluded.last_build_status,
                    last_test_results = excluded.last_test_results,
                    updated_at = excluded.updated_at
            """, (
                project_name, os.path.abspath(project_dir), tech_stack, requirements,
                features_json, tasks_json, errors_json,
                last_build_status, last_test_results, now_str, now_str
            ))
            conn.commit()

        return {
            "status": "success",
            "project_name": project_name,
            "project_dir": os.path.abspath(project_dir),
            "updated_at": now_str
        }

    def get_project(self, name_or_dir: str) -> Optional[Dict[str, Any]]:
        """Retrieves project state by project name or matching directory."""
        query = (name_or_dir or "").strip()
        norm_dir = os.path.abspath(query)

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM project_memory 
                WHERE project_name = ? OR project_dir = ? OR LOWER(project_name) = LOWER(?)
            """, (query, norm_dir, query))
            row = cursor.fetchone()
            if not row:
                return None

            return {
                "project_name": row["project_name"],
                "project_dir": row["project_dir"],
                "tech_stack": row["tech_stack"],
                "requirements": row["requirements"],
                "implemented_features": json.loads(row["implemented_features"] or "[]"),
                "pending_tasks": json.loads(row["pending_tasks"] or "[]"),
                "known_errors": json.loads(row["known_errors"] or "[]"),
                "last_build_status": row["last_build_status"],
                "last_test_results": row["last_test_results"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"]
            }

    def list_projects(self) -> List[Dict[str, Any]]:
        """Lists all registered development projects ordered by recency."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT project_name, project_dir, tech_stack, last_build_status, updated_at FROM project_memory ORDER BY updated_at DESC, rowid DESC")
            return [dict(r) for r in cursor.fetchall()]

    def get_latest_project(self) -> Optional[Dict[str, Any]]:
        """Returns the most recently modified existing project for seamless continuation."""
        projects = self.list_projects()
        if not projects:
            return None
        for proj in projects:
            if proj.get("project_dir") and os.path.isdir(proj["project_dir"]):
                return self.get_project(proj["project_name"])
        return self.get_project(projects[0]["project_name"])

    def mark_feature_completed(self, project_name: str, feature: str) -> bool:
        """Transfers a task from pending_tasks to implemented_features."""
        proj = self.get_project(project_name)
        if not proj:
            return False

        implemented = proj["implemented_features"]
        pending = proj["pending_tasks"]

        if feature not in implemented:
            implemented.append(feature)
        pending = [t for t in pending if t != feature]

        self.save_project(
            project_name=proj["project_name"],
            project_dir=proj["project_dir"],
            tech_stack=proj["tech_stack"],
            requirements=proj["requirements"],
            implemented_features=implemented,
            pending_tasks=pending,
            known_errors=proj["known_errors"],
            last_build_status=proj["last_build_status"],
            last_test_results=proj["last_test_results"]
        )
        return True
