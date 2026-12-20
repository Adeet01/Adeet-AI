"""
Adeet AI — Secure Android-to-Windows Device Connectivity & QR Pairing Manager
- Short-lived single-use QR pairing challenges (5 minutes)
- Authenticated, expiring remote device sessions with revocation
- Shared owner-scoped clipboard
- Permission-controlled remote control surface (no unauthenticated OS execution)
"""

import json
import os
import secrets
import threading
import time
from typing import Any, Dict, List, Optional

from core.paths import get_user_data_dir


class DevicePairingManager:
    def __init__(self, storage_path: Optional[str] = None):
        self.storage_path = storage_path or os.path.join(get_user_data_dir(), "paired_devices.json")
        self._lock = threading.RLock()
        self._challenges: Dict[str, Dict[str, Any]] = {}
        self._shared_clipboards: Dict[str, Dict[str, Any]] = {}
        self._ensure_file()

    def _ensure_file(self):
        with self._lock:
            if not os.path.exists(self.storage_path):
                self._save({"devices": {}})

    def _load(self) -> Dict[str, Any]:
        with self._lock:
            self._ensure_file()
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    d = json.load(f) or {}
                d.setdefault("devices", {})
                return d
            except Exception:
                return {"devices": {}}

    def _save(self, data: Dict[str, Any]):
        os.makedirs(os.path.dirname(os.path.abspath(self.storage_path)), exist_ok=True)
        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def create_pairing_challenge(self, owner_user_id: int, base_url: str, ttl_seconds: int = 300) -> Dict[str, Any]:
        code = secrets.token_urlsafe(24)
        short_pin = f"{secrets.randbelow(900000) + 100000}"
        now = time.time()
        payload = {
            "pairing_code": code,
            "pin": short_pin,
            "owner_user_id": int(owner_user_id),
            "base_url": str(base_url or "").rstrip("/"),
            "expires_at": now + max(60, ttl_seconds),
            "consumed": False,
        }
        with self._lock:
            self._challenges[code] = payload
        pair_uri = f"adeetai://pair?url={payload['base_url']}&code={code}&pin={short_pin}"
        return {
            "status": "success",
            "pairing_code": code,
            "pin": short_pin,
            "pair_uri": pair_uri,
            "expires_in_seconds": max(60, ttl_seconds),
        }

    def accept_pairing(self, pairing_code: str, pin: str, device_name: str = "Android Device", platform: str = "Android", ttl_hours: int = 24) -> Dict[str, Any]:
        with self._lock:
            ch = self._challenges.get(str(pairing_code or "").strip())
            if not ch:
                return {"status": "error", "message": "Invalid pairing code."}
            if ch["consumed"] or time.time() > ch["expires_at"]:
                return {"status": "error", "message": "Pairing QR code expired or already used."}
            if not secrets.compare_digest(str(pin or "").strip(), ch["pin"]):
                return {"status": "error", "message": "Invalid pairing PIN."}
            ch["consumed"] = True

            device_id = f"dev_{secrets.token_hex(6)}"
            remote_token = f"pr_{secrets.token_urlsafe(28)}"
            now = time.time()
            rec = {
                "device_id": device_id,
                "owner_user_id": ch["owner_user_id"],
                "device_name": str(device_name or "Android Device")[:80],
                "platform": str(platform or "Android")[:40],
                "remote_token": remote_token,
                "permissions": ["status", "clipboard", "presets", "media"],
                "revoked": False,
                "paired_at": now,
                "expires_at": now + max(1, ttl_hours) * 3600,
                "last_seen_at": now,
            }
            data = self._load()
            data["devices"][device_id] = rec
            self._save(data)
            return {
                "status": "success",
                "device": {
                    "device_id": device_id,
                    "device_name": rec["device_name"],
                    "platform": rec["platform"],
                    "remote_token": remote_token,
                    "permissions": rec["permissions"],
                    "expires_at": rec["expires_at"],
                },
            }

    def validate_paired_token(self, remote_token: str) -> Optional[Dict[str, Any]]:
        tok = str(remote_token or "").strip()
        if not tok:
            return None
        now = time.time()
        with self._lock:
            data = self._load()
            for did, rec in data.get("devices", {}).items():
                if rec.get("revoked"):
                    continue
                if now > float(rec.get("expires_at") or 0):
                    continue
                if secrets.compare_digest(str(rec.get("remote_token") or ""), tok):
                    rec["last_seen_at"] = now
                    self._save(data)
                    return dict(rec)
        return None

    def list_devices(self, owner_user_id: int) -> List[Dict[str, Any]]:
        now = time.time()
        data = self._load()
        out: List[Dict[str, Any]] = []
        for rec in (data.get("devices") or {}).values():
            if int(rec.get("owner_user_id", -1)) != int(owner_user_id):
                continue
            out.append({
                "device_id": rec["device_id"],
                "device_name": rec["device_name"],
                "platform": rec["platform"],
                "permissions": rec.get("permissions", []),
                "revoked": bool(rec.get("revoked")),
                "expired": now > float(rec.get("expires_at") or 0),
                "paired_at": rec.get("paired_at"),
                "expires_at": rec.get("expires_at"),
                "last_seen_at": rec.get("last_seen_at"),
            })
        return out

    def revoke_device(self, owner_user_id: int, device_id: str) -> Dict[str, Any]:
        with self._lock:
            data = self._load()
            rec = (data.get("devices") or {}).get(device_id)
            if not rec or int(rec.get("owner_user_id", -1)) != int(owner_user_id):
                return {"status": "error", "message": "Paired device not found for this user."}
            rec["revoked"] = True
            self._save(data)
            return {"status": "success", "revoked_device_id": device_id}

    def set_shared_clipboard(self, owner_user_id: int, text: str, source_device: str = "unknown") -> Dict[str, Any]:
        uid = str(int(owner_user_id))
        with self._lock:
            self._shared_clipboards[uid] = {
                "text": str(text or "")[:12000],
                "source_device": str(source_device)[:60],
                "updated_at": time.time(),
            }
            return {"status": "success", **self._shared_clipboards[uid]}

    def get_shared_clipboard(self, owner_user_id: int) -> Dict[str, Any]:
        uid = str(int(owner_user_id))
        with self._lock:
            item = self._shared_clipboards.get(uid) or {"text": "", "source_device": "", "updated_at": None}
            return {"status": "success", **item}


device_pairing_manager = DevicePairingManager()
