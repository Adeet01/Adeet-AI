"""
Adeet Dots — Per-Agent Memory Bridge.
Connects Adeet Dots directly to Adeet AI's UniversalMemoryEngine and per-Dot
working/progress memory inside SQLite, strictly isolated by user_id and dot_id,
with secret scrubbing and user-editable/deletable context entries.
"""

import uuid
from typing import Any, Dict, List, Optional

from core.dots.models import DotsDB, redact_secrets
from core.universal_memory import contains_sensitive_secret


class DotMemoryBridge:
    def __init__(self, db: DotsDB, universal_memory=None):
        self.db = db
        self.universal_memory = universal_memory

    def add_note(
        self,
        user_id: int,
        dot_id: str,
        content: str,
        category: str = "context",
        scope: str = "agent",
        source: str = "user",
    ) -> Dict[str, Any]:
        clean = redact_secrets(str(content or "").strip())
        if not clean:
            return {"status": "error", "message": "Memory content cannot be empty."}
        blocked, reason = contains_sensitive_secret(clean)
        if blocked:
            return {
                "status": "rejected",
                "code": "SENSITIVE_SECRET_BLOCKED",
                "message": f"Refused to retain sensitive credential/secret ({reason}) in agent memory.",
            }
        nid = f"dmem_{uuid.uuid4().hex[:10]}"
        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO dots_memory_notes (id, user_id, dot_id, scope, category, content, source)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (nid, int(user_id), str(dot_id), str(scope or "agent"), str(category or "context"), clean[:2000], str(source or "user")),
            )
            conn.commit()
        finally:
            conn.close()
        return {"status": "success", "id": nid, "content": clean[:2000], "category": category, "scope": scope}

    def update_note(self, user_id: int, dot_id: str, note_id: str, content: str) -> Dict[str, Any]:
        clean = redact_secrets(str(content or "").strip())
        if not clean:
            return {"status": "error", "message": "Updated memory content cannot be empty."}
        blocked, reason = contains_sensitive_secret(clean)
        if blocked:
            return {"status": "rejected", "code": "SENSITIVE_SECRET_BLOCKED", "message": f"Refused sensitive content ({reason})."}
        conn = self.db.connect()
        try:
            cur = conn.execute(
                "UPDATE dots_memory_notes SET content = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ? AND dot_id = ?",
                (clean[:2000], str(note_id), int(user_id), str(dot_id)),
            )
            conn.commit()
            if cur.rowcount == 0:
                return {"status": "error", "message": "Memory entry not found."}
        finally:
            conn.close()
        return {"status": "success", "id": note_id, "content": clean[:2000]}

    def delete_note(self, user_id: int, dot_id: str, note_id: str) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            cur = conn.execute(
                "DELETE FROM dots_memory_notes WHERE id = ? AND user_id = ? AND dot_id = ?",
                (str(note_id), int(user_id), str(dot_id)),
            )
            conn.commit()
            if cur.rowcount == 0:
                return {"status": "error", "message": "Memory entry not found."}
        finally:
            conn.close()
        return {"status": "success", "deleted_id": note_id}

    def list_dot_notes(self, user_id: int, dot_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                """
                SELECT id, dot_id, scope, category, content, source, created_at, updated_at
                FROM dots_memory_notes
                WHERE user_id = ? AND dot_id = ?
                ORDER BY updated_at DESC, created_at DESC
                LIMIT ?
                """,
                (int(user_id), str(dot_id), max(1, min(200, int(limit or 50)))),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def retrieve_dot_context(
        self,
        user_id: int,
        dot: Dict[str, Any],
        query: str = "",
        limit: int = 8,
    ) -> Dict[str, Any]:
        dot_id = str(dot.get("id") or "")
        dot_notes = self.list_dot_notes(user_id, dot_id, limit=limit)

        # Controlled access to user-wide UniversalMemoryEngine based on dot.memory_scope
        memory_scope = str(dot.get("memory_scope") or "isolated").lower()
        shared_items: List[Dict[str, Any]] = []
        if self.universal_memory is not None and memory_scope in ("project", "shared_user"):
            try:
                res = self.universal_memory.retrieve_context(
                    user_id=int(user_id),
                    query=query or dot.get("role") or dot.get("name") or "",
                    conversation_id=f"dot_{dot_id}",
                    max_items=6,
                )
                for item in (res.get("memories") or []):
                    layer = str(item.get("layer") or item.get("category") or "").lower()
                    if memory_scope == "project" and layer not in ("project", "semantic", "procedural"):
                        continue
                    shared_items.append(
                        {
                            "id": item.get("id"),
                            "layer": layer,
                            "content": item.get("content"),
                            "confidence": item.get("confidence"),
                        }
                    )
            except Exception:
                pass

        return {
            "dot_id": dot_id,
            "memory_scope": memory_scope,
            "instructions": dot.get("instructions") or "",
            "progress_summary": dot.get("progress_summary") or "",
            "agent_notes": dot_notes,
            "shared_user_context": shared_items,
            "note": "Persistent retrieval memory across all AI providers (no model-weight training claimed).",
        }

    def format_prompt_context(self, user_id: int, dot: Dict[str, Any], query: str = "") -> str:
        ctx = self.retrieve_dot_context(user_id, dot, query=query)
        parts = [
            f"[ADEET DOT AGENT PROFILE] Name: {dot.get('name')} | Role: {dot.get('role')} | Target: {dot.get('execution_target')}",
        ]
        if ctx["instructions"]:
            parts.append(f"[AGENT INSTRUCTIONS] {ctx['instructions']}")
        if ctx["progress_summary"]:
            parts.append(f"[PREVIOUS PROGRESS SUMMARY] {ctx['progress_summary']}")
        if ctx["agent_notes"]:
            parts.append("[AGENT CONTEXT MEMORY]\n" + "\n".join(f"- ({n['category']}) {n['content']}" for n in ctx["agent_notes"][:6]))
        if ctx["shared_user_context"]:
            parts.append("[USER PERSISTENT MEMORY]\n" + "\n".join(f"- ({m['layer']}) {m['content']}" for m in ctx["shared_user_context"][:5]))
        return "\n".join(parts)
