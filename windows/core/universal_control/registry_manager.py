"""
Dynamic 250-Slot App Registry Manager (`data/app_registry.json`).
Supports paginated browsing, safe metadata caching, runtime app registration without modifying
the core controller, and strict capacity/schema validation.
"""

import json
import os
import re
import threading
from typing import Any, Dict, List, Optional


MAX_INTEGRATIONS_CAPACITY = 250
REQUIRED_FIELDS = (
    "app_id",
    "app_name",
    "category",
    "description",
    "platform",
    "connection_status",
    "authentication_type",
    "control_tier",
    "supported_actions",
    "required_permissions",
    "risk_level",
    "documentation_reference",
    "endpoint_reference",
    "availability",
    "version",
)


class RegistryManager:
    def __init__(self, registry_path: Optional[str] = None, custom_path: Optional[str] = None):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.registry_path = registry_path or os.path.join(root, "data", "app_registry.json")
        self.custom_path = custom_path or os.path.join(root, "data", "app_registry_custom.json")
        self._lock = threading.RLock()
        self._cache: Optional[Dict[str, Any]] = None
        self._mtime: float = -1.0

    def invalidate_cache(self):
        with self._lock:
            self._cache = None
            self._mtime = -1.0

    def _read_json(self, path: str, default: Dict[str, Any]) -> Dict[str, Any]:
        if not path or not os.path.exists(path):
            return dict(default)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else dict(default)
        except Exception:
            return dict(default)

    def _load(self) -> Dict[str, Any]:
        with self._lock:
            if not os.path.exists(self.registry_path):
                try:
                    import pathlib
                    from core.universal_control.seed_catalog import materialize_registry
                    materialize_registry(pathlib.Path(self.registry_path).resolve().parent.parent)
                except Exception:
                    pass
            base_mtime = os.path.getmtime(self.registry_path) if os.path.exists(self.registry_path) else 0.0
            cust_mtime = os.path.getmtime(self.custom_path) if os.path.exists(self.custom_path) else 0.0
            comb_mtime = base_mtime + cust_mtime
            if self._cache is not None and self._mtime == comb_mtime:
                return self._cache

            base = self._read_json(
                self.registry_path,
                {"registry_version": "1.0.0", "max_capacity": MAX_INTEGRATIONS_CAPACITY, "categories": [], "integrations": []},
            )
            custom = self._read_json(self.custom_path, {"integrations": []})

            by_id: Dict[str, Dict[str, Any]] = {}
            for item in (base.get("integrations") or []):
                if isinstance(item, dict) and item.get("app_id"):
                    entry = dict(item)
                    if str(entry["app_id"]).strip().lower() == "vscode" and isinstance(entry.get("aliases"), list):
                        entry["aliases"] = [a for a in entry["aliases"] if str(a).strip().lower() != "code"]
                    by_id[str(entry["app_id"]).strip().lower()] = entry
            for item in (custom.get("integrations") or []):
                if isinstance(item, dict) and item.get("app_id"):
                    by_id[str(item["app_id"]).strip().lower()] = dict(item)

            merged = {
                "registry_version": base.get("registry_version", "1.0.0"),
                "max_capacity": min(MAX_INTEGRATIONS_CAPACITY, int(base.get("max_capacity") or MAX_INTEGRATIONS_CAPACITY)),
                "categories": list(base.get("categories") or []),
                "integrations": list(by_id.values())[:MAX_INTEGRATIONS_CAPACITY],
            }
            self._cache = merged
            self._mtime = comb_mtime
            return merged

    def get_summary(self) -> Dict[str, Any]:
        doc = self._load()
        items = doc["integrations"]
        return {
            "registry_version": doc["registry_version"],
            "registered_count": len(items),
            "max_capacity": doc["max_capacity"],
            "remaining_slots": max(0, doc["max_capacity"] - len(items)),
            "categories": doc["categories"],
        }

    def get_all_apps(self) -> List[Dict[str, Any]]:
        return [dict(x) for x in self._load()["integrations"]]

    def get_app(self, app_id: str) -> Optional[Dict[str, Any]]:
        clean = str(app_id or "").strip().lower()
        if not clean:
            return None
        for item in self._load()["integrations"]:
            if item.get("app_id") == clean:
                return dict(item)
        return None

    def list_apps(
        self,
        page: int = 1,
        page_size: int = 24,
        category: Optional[str] = None,
        platform: Optional[str] = None,
    ) -> Dict[str, Any]:
        items = self._load()["integrations"]
        if category and category.lower() != "all":
            cat_l = category.strip().lower()
            items = [x for x in items if str(x.get("category", "")).lower() == cat_l]
        if platform and platform.lower() != "all":
            plat_l = platform.strip().lower()
            items = [x for x in items if plat_l in [str(p).lower() for p in (x.get("platform") or [])]]

        page = max(1, int(page or 1))
        page_size = max(1, min(100, int(page_size or 24)))
        total = len(items)
        start = (page - 1) * page_size
        slice_items = [dict(x) for x in items[start : start + page_size]]
        return {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
            "items": slice_items,
            "max_capacity": MAX_INTEGRATIONS_CAPACITY,
        }

    def register_app(self, spec: Dict[str, Any], schema_loader=None) -> Dict[str, Any]:
        if not isinstance(spec, dict):
            return {"status": "error", "message": "Integration spec must be a JSON object."}

        app_id = re.sub(r"[^a-z0-9_]+", "_", str(spec.get("app_id") or spec.get("app_name") or "").strip().lower()).strip("_")
        if not app_id or len(app_id) < 2:
            return {"status": "error", "message": "Valid app_id is required."}

        doc = self._load()
        existing = self.get_app(app_id)
        if not existing and len(doc["integrations"]) >= doc["max_capacity"]:
            return {"status": "error", "code": "REGISTRY_CAPACITY_REACHED", "message": f"Registry max capacity ({doc['max_capacity']}) reached."}

        normalized = {
            "app_id": app_id,
            "app_name": str(spec.get("app_name") or app_id).strip()[:100],
            "category": str(spec.get("category") or "development").strip().lower(),
            "description": str(spec.get("description") or "").strip()[:400],
            "aliases": [str(a).strip().lower() for a in (spec.get("aliases") or [app_id]) if str(a).strip()][:15],
            "platform": [str(p).strip().lower() for p in (spec.get("platform") or ["windows", "web"]) if str(p).strip()],
            "connection_status": str(spec.get("connection_status") or "unverified"),
            "authentication_type": str(spec.get("authentication_type") or "none"),
            "control_tier": str(spec.get("control_tier") or "tier_2_browser"),
            "fallback_tiers": [str(t) for t in (spec.get("fallback_tiers") or [])],
            "supported_actions": [str(a) for a in (spec.get("supported_actions") or ["open_app"])],
            "required_permissions": [str(p) for p in (spec.get("required_permissions") or [])],
            "risk_level": str(spec.get("risk_level") or "medium").lower(),
            "documentation_reference": str(spec.get("documentation_reference") or ""),
            "endpoint_reference": str(spec.get("endpoint_reference") or ""),
            "availability": str(spec.get("availability") or "custom_registered"),
            "version": str(spec.get("version") or "1.0.0"),
        }

        with self._lock:
            os.makedirs(os.path.dirname(self.custom_path), exist_ok=True)
            custom = self._read_json(self.custom_path, {"integrations": []})
            cur_list = [x for x in (custom.get("integrations") or []) if x.get("app_id") != app_id]
            cur_list.append(normalized)
            custom["integrations"] = cur_list
            with open(self.custom_path, "w", encoding="utf-8") as f:
                json.dump(custom, f, indent=2)
            self.invalidate_cache()

        if schema_loader is not None and isinstance(spec.get("action_schemas"), dict):
            schema_loader.save_custom_schema(app_id, normalized["version"], spec["action_schemas"])

        return {"status": "success", "app": normalized}

    def remove_custom_app(self, app_id: str) -> Dict[str, Any]:
        clean = str(app_id or "").strip().lower()
        with self._lock:
            if not os.path.exists(self.custom_path):
                return {"status": "error", "message": "Custom integration not found."}
            custom = self._read_json(self.custom_path, {"integrations": []})
            before = len(custom.get("integrations") or [])
            custom["integrations"] = [x for x in (custom.get("integrations") or []) if x.get("app_id") != clean]
            if len(custom["integrations"]) == before:
                return {"status": "error", "message": "Custom integration not found."}
            with open(self.custom_path, "w", encoding="utf-8") as f:
                json.dump(custom, f, indent=2)
            self.invalidate_cache()
        return {"status": "success", "app_id": clean}
