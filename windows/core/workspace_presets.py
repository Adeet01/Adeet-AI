"""
Adeet AI — Configurable Workspace Presets Engine
Supports Study, Coding, Gaming, Creative, Meeting, Focus, Cinema, and custom user modes.
Configures volume, display brightness, focus/quiet flags, target URLs, and apps safely.
"""

import json
import os
import threading
import time
from typing import Any, Dict, List, Optional

from core.paths import get_user_data_dir

DEFAULT_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "study",
        "name": "Study Mode",
        "builtin": True,
        "description": "Low-distraction reading & research environment with moderate audio and balanced brightness.",
        "volume_pct": 35,
        "brightness_pct": 75,
        "focus_quiet": True,
        "layout": "focus",
        "apps": [],
        "urls": [],
    },
    {
        "id": "coding",
        "name": "Coding Mode",
        "builtin": True,
        "description": "Developer workstation preset with high clarity brightness and terminal/editor ready.",
        "volume_pct": 40,
        "brightness_pct": 85,
        "focus_quiet": True,
        "layout": "split",
        "apps": ["vscode"],
        "urls": [],
    },
    {
        "id": "gaming",
        "name": "Gaming Mode",
        "builtin": True,
        "description": "Full brightness and immersive audio level for gaming sessions.",
        "volume_pct": 80,
        "brightness_pct": 100,
        "focus_quiet": True,
        "layout": "fullscreen",
        "apps": [],
        "urls": [],
    },
    {
        "id": "creative",
        "name": "Creative Mode",
        "builtin": True,
        "description": "Color-bright canvas setup for media editing, design, and Video Studio work.",
        "volume_pct": 65,
        "brightness_pct": 95,
        "focus_quiet": False,
        "layout": "split",
        "apps": [],
        "urls": [],
    },
    {
        "id": "meeting",
        "name": "Meeting Mode",
        "builtin": True,
        "description": "Balanced call volume and quiet notifications for online meetings.",
        "volume_pct": 70,
        "brightness_pct": 80,
        "focus_quiet": True,
        "layout": "focus",
        "apps": [],
        "urls": [],
    },
    {
        "id": "focus",
        "name": "Focus Mode",
        "builtin": True,
        "description": "Quiet alerts enabled, gentle volume, and calm readability.",
        "volume_pct": 20,
        "brightness_pct": 70,
        "focus_quiet": True,
        "layout": "focus",
        "apps": [],
        "urls": [],
    },
    {
        "id": "cinema",
        "name": "Cinema Mode",
        "builtin": True,
        "description": "Rich playback volume and dimmed display lighting for watching media.",
        "volume_pct": 85,
        "brightness_pct": 45,
        "focus_quiet": True,
        "layout": "fullscreen",
        "apps": [],
        "urls": [],
    },
]


class WorkspacePresetsManager:
    def __init__(self, storage_path: Optional[str] = None):
        self.storage_path = storage_path or os.path.join(get_user_data_dir(), "workspace_presets.json")
        self._lock = threading.RLock()
        self._active_preset_id: Optional[str] = None
        self._ensure_seeded()

    def _ensure_seeded(self):
        with self._lock:
            if not os.path.exists(self.storage_path):
                self._save_raw({"presets": list(DEFAULT_PRESETS), "active_preset_id": None})

    def _load_raw(self) -> Dict[str, Any]:
        with self._lock:
            self._ensure_seeded()
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    d = json.load(f) or {}
                if not isinstance(d.get("presets"), list):
                    d["presets"] = list(DEFAULT_PRESETS)
                return d
            except Exception:
                return {"presets": list(DEFAULT_PRESETS), "active_preset_id": None}

    def _save_raw(self, data: Dict[str, Any]):
        os.makedirs(os.path.dirname(os.path.abspath(self.storage_path)), exist_ok=True)
        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def list_presets(self) -> Dict[str, Any]:
        data = self._load_raw()
        return {
            "status": "success",
            "active_preset_id": data.get("active_preset_id"),
            "presets": data.get("presets", []),
        }

    def upsert_preset(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        if not name:
            return {"status": "error", "message": "Preset name is required."}
        pid = str(payload.get("id") or "").strip().lower() or "".join(
            ch if ch.isalnum() else "_" for ch in name.lower()
        ).strip("_")[:36]
        if not pid:
            pid = f"custom_{int(time.time())}"

        with self._lock:
            data = self._load_raw()
            presets = data["presets"]
            existing = next((p for p in presets if p.get("id") == pid), None)
            record = {
                "id": pid,
                "name": name[:60],
                "builtin": bool(existing.get("builtin")) if existing else False,
                "description": str(payload.get("description") or (existing or {}).get("description") or "")[:240],
                "volume_pct": max(0, min(100, int(payload.get("volume_pct", (existing or {}).get("volume_pct", 50))))),
                "brightness_pct": max(10, min(100, int(payload.get("brightness_pct", (existing or {}).get("brightness_pct", 75))))),
                "focus_quiet": bool(payload.get("focus_quiet", (existing or {}).get("focus_quiet", False))),
                "layout": str(payload.get("layout") or (existing or {}).get("layout") or "default")[:32],
                "apps": [str(a).strip() for a in (payload.get("apps") if isinstance(payload.get("apps"), list) else (existing or {}).get("apps", [])) if str(a).strip()][:10],
                "urls": [str(u).strip() for u in (payload.get("urls") if isinstance(payload.get("urls"), list) else (existing or {}).get("urls", [])) if str(u).strip().startswith(("http://", "https://"))][:8],
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            if existing:
                idx = presets.index(existing)
                presets[idx] = record
            else:
                presets.append(record)
            self._save_raw(data)
            return {"status": "success", "preset": record}

    def delete_preset(self, preset_id: str) -> Dict[str, Any]:
        pid = str(preset_id or "").strip().lower()
        with self._lock:
            data = self._load_raw()
            target = next((p for p in data["presets"] if p.get("id") == pid), None)
            if not target:
                return {"status": "error", "message": "Preset not found."}
            if target.get("builtin"):
                return {"status": "error", "message": "Built-in workspace presets can be edited but not deleted."}
            data["presets"] = [p for p in data["presets"] if p.get("id") != pid]
            if data.get("active_preset_id") == pid:
                data["active_preset_id"] = None
            self._save_raw(data)
            return {"status": "success", "deleted": pid}

    def apply_preset(self, preset_id: str, system_controller: Any = None, dry_run: bool = False) -> Dict[str, Any]:
        pid = str(preset_id or "").strip().lower()
        with self._lock:
            data = self._load_raw()
            preset = next((p for p in data["presets"] if p.get("id") == pid), None)
            if not preset:
                return {"status": "error", "message": f"Workspace preset '{preset_id}' not found."}
            data["active_preset_id"] = pid
            self._save_raw(data)

        actions_taken: List[Dict[str, Any]] = []
        if not dry_run:
            # Apply volume via SystemController when available
            vol = preset.get("volume_pct")
            if vol is not None and system_controller is not None:
                try:
                    vres = system_controller.set_volume(int(vol))
                    actions_taken.append({"action": "volume", "target": vol, "result": vres})
                except Exception as e:
                    actions_taken.append({"action": "volume", "target": vol, "status": "warning", "error": str(e)})

            # Apply brightness via WorkstationControl cleanly
            bri = preset.get("brightness_pct")
            if bri is not None:
                try:
                    from core.workstation_control import workstation_control
                    bres = workstation_control.set_brightness(int(bri))
                    actions_taken.append({"action": "brightness", "target": bri, "result": bres})
                except Exception as e:
                    actions_taken.append({"action": "brightness", "target": bri, "status": "warning", "error": str(e)})

            # Launch configured apps / URLs safely
            if system_controller is not None:
                for app_name in preset.get("apps", []):
                    try:
                        ares = system_controller.launch_app(app_name)
                        actions_taken.append({"action": "launch_app", "target": app_name, "result": ares})
                    except Exception as e:
                        actions_taken.append({"action": "launch_app", "target": app_name, "status": "warning", "error": str(e)})
                for url in preset.get("urls", []):
                    try:
                        ures = system_controller.open_url(url)
                        actions_taken.append({"action": "open_url", "target": url, "result": ures})
                    except Exception as e:
                        actions_taken.append({"action": "open_url", "target": url, "status": "warning", "error": str(e)})

        return {
            "status": "success",
            "active_preset_id": pid,
            "preset": preset,
            "dry_run": dry_run,
            "actions": actions_taken,
        }


workspace_presets_manager = WorkspacePresetsManager()
