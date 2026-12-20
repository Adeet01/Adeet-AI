"""
Adeet AI — Background Task Queue & Checkpoint Recovery Manager
Supports queued background execution, pause/resume/cancel controls,
live progress reporting, and disk checkpoint persistence across restarts.
"""

import json
import os
import queue
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from core.paths import get_user_data_dir


class BackgroundTaskManager:
    def __init__(self, checkpoint_file: Optional[str] = None):
        self.checkpoint_file = checkpoint_file or os.path.join(get_user_data_dir(), "agent_task_checkpoints.json")
        self.tasks: Dict[str, Dict[str, Any]] = {}
        self.task_queue: queue.Queue = queue.Queue()
        self.lock = threading.RLock()
        self._controls: Dict[str, Dict[str, Any]] = {}
        self._load_checkpoints()
        self._worker_thread = threading.Thread(target=self._process_queue, daemon=True)
        self._worker_thread.start()

    def _load_checkpoints(self):
        if not os.path.exists(self.checkpoint_file):
            return
        try:
            with open(self.checkpoint_file, "r", encoding="utf-8") as f:
                saved = json.load(f) or {}
            if isinstance(saved, dict):
                for tid, t in saved.items():
                    if isinstance(t, dict):
                        if t.get("status") in ("running", "queued", "paused"):
                            t["status"] = "interrupted_checkpoint"
                            t["recoverable"] = True
                        self.tasks[tid] = t
        except Exception:
            pass

    def _save_checkpoints(self):
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.checkpoint_file)), exist_ok=True)
            serializable = {}
            with self.lock:
                items = list(self.tasks.items())[-40:]
            for tid, t in items:
                serializable[tid] = {
                    k: v for k, v in t.items()
                    if k in ("id", "name", "role", "status", "progress_pct", "checkpoint_step",
                             "checkpoint_note", "created_at", "started_at", "finished_at", "error", "recoverable")
                }
            with open(self.checkpoint_file, "w", encoding="utf-8") as f:
                json.dump(serializable, f, indent=2)
        except Exception:
            pass

    def update_checkpoint(self, task_id: str, step: int = 0, note: str = "", progress_pct: int = 0):
        with self.lock:
            t = self.tasks.get(task_id)
            if t:
                t["checkpoint_step"] = int(step)
                t["checkpoint_note"] = str(note or "")[:240]
                t["progress_pct"] = max(0, min(100, int(progress_pct)))
                t["recoverable"] = True
        self._save_checkpoints()

    def submit_task(self, name: str, fn: Callable[..., Any], *args, role: str = "general", **kwargs) -> str:
        task_id = f"task_{uuid.uuid4().hex[:8]}"
        pause_ev = threading.Event()
        pause_ev.set()  # set == not paused
        cancel_ev = threading.Event()
        with self.lock:
            self._controls[task_id] = {"pause_event": pause_ev, "cancel_event": cancel_ev, "loop_ref": None}
            self.tasks[task_id] = {
                "id": task_id,
                "name": name,
                "role": role,
                "status": "queued",
                "progress_pct": 0,
                "checkpoint_step": 0,
                "checkpoint_note": "Queued",
                "created_at": time.time(),
                "started_at": None,
                "finished_at": None,
                "result": None,
                "error": None,
                "recoverable": True,
            }
        self._save_checkpoints()
        self.task_queue.put((task_id, fn, args, kwargs))
        return task_id

    def attach_agent_loop(self, task_id: str, loop_obj: Any):
        with self.lock:
            if task_id in self._controls:
                self._controls[task_id]["loop_ref"] = loop_obj

    def pause_task(self, task_id: str) -> Dict[str, Any]:
        with self.lock:
            t = self.tasks.get(task_id)
            ctrl = self._controls.get(task_id)
            if not t:
                return {"status": "error", "message": "Task not found."}
            if ctrl:
                ctrl["pause_event"].clear()
                if ctrl.get("loop_ref"):
                    ctrl["loop_ref"].is_paused = True
            t["status"] = "paused"
        self._save_checkpoints()
        return {"status": "success", "task_id": task_id, "state": "paused"}

    def resume_task(self, task_id: str) -> Dict[str, Any]:
        with self.lock:
            t = self.tasks.get(task_id)
            ctrl = self._controls.get(task_id)
            if not t:
                return {"status": "error", "message": "Task not found."}
            if ctrl:
                ctrl["pause_event"].set()
                if ctrl.get("loop_ref"):
                    ctrl["loop_ref"].is_paused = False
                t["status"] = "running"
            elif t.get("status") == "interrupted_checkpoint":
                t["status"] = "resumable_checkpoint"
        self._save_checkpoints()
        return {"status": "success", "task_id": task_id, "state": t["status"]}

    def cancel_task(self, task_id: str) -> Dict[str, Any]:
        with self.lock:
            t = self.tasks.get(task_id)
            ctrl = self._controls.get(task_id)
            if not t:
                return {"status": "error", "message": "Task not found."}
            if ctrl:
                ctrl["cancel_event"].set()
                ctrl["pause_event"].set()
                if ctrl.get("loop_ref"):
                    ctrl["loop_ref"].is_cancelled = True
            t["status"] = "cancelled"
            t["finished_at"] = time.time()
        self._save_checkpoints()
        return {"status": "success", "task_id": task_id, "state": "cancelled"}

    def _process_queue(self):
        while True:
            task_id, fn, args, kwargs = self.task_queue.get()
            ctrl = self._controls.get(task_id)
            if ctrl and ctrl["cancel_event"].is_set():
                with self.lock:
                    if task_id in self.tasks:
                        self.tasks[task_id]["status"] = "cancelled"
                self._save_checkpoints()
                self.task_queue.task_done()
                continue

            with self.lock:
                if task_id in self.tasks:
                    self.tasks[task_id]["status"] = "running"
                    self.tasks[task_id]["started_at"] = time.time()
            self._save_checkpoints()
            try:
                res = fn(*args, **kwargs)
                with self.lock:
                    if task_id in self.tasks:
                        if ctrl and ctrl["cancel_event"].is_set():
                            self.tasks[task_id]["status"] = "cancelled"
                        else:
                            self.tasks[task_id]["status"] = res.get("status", "completed") if isinstance(res, dict) and res.get("status") == "error" else "completed"
                            self.tasks[task_id]["progress_pct"] = 100
                        self.tasks[task_id]["result"] = res
                        self.tasks[task_id]["finished_at"] = time.time()
                try:
                    from agent.tools.notify import run as notify_run
                    notify_run(title=f"Background Task Done: {self.tasks[task_id]['name']}", message="Task finished.", voice=False)
                except Exception:
                    pass
            except Exception as e:
                with self.lock:
                    if task_id in self.tasks:
                        self.tasks[task_id]["status"] = "failed"
                        self.tasks[task_id]["error"] = str(e)
                        self.tasks[task_id]["finished_at"] = time.time()
            finally:
                self._save_checkpoints()
                self.task_queue.task_done()

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self.lock:
            return self.tasks.get(task_id)

    def list_tasks(self) -> List[Dict[str, Any]]:
        with self.lock:
            return sorted(self.tasks.values(), key=lambda x: float(x.get("created_at") or 0), reverse=True)


BACKGROUND_MANAGER = BackgroundTaskManager()
