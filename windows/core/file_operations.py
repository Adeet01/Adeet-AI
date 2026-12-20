"""
Adeet AI — Safe File Intelligence Operations & Undo Stack
Supports organize, rename, move, copy, confirmation-gated reversible deletion, and undo.
Never silently overwrites existing destination paths or deletes files without confirmation.
"""

import json
import os
import shutil
import time
from typing import Any, Dict, List, Optional

from core.paths import get_user_data_dir, resolve_safe_path


class FileOperationsManager:
    def __init__(self, workspace_root: str, trash_dir: Optional[str] = None, history_path: Optional[str] = None):
        self.workspace_root = os.path.abspath(workspace_root)
        data_dir = get_user_data_dir()
        self.trash_dir = trash_dir or os.path.join(data_dir, "undo_trash")
        self.history_path = history_path or os.path.join(data_dir, "file_ops_undo.json")
        os.makedirs(self.trash_dir, exist_ok=True)

    def _load_history(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self.history_path):
            return []
        try:
            with open(self.history_path, "r", encoding="utf-8") as f:
                d = json.load(f)
                return d if isinstance(d, list) else []
        except Exception:
            return []

    def _save_history(self, hist: List[Dict[str, Any]]):
        os.makedirs(os.path.dirname(os.path.abspath(self.history_path)), exist_ok=True)
        with open(self.history_path, "w", encoding="utf-8") as f:
            json.dump(hist[-50:], f, indent=2)

    def _push_undo(self, op: Dict[str, Any]):
        hist = self._load_history()
        op["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        hist.append(op)
        self._save_history(hist)

    def copy_file(self, src_path: str, dst_path: str) -> Dict[str, Any]:
        src = resolve_safe_path(src_path, self.workspace_root)
        dst = resolve_safe_path(dst_path, self.workspace_root)
        if not os.path.exists(src):
            return {"status": "error", "message": f"Source not found: {src_path}"}
        if os.path.exists(dst):
            return {"status": "error", "message": f"Destination already exists: {dst_path}"}
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        self._push_undo({"op": "copy", "src": src, "dst": dst})
        return {"status": "success", "src": src, "dst": dst}

    def move_or_rename(self, src_path: str, dst_path: str) -> Dict[str, Any]:
        src = resolve_safe_path(src_path, self.workspace_root)
        dst = resolve_safe_path(dst_path, self.workspace_root)
        if not os.path.exists(src):
            return {"status": "error", "message": f"Source not found: {src_path}"}
        if os.path.exists(dst):
            return {"status": "error", "message": f"Destination already exists: {dst_path}"}
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
        self._push_undo({"op": "move", "src": src, "dst": dst})
        return {"status": "success", "src": src, "dst": dst}

    def organize_directory(self, dir_path: str) -> Dict[str, Any]:
        target = resolve_safe_path(dir_path, self.workspace_root)
        if not os.path.isdir(target):
            return {"status": "error", "message": f"Directory not found: {dir_path}"}
        buckets = {
            "Documents": {".pdf", ".docx", ".doc", ".pptx", ".xlsx", ".csv", ".txt", ".md"},
            "Images": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"},
            "Code": {".py", ".js", ".ts", ".html", ".css", ".java", ".kt", ".lua", ".luau", ".json"},
            "AudioVideo": {".mp3", ".wav", ".mp4", ".mkv", ".mov"},
        }
        moved = []
        for fn in sorted(os.listdir(target)):
            full = os.path.join(target, fn)
            if not os.path.isfile(full):
                continue
            ext = os.path.splitext(fn)[1].lower()
            folder = next((b for b, exts in buckets.items() if ext in exts), "Other")
            dest_dir = os.path.join(target, folder)
            os.makedirs(dest_dir, exist_ok=True)
            dest = os.path.join(dest_dir, fn)
            if not os.path.exists(dest):
                shutil.move(full, dest)
                moved.append({"src": full, "dst": dest})
        if moved:
            self._push_undo({"op": "batch_move", "items": moved})
        return {"status": "success", "organized_count": len(moved), "items": moved}

    def safe_delete(self, file_path: str, confirmed: bool = False) -> Dict[str, Any]:
        target = resolve_safe_path(file_path, self.workspace_root)
        if not os.path.exists(target):
            return {"status": "error", "message": f"Target not found: {file_path}"}
        if not confirmed:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "target": target,
                "message": f"Explicit confirmation required before moving '{os.path.basename(target)}' to reversible undo trash.",
            }
        os.makedirs(self.trash_dir, exist_ok=True)
        trash_name = f"{int(time.time() * 1000)}_{os.path.basename(target)}"
        trash_path = os.path.join(self.trash_dir, trash_name)
        shutil.move(target, trash_path)
        self._push_undo({"op": "delete", "original": target, "trash": trash_path})
        return {"status": "success", "deleted_to_undo_trash": trash_path, "original": target, "undoable": True}

    def undo_last(self) -> Dict[str, Any]:
        hist = self._load_history()
        if not hist:
            return {"status": "error", "message": "No file operation available to undo."}
        last = hist.pop()
        op = last.get("op")
        try:
            if op == "copy":
                if os.path.exists(last["dst"]):
                    os.remove(last["dst"])
            elif op == "move":
                if os.path.exists(last["dst"]) and not os.path.exists(last["src"]):
                    os.makedirs(os.path.dirname(last["src"]), exist_ok=True)
                    shutil.move(last["dst"], last["src"])
            elif op == "delete":
                if os.path.exists(last["trash"]) and not os.path.exists(last["original"]):
                    os.makedirs(os.path.dirname(last["original"]), exist_ok=True)
                    shutil.move(last["trash"], last["original"])
            elif op == "batch_move":
                for it in reversed(last.get("items", [])):
                    if os.path.exists(it["dst"]) and not os.path.exists(it["src"]):
                        shutil.move(it["dst"], it["src"])
            self._save_history(hist)
            return {"status": "success", "undone_op": last}
        except Exception as e:
            return {"status": "error", "message": f"Undo failed: {e}"}
