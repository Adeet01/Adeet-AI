"""
Adeet AI — Secure Home Assistant Smart Home Controller
Supports encrypted Home Assistant token storage, entity discovery, room organization,
remote-control Fan hardware compatibility checks (IR/RF/proprietary/native),
Smart Light & Normal Light relay control, room-wide verified execution, and action history.
Never claims a command succeeded without verifying post-execution entity state.
"""

import ipaddress
import json
import secrets
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import requests

from core.platform_store import PlatformStore


def _uid_val(user_id):
    if isinstance(user_id, int) and not isinstance(user_id, bool):
        return user_id
    s = str(user_id or "").strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return s



ELECTRICAL_SAFETY_NOTICE = (
    "Normal (non-smart) household lighting circuits require certified smart switches or relays "
    "installed cleanly in accordance with local electrical codes by a qualified electrician."
)


def _validate_ha_url(raw_url: str, allow_private_lan: bool = True) -> Tuple[bool, str, str]:
    u = str(raw_url or "").strip().rstrip("/")
    if not u:
        return False, "", "Home Assistant base URL is required."
    try:
        parsed = urllib.parse.urlparse(u)
    except Exception:
        return False, "", "Invalid Home Assistant URL."
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False, "", "Home Assistant URL must start with http:// or https://"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "", "Missing hostname in Home Assistant URL."
    # Always block link-local cloud metadata address
    if host.startswith("169.254.") or host in ("metadata.google.internal", "169.254.169.254"):
        return False, "", "Blocked metadata/link-local host."
    if not allow_private_lan:
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_loopback or ip.is_link_local:
                return False, "", "Cloud endpoint requires a public HTTPS URL (e.g., Nabu Casa or HTTPS reverse proxy)."
        except ValueError:
            pass
    return True, u, ""


def classify_device(entity: Dict[str, Any]) -> Dict[str, Any]:
    """Classifies an HA entity into Smart Light, Relay Light Switch, Smart Fan, IR/RF Bridge Fan, etc."""
    eid = str(entity.get("entity_id") or "").strip()
    domain = eid.split(".", 1)[0] if "." in eid else "unknown"
    attrs = entity.get("attributes") or {}
    friendly = str(attrs.get("friendly_name") or eid)
    state_val = str(entity.get("state") or "unknown").lower()
    available = state_val not in ("unavailable", "unknown", "")

    low_blob = f"{eid} {friendly} {json.dumps(attrs)}".lower()
    hardware_type = "smart_native"
    bridge_info: Dict[str, Any] = {}
    device_class = str(attrs.get("device_class") or "")

    if domain == "fan":
        if any(k in low_blob for k in ("broadlink", "ir_", "_ir", "infrared", "smartir")):
            hardware_type = "ir_bridge"
            bridge_info = {"protocol": "IR", "requires_bridge": True, "bridge_hint": "Infrared bridge (e.g. Broadlink / SmartIR)"}
        elif any(k in low_blob for k in ("bond", "rf_", "_rf", "sonoff_rf", "433")):
            hardware_type = "rf_bridge"
            bridge_info = {"protocol": "RF", "requires_bridge": True, "bridge_hint": "RF bridge (e.g. Bond / Sonoff RF)"}
        else:
            hardware_type = "smart_fan"
            bridge_info = {"protocol": "native_smart", "requires_bridge": False}
    elif domain == "remote":
        hardware_type = "ir_rf_bridge"
        bridge_info = {"protocol": "IR/RF", "requires_bridge": False, "note": "IR/RF transmitter entity"}
    elif domain == "light":
        color_modes = attrs.get("supported_color_modes") or []
        if "relay" in low_blob or color_modes == ["onoff"]:
            hardware_type = "relay_switch_light"
        else:
            hardware_type = "smart_wifi_light"
    elif domain == "switch":
        is_light_relay = any(k in low_blob for k in ("light", "lamp", "bulb", "ceiling", "chandelier", "relay", "sconce"))
        hardware_type = "normal_light_relay" if is_light_relay else "smart_switch"
        if is_light_relay:
            device_class = "light_relay"
            bridge_info = {"safety_notice": ELECTRICAL_SAFETY_NOTICE}

    caps = {
        "power": domain in ("light", "fan", "switch"),
        "brightness": domain == "light" and any(m in (attrs.get("supported_color_modes") or []) for m in ("brightness", "color_temp", "hs", "xy", "rgb", "rgbw", "rgbww")),
        "color": domain == "light" and any(m in (attrs.get("supported_color_modes") or []) for m in ("hs", "xy", "rgb", "rgbw", "rgbww")),
        "color_temp": domain == "light" and "color_temp" in (attrs.get("supported_color_modes") or []),
        "fan_speed": domain == "fan" and (attrs.get("percentage") is not None or bool(int(attrs.get("supported_features") or 0) & 1)),
        "fan_presets": list(attrs.get("preset_modes") or []) if domain == "fan" else [],
    }
    return {
        "external_entity_id": eid,
        "domain": domain,
        "name": friendly,
        "device_class": device_class,
        "hardware_type": hardware_type,
        "bridge_info": bridge_info,
        "capabilities": caps,
        "state": {
            "state": entity.get("state"),
            "attributes": attrs,
            "last_changed": entity.get("last_changed") or "",
            "last_updated": entity.get("last_updated") or "",
        },
        "available": available,
    }


class SmartHomeEngine:
    """Server-side Home Assistant controller scoped cleanly per Adeet AI user_id."""

    def __init__(self, store: PlatformStore):
        self.store = store

    def _ha_headers(self, token: str) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def connect_home_assistant(self, user_id: int, base_url: str, access_token: str) -> Dict[str, Any]:
        ok, clean_url, err = _validate_ha_url(base_url, allow_private_lan=True)
        if not ok:
            return {"status": "error", "message": err}
        tok = str(access_token or "").strip()
        if len(tok) < 12:
            return {"status": "error", "message": "A valid Home Assistant Long-Lived Access Token is required."}

        try:
            r = requests.get(f"{clean_url}/api/config", headers=self._ha_headers(tok), timeout=8)
            if r.status_code == 401 or r.status_code == 403:
                return {"status": "error", "code": "HA_AUTH_FAILED", "message": "Home Assistant rejected the access token (HTTP 401/403)."}
            if r.status_code != 200:
                return {"status": "error", "code": "HA_UNREACHABLE", "message": f"Home Assistant returned HTTP {r.status_code}."}
            cfg = r.json() if r.content else {}
        except Exception as e:
            return {"status": "error", "code": "HA_CONNECTION_ERROR", "message": f"Unable to reach Home Assistant at {clean_url}: {e}"}

        meta = {
            "location_name": cfg.get("location_name") or "Home",
            "version": cfg.get("version") or "",
            "time_zone": cfg.get("time_zone") or "",
        }
        saved = self.store.save_smart_integration(
            user_id=user_id,
            provider="home_assistant",
            base_url=clean_url,
            credentials={"access_token": tok},
            metadata=meta,
            status="connected",
        )
        self.store.log_integration_event(user_id, "home_assistant", "connected", "info", {"base_url": clean_url, **meta})
        disc = self.discover_devices(user_id)
        return {
            "status": "success",
            "integration": saved,
            "metadata": meta,
            "discovered_count": disc.get("count", 0),
        }

    def disconnect_home_assistant(self, user_id: int) -> Dict[str, Any]:
        deleted = self.store.delete_smart_integration(user_id, "home_assistant")
        self.store.log_integration_event(user_id, "home_assistant", "disconnected", "info", {})
        return {"status": "success", "disconnected": deleted, "message": "Home Assistant disconnected and credentials removed."}

    def get_connection_status(self, user_id: int) -> Dict[str, Any]:
        cfg = self.store.get_smart_integration(user_id, "home_assistant")
        if not cfg:
            return {"status": "success", "connected": False, "base_url": "", "metadata": {}}
        return {
            "status": "success",
            "connected": True,
            "base_url": cfg["base_url"],
            "status_label": cfg["status"],
            "last_verified_at": cfg["last_verified_at"],
            "metadata": cfg["metadata"],
        }

    # ── Rooms ──
    def list_rooms(self, user_id: int) -> List[Dict[str, Any]]:
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM smart_rooms WHERE user_id = ? ORDER BY name ASC", (_uid_val(user_id),))
            return [dict(r) for r in cur.fetchall()]

    def create_or_update_room(self, user_id: int, name: str, icon: str = "home") -> Dict[str, Any]:
        clean = str(name or "").strip()[:60]
        if not clean:
            return {"status": "error", "message": "Room name is required."}
        norm = clean.lower()
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM smart_rooms WHERE user_id = ? AND normalized_name = ?", (_uid_val(user_id), norm))
            ex = cur.fetchone()
            if ex:
                cur.execute(
                    "UPDATE smart_rooms SET name = ?, icon = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                    (clean, str(icon or "home")[:32], ex["id"], _uid_val(user_id)),
                )
                rid = ex["id"]
            else:
                rid = f"rm_{secrets.token_hex(6)}"
                cur.execute(
                    "INSERT INTO smart_rooms (id, user_id, name, normalized_name, icon) VALUES (?, ?, ?, ?, ?)",
                    (rid, _uid_val(user_id), clean, norm, str(icon or "home")[:32]),
                )
            conn.commit()
        return {"status": "success", "room": {"id": rid, "name": clean, "normalized_name": norm, "icon": icon}}

    def assign_device_room(self, user_id: int, entity_or_device_id: str, room_name_or_id: str) -> Dict[str, Any]:
        target = str(entity_or_device_id or "").strip()
        room_ref = str(room_name_or_id or "").strip()
        if not room_ref:
            with self.store.auth._get_connection() as conn:
                conn.execute(
                    "UPDATE smart_devices SET room_id = '', updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND (id = ? OR external_entity_id = ?)",
                    (_uid_val(user_id), target, target),
                )
                conn.commit()
            return {"status": "success", "room_id": ""}
        rooms = self.list_rooms(user_id)
        match = next((r for r in rooms if r["id"] == room_ref or r["normalized_name"] == room_ref.lower()), None)
        if not match:
            created = self.create_or_update_room(user_id, room_ref)
            if created.get("status") != "success":
                return created
            match = created["room"]
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE smart_devices SET room_id = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND (id = ? OR external_entity_id = ?)",
                (match["id"], _uid_val(user_id), target, target),
            )
            conn.commit()
            if cur.rowcount == 0:
                return {"status": "error", "message": f"Device '{target}' not found for this user."}
        return {"status": "success", "room": match, "device": target}

    # ── Discovery & State Refresh ──
    def discover_devices(self, user_id: int) -> Dict[str, Any]:
        cfg = self.store.get_smart_integration(user_id, "home_assistant")
        if not cfg:
            return {"status": "error", "code": "HA_NOT_CONNECTED", "message": "Home Assistant is not connected yet."}
        tok = (cfg["credentials"] or {}).get("access_token", "")
        try:
            r = requests.get(f"{cfg['base_url']}/api/states", headers=self._ha_headers(tok), timeout=10)
            if r.status_code == 401 or r.status_code == 403:
                return {"status": "error", "code": "HA_AUTH_FAILED", "message": "Home Assistant token invalid or expired."}
            if r.status_code != 200:
                return {"status": "error", "message": f"Failed to fetch Home Assistant states (HTTP {r.status_code})."}
            entities = r.json() if r.content else []
        except Exception as e:
            return {"status": "error", "code": "HA_UNREACHABLE", "message": f"Home Assistant discovery error: {e}"}

        supported_domains = {"light", "fan", "switch", "remote", "climate", "cover", "scene", "script"}
        newly_unavailable: List[str] = []
        count = 0

        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            for ent in entities:
                eid = str(ent.get("entity_id") or "")
                dom = eid.split(".", 1)[0] if "." in eid else ""
                if dom not in supported_domains:
                    continue
                cls = classify_device(ent)
                cur.execute(
                    "SELECT id, room_id, available FROM smart_devices WHERE user_id = ? AND external_entity_id = ?",
                    (_uid_val(user_id), eid),
                )
                ex = cur.fetchone()
                avail_int = 1 if cls["available"] else 0
                if ex:
                    if int(ex["available"]) == 1 and avail_int == 0:
                        newly_unavailable.append(cls["name"])
                    cur.execute("""
                    UPDATE smart_devices
                    SET domain = ?, name = ?, device_class = ?, hardware_type = ?, bridge_info_json = ?,
                        capabilities_json = ?, state_json = ?, available = ?, last_seen_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND user_id = ?
                    """, (
                        cls["domain"], cls["name"], cls["device_class"], cls["hardware_type"],
                        json.dumps(cls["bridge_info"]), json.dumps(cls["capabilities"]),
                        json.dumps(cls["state"]), avail_int, ex["id"], _uid_val(user_id),
                    ))
                else:
                    did = f"dev_{secrets.token_hex(6)}"
                    cur.execute("""
                    INSERT INTO smart_devices
                    (id, user_id, integration_id, external_entity_id, domain, name, room_id, device_class,
                     hardware_type, bridge_info_json, capabilities_json, state_json, available, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """, (
                        did, _uid_val(user_id), cfg["id"], eid, cls["domain"], cls["name"], cls["device_class"],
                        cls["hardware_type"], json.dumps(cls["bridge_info"]), json.dumps(cls["capabilities"]),
                        json.dumps(cls["state"]), avail_int,
                    ))
                count += 1
            conn.commit()

        if newly_unavailable:
            self.store.log_integration_event(
                user_id, "home_assistant", "devices_unavailable", "warning", {"devices": newly_unavailable}
            )
        devices = self.list_devices(user_id)
        return {"status": "success", "count": count, "devices": devices, "newly_unavailable": newly_unavailable}

    def list_devices(self, user_id: int, domain: Optional[str] = None, room_id: Optional[str] = None) -> List[Dict[str, Any]]:
        rooms_by_id = {r["id"]: r["name"] for r in self.list_rooms(user_id)}
        with self.store.auth._get_connection() as conn:
            cur = conn.cursor()
            sql = "SELECT * FROM smart_devices WHERE user_id = ?"
            args: List[Any] = [_uid_val(user_id)]
            if domain:
                sql += " AND domain = ?"
                args.append(domain.strip().lower())
            if room_id:
                sql += " AND room_id = ?"
                args.append(room_id.strip())
            sql += " ORDER BY domain ASC, name ASC"
            cur.execute(sql, args)
            out: List[Dict[str, Any]] = []
            for r in cur.fetchall():
                out.append({
                    "id": r["id"],
                    "external_entity_id": r["external_entity_id"],
                    "domain": r["domain"],
                    "name": r["name"],
                    "room_id": r["room_id"],
                    "room_name": rooms_by_id.get(r["room_id"], "Unassigned"),
                    "device_class": r["device_class"],
                    "hardware_type": r["hardware_type"],
                    "bridge_info": json.loads(r["bridge_info_json"] or "{}"),
                    "capabilities": json.loads(r["capabilities_json"] or "{}"),
                    "state": json.loads(r["state_json"] or "{}"),
                    "available": bool(r["available"]),
                    "last_seen_at": r["last_seen_at"],
                })
            return out

    def get_live_device_state(self, user_id: int, entity_or_name: str) -> Dict[str, Any]:
        cfg = self.store.get_smart_integration(user_id, "home_assistant")
        if not cfg:
            return {"status": "error", "code": "HA_NOT_CONNECTED", "message": "Home Assistant is not connected."}
        dev = self._find_user_device(user_id, entity_or_name)
        if not dev:
            return {"status": "error", "message": f"Device '{entity_or_name}' not found or not authorized for your account."}
        tok = (cfg["credentials"] or {}).get("access_token", "")
        eid = dev["external_entity_id"]
        try:
            r = requests.get(f"{cfg['base_url']}/api/states/{urllib.parse.quote(eid, safe='.')}", headers=self._ha_headers(tok), timeout=8)
            if r.status_code != 200:
                return {"status": "error", "message": f"Unable to verify state of {dev['name']} (HTTP {r.status_code})."}
            ent = r.json()
            cls = classify_device(ent)
            with self.store.auth._get_connection() as conn:
                conn.execute(
                    "UPDATE smart_devices SET state_json = ?, available = ?, last_seen_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                    (json.dumps(cls["state"]), 1 if cls["available"] else 0, dev["id"], _uid_val(user_id)),
                )
                conn.commit()
            dev["state"] = cls["state"]
            dev["available"] = cls["available"]
            return {"status": "success", "device": dev, "verified_state": cls["state"]["state"], "available": cls["available"]}
        except Exception as e:
            return {"status": "error", "message": f"State verification failed for {dev['name']}: {e}"}

    def _find_user_device(self, user_id: int, ref: str) -> Optional[Dict[str, Any]]:
        q = str(ref or "").strip().lower()
        if not q:
            return None
        devs = self.list_devices(user_id)
        for d in devs:
            if d["id"].lower() == q or d["external_entity_id"].lower() == q:
                return d
        for d in devs:
            if d["name"].lower() == q:
                return d
        for d in devs:
            if q in d["name"].lower() or q in d["external_entity_id"].lower():
                return d
        return None

    # ── Fan Compatibility Discovery ──
    def inspect_fan_compatibility(self, user_id: int, fan_ref: Optional[str] = None) -> Dict[str, Any]:
        """Determines whether remote-controlled fans use IR, RF, proprietary protocol, or smart integration."""
        devs = self.list_devices(user_id)
        fans = [d for d in devs if d["domain"] == "fan"]
        bridges = [d for d in devs if d["domain"] == "remote" or d["hardware_type"] in ("ir_bridge", "rf_bridge", "ir_rf_bridge")]
        if fan_ref:
            target = self._find_user_device(user_id, fan_ref)
            if target:
                fans = [target]

        diagnostics: List[Dict[str, Any]] = []
        for f in fans:
            ht = f["hardware_type"]
            proto = "Native Smart (Wi-Fi/Zigbee/Matter/ESPHome)" if ht == "smart_fan" else (
                "Infrared (IR Bridge)" if ht == "ir_bridge" else ("Radio Frequency (RF Bridge)" if ht == "rf_bridge" else "Proprietary / Unknown")
            )
            diagnostics.append({
                "entity_id": f["external_entity_id"],
                "name": f["name"],
                "available": f["available"],
                "detected_protocol": proto,
                "bridge_info": f["bridge_info"],
                "capabilities": f["capabilities"],
                "supported_controls": ["power_on", "power_off"] + (["speed_percentage"] if f["capabilities"].get("fan_speed") else []) + (["preset_mode"] if f["capabilities"].get("fan_presets") else []),
            })

        return {
            "status": "success",
            "fans": diagnostics,
            "ir_rf_bridges": [{"entity_id": b["external_entity_id"], "name": b["name"], "available": b["available"]} for b in bridges],
            "compatibility_guide": {
                "ir_remote_fan": "Requires an IR Blaster / Bridge (e.g. Broadlink RM4, Tuya IR) integrated into Home Assistant.",
                "rf_remote_fan": "Requires a 433/315 MHz RF Bridge (e.g. Bond Bridge or Sonoff RF) integrated into Home Assistant.",
                "proprietary_remote_fan": "Manufacturer-encrypted RF/BLE remotes cannot be controlled unless an official Home Assistant integration or smart ceiling-fan relay/module is installed.",
            },
        }

    # ── Verified Device Control ──
    def control_device(
        self,
        user_id: int,
        entity_or_name: str,
        action: str,
        params: Optional[Dict[str, Any]] = None,
        source: str = "chat",
    ) -> Dict[str, Any]:
        cfg = self.store.get_smart_integration(user_id, "home_assistant")
        if not cfg:
            return {"status": "error", "code": "HA_NOT_CONNECTED", "message": "Home Assistant is not connected. Connect Home Assistant in Smart Home first."}
        dev = self._find_user_device(user_id, entity_or_name)
        if not dev:
            return {"status": "error", "code": "DEVICE_NOT_FOUND", "message": f"Device '{entity_or_name}' not found or unauthorized."}
        if not dev["available"]:
            # Live re-check once before failing
            live_chk = self.get_live_device_state(user_id, dev["external_entity_id"])
            if not live_chk.get("available"):
                self.store.log_action(user_id, source, "home_control_device", dev["domain"], dev["external_entity_id"], {"action": action}, live_chk, "unavailable", verified=False, error_message="Device unavailable.")
                return {"status": "error", "code": "DEVICE_UNAVAILABLE", "message": f"{dev['name']} is currently unavailable in Home Assistant."}
            dev = live_chk["device"]

        dom = dev["domain"]
        act = str(action or "").strip().lower()
        p = dict(params or {})
        service_domain = dom
        service_name = ""
        svc_payload: Dict[str, Any] = {"entity_id": dev["external_entity_id"]}
        expected_state: Optional[str] = None

        if act in ("on", "turn_on", "power_on", "start"):
            service_name = "turn_on"
            expected_state = "on"
            if dom == "light":
                if p.get("brightness_pct") is not None:
                    svc_payload["brightness_pct"] = max(1, min(100, int(p["brightness_pct"])))
                elif p.get("brightness") is not None:
                    svc_payload["brightness"] = max(1, min(255, int(p["brightness"])))
                if p.get("rgb_color") and isinstance(p["rgb_color"], list) and len(p["rgb_color"]) == 3:
                    if not dev["capabilities"].get("color"):
                        return {"status": "error", "code": "UNSUPPORTED_CAPABILITY", "message": f"{dev['name']} does not support RGB color control."}
                    svc_payload["rgb_color"] = [max(0, min(255, int(c))) for c in p["rgb_color"]]
                if p.get("color_temp_kelvin"):
                    svc_payload["color_temp_kelvin"] = int(p["color_temp_kelvin"])
            elif dom == "fan" and p.get("percentage") is not None:
                svc_payload["percentage"] = max(1, min(100, int(p["percentage"])))
        elif act in ("off", "turn_off", "power_off", "stop"):
            service_name = "turn_off"
            expected_state = "off"
        elif act == "toggle":
            service_name = "toggle"
        elif dom == "fan" and act in ("set_speed", "set_percentage", "speed"):
            pct = int(p.get("percentage") if p.get("percentage") is not None else p.get("speed", 50))
            if pct <= 0:
                service_name = "turn_off"
                expected_state = "off"
            else:
                service_name = "set_percentage"
                svc_payload["percentage"] = max(1, min(100, pct))
                expected_state = "on"
        elif dom == "fan" and act == "set_preset":
            service_name = "set_preset_mode"
            svc_payload["preset_mode"] = str(p.get("preset_mode") or "")
            expected_state = "on"
        elif dom == "light" and act in ("set_brightness", "brightness"):
            service_name = "turn_on"
            svc_payload["brightness_pct"] = max(1, min(100, int(p.get("brightness_pct") or p.get("brightness") or 80)))
            expected_state = "on"
        elif dom == "light" and act in ("set_color", "color"):
            if not dev["capabilities"].get("color"):
                return {"status": "error", "code": "UNSUPPORTED_CAPABILITY", "message": f"{dev['name']} does not support color control."}
            service_name = "turn_on"
            svc_payload["rgb_color"] = [max(0, min(255, int(c))) for c in (p.get("rgb_color") or [255, 220, 180])[:3]]
            expected_state = "on"
        else:
            return {"status": "error", "message": f"Unsupported action '{action}' for {dom} device {dev['name']}."}

        tok = (cfg["credentials"] or {}).get("access_token", "")
        try:
            resp = requests.post(
                f"{cfg['base_url']}/api/services/{service_domain}/{service_name}",
                headers=self._ha_headers(tok),
                json=svc_payload,
                timeout=10,
            )
            if resp.status_code not in (200, 201):
                err_msg = f"Home Assistant service {service_domain}.{service_name} failed (HTTP {resp.status_code})."
                self.store.log_action(user_id, source, "home_control_device", dom, dev["external_entity_id"], svc_payload, {"http": resp.status_code}, "failed", verified=False, error_message=err_msg)
                return {"status": "error", "message": err_msg}
        except Exception as e:
            err_msg = f"Home Assistant command request error: {e}"
            self.store.log_action(user_id, source, "home_control_device", dom, dev["external_entity_id"], svc_payload, {}, "error", verified=False, error_message=err_msg)
            return {"status": "error", "message": err_msg}

        # Mandatory post-command state verification (never assume success blindly)
        time.sleep(0.15)
        verify = self.get_live_device_state(user_id, dev["external_entity_id"])
        if verify.get("status") != "success":
            self.store.log_action(user_id, source, "home_control_device", dom, dev["external_entity_id"], svc_payload, verify, "unverified", verified=False, error_message="Command sent, but post-execution state verification failed.")
            return {
                "status": "error",
                "code": "VERIFICATION_FAILED",
                "message": f"Command sent to {dev['name']}, but Home Assistant could not verify its new state.",
            }

        actual_state = str(verify.get("verified_state") or "").lower()
        verified_match = (expected_state is None) or (actual_state == expected_state)
        self.store.log_action(
            user_id,
            source,
            "home_control_device",
            dom,
            dev["external_entity_id"],
            svc_payload,
            {"verified_state": actual_state, "device": verify["device"]["state"]},
            "success" if verified_match else "mismatch",
            verified=verified_match,
            error_message="" if verified_match else f"Expected state '{expected_state}', observed '{actual_state}'.",
        )
        if not verified_match:
            return {
                "status": "error",
                "code": "STATE_VERIFICATION_MISMATCH",
                "device": verify["device"],
                "expected_state": expected_state,
                "actual_state": actual_state,
                "message": f"Sent {service_name} to {dev['name']}, but device reported state '{actual_state}' instead of '{expected_state}'.",
            }
        return {
            "status": "success",
            "verified": True,
            "device": verify["device"],
            "verified_state": actual_state,
            "message": f"{dev['name']} is now {actual_state} (verified via Home Assistant).",
        }

    def control_room(
        self,
        user_id: int,
        room_name: str,
        target_type: str = "lights",
        action: str = "turn_on",
        params: Optional[Dict[str, Any]] = None,
        source: str = "chat",
    ) -> Dict[str, Any]:
        rn = str(room_name or "").strip().lower()
        all_devs = self.list_devices(user_id)
        if rn in ("all", "*", "house", "home"):
            scoped = all_devs
        else:
            rooms = self.list_rooms(user_id)
            rm = next((r for r in rooms if r["normalized_name"] == rn or rn in r["normalized_name"]), None)
            if rm:
                scoped = [d for d in all_devs if d["room_id"] == rm["id"] or rn in d["name"].lower()]
            else:
                scoped = [d for d in all_devs if rn in d["name"].lower() or rn in d["room_name"].lower()]

        tt = str(target_type or "lights").lower()
        if tt in ("light", "lights"):
            targets = [d for d in scoped if d["domain"] == "light" or d["hardware_type"] == "normal_light_relay"]
        elif tt in ("fan", "fans"):
            targets = [d for d in scoped if d["domain"] == "fan"]
        else:
            targets = [d for d in scoped if d["domain"] in ("light", "fan", "switch")]

        if not targets:
            return {"status": "error", "message": f"No authorized {tt} found for '{room_name}'."}

        results = []
        for t in targets:
            results.append(self.control_device(user_id, t["external_entity_id"], action, params=params, source=source))
        ok_cnt = sum(1 for r in results if r.get("status") == "success")
        return {
            "status": "success" if ok_cnt == len(results) else ("partial" if ok_cnt > 0 else "error"),
            "room": room_name,
            "target_type": tt,
            "succeeded": ok_cnt,
            "total": len(results),
            "results": results,
            "message": f"Verified {ok_cnt}/{len(results)} {tt} in {room_name}.",
        }
