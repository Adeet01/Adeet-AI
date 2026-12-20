"""
Adeet AI — Intelligent Routines, Repeating Schedules, Quiet Hours & Morning Briefing
Supports one-time, daily, weekly, monthly, and interval routines, quiet hours enforcement,
previous-session summary, and configurable live news briefings.
"""

import datetime
import json
import os
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from core.paths import get_sessions_path, get_user_data_dir


class RoutinesEngine:
    def __init__(self, storage_path: Optional[str] = None, sessions_path: Optional[str] = None):
        self.storage_path = storage_path or os.path.join(get_user_data_dir(), "routines.json")
        self.sessions_path = sessions_path or get_sessions_path()
        self._lock = threading.RLock()
        self._ensure_file()

    def _ensure_file(self):
        with self._lock:
            if not os.path.exists(self.storage_path):
                self._save({
                    "quiet_hours": {"enabled": False, "start": "23:00", "end": "07:00"},
                    "briefing_topics": ["technology", "artificial intelligence", "software development"],
                    "routines": [],
                })

    def _load(self) -> Dict[str, Any]:
        with self._lock:
            self._ensure_file()
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    d = json.load(f) or {}
                d.setdefault("quiet_hours", {"enabled": False, "start": "23:00", "end": "07:00"})
                d.setdefault("briefing_topics", ["technology", "artificial intelligence"])
                d.setdefault("routines", [])
                return d
            except Exception:
                return {"quiet_hours": {"enabled": False, "start": "23:00", "end": "07:00"}, "briefing_topics": ["technology"], "routines": []}

    def _save(self, data: Dict[str, Any]):
        os.makedirs(os.path.dirname(os.path.abspath(self.storage_path)), exist_ok=True)
        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def is_quiet_hours_active(self, now_dt: Optional[datetime.datetime] = None) -> bool:
        data = self._load()
        qh = data.get("quiet_hours") or {}
        if not qh.get("enabled"):
            return False
        now_dt = now_dt or datetime.datetime.now()
        try:
            sh, sm = [int(x) for x in str(qh.get("start", "23:00")).split(":")]
            eh, em = [int(x) for x in str(qh.get("end", "07:00")).split(":")]
            cur_m = now_dt.hour * 60 + now_dt.minute
            start_m = sh * 60 + sm
            end_m = eh * 60 + em
            if start_m <= end_m:
                return start_m <= cur_m < end_m
            return cur_m >= start_m or cur_m < end_m
        except Exception:
            return False

    def set_quiet_hours(self, enabled: bool, start: str = "23:00", end: str = "07:00") -> Dict[str, Any]:
        with self._lock:
            d = self._load()
            d["quiet_hours"] = {"enabled": bool(enabled), "start": str(start)[:5], "end": str(end)[:5]}
            self._save(d)
            return {"status": "success", "quiet_hours": d["quiet_hours"], "currently_quiet": self.is_quiet_hours_active()}

    def set_briefing_topics(self, topics: List[str]) -> Dict[str, Any]:
        clean = [str(t).strip() for t in (topics or []) if str(t).strip()][:8]
        with self._lock:
            d = self._load()
            d["briefing_topics"] = clean or ["technology"]
            self._save(d)
            return {"status": "success", "briefing_topics": d["briefing_topics"]}

    def add_routine(
        self,
        title: str,
        schedule_type: str = "once",
        time_hhmm: str = "09:00",
        day_of_week: Optional[str] = None,
        day_of_month: Optional[int] = None,
        interval_minutes: Optional[int] = None,
        action_prompt: str = "",
        enabled: bool = True,
    ) -> Dict[str, Any]:
        t = str(title or "").strip()
        if not t:
            return {"status": "error", "message": "Routine title is required."}
        stype = str(schedule_type or "once").strip().lower()
        if stype not in ("once", "daily", "weekly", "monthly", "interval"):
            stype = "once"
        entry = {
            "id": f"rtn_{uuid.uuid4().hex[:8]}",
            "title": t[:160],
            "schedule_type": stype,
            "time_hhmm": str(time_hhmm or "09:00")[:5],
            "day_of_week": day_of_week,
            "day_of_month": day_of_month,
            "interval_minutes": interval_minutes,
            "action_prompt": str(action_prompt or t)[:500],
            "enabled": bool(enabled),
            "last_run_at": "",
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        with self._lock:
            d = self._load()
            d["routines"].append(entry)
            self._save(d)
        return {"status": "success", "routine": entry}

    def list_routines(self) -> Dict[str, Any]:
        d = self._load()
        return {
            "status": "success",
            "quiet_hours": d.get("quiet_hours"),
            "currently_quiet": self.is_quiet_hours_active(),
            "briefing_topics": d.get("briefing_topics"),
            "routines": d.get("routines", []),
        }

    def delete_routine(self, routine_id: str) -> Dict[str, Any]:
        rid = str(routine_id or "").strip()
        with self._lock:
            d = self._load()
            before = len(d["routines"])
            d["routines"] = [r for r in d["routines"] if r.get("id") != rid]
            if len(d["routines"]) == before:
                return {"status": "error", "message": "Routine not found."}
            self._save(d)
            return {"status": "success", "deleted": rid}

    def _previous_session_summary(self) -> Dict[str, Any]:
        if not os.path.exists(self.sessions_path):
            return {"available": False, "summary": "No prior desktop sessions recorded."}
        try:
            with open(self.sessions_path, "r", encoding="utf-8") as f:
                raw = json.load(f) or {}
            sessions = list(raw.values()) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
            if not sessions:
                return {"available": False, "summary": "No prior chat sessions recorded."}
            last = sessions[-1] if isinstance(sessions[-1], dict) else {}
            title = str(last.get("title") or "Previous Session")
            msgs = last.get("messages") or []
            last_msg = ""
            for m in reversed(msgs):
                if isinstance(m, dict) and m.get("content"):
                    last_msg = str(m["content"]).strip()[:220]
                    break
            return {
                "available": True,
                "title": title,
                "message_count": len(msgs),
                "last_excerpt": last_msg,
            }
        except Exception as e:
            return {"available": False, "summary": f"Unable to read session history: {e}"}

    def build_morning_briefing(self, include_live_news: bool = True) -> Dict[str, Any]:
        now = datetime.datetime.now()
        d = self._load()
        topics = d.get("briefing_topics") or ["technology"]
        active_routines = [r for r in (d.get("routines") or []) if r.get("enabled")]
        prev_session = self._previous_session_summary()

        news_items: List[Dict[str, Any]] = []
        news_errors: List[str] = []
        if include_live_news:
            try:
                from core.web_search import AdvancedSearchEngine
                eng = AdvancedSearchEngine(timeout=4)
                for tp in topics[:2]:
                    hits = eng.search(f"{tp} latest news", max_results=2)
                    for h in hits:
                        news_items.append({
                            "topic": tp,
                            "title": h.get("title", ""),
                            "source": h.get("source", ""),
                            "url": h.get("original_url") or h.get("url", ""),
                            "published_at": h.get("published_at", ""),
                        })
                    for er in (getattr(eng, "_provider_errors", []) or []):
                        news_errors.append(str(er))
            except Exception as e:
                news_errors.append(str(e))

        return {
            "status": "success",
            "generated_at_local": now.strftime("%A, %B %d, %Y · %I:%M %p"),
            "quiet_hours_active": self.is_quiet_hours_active(now),
            "active_routines_count": len(active_routines),
            "active_routines": active_routines[:6],
            "previous_session": prev_session,
            "briefing_topics": topics,
            "news": news_items[:4],
            "news_errors": news_errors[:3],
        }


routines_engine = RoutinesEngine()
