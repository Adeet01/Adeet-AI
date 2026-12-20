"""
Lazy Action Schema Loader (`data/app_schemas/<app_id>.json`).
Prevents loading all 250 integration parameter schemas into AI context; only requested schemas
are loaded from disk and cached in a bounded LRU cache.
"""

import json
import os
import threading
from collections import OrderedDict
from typing import Any, Dict, Optional


class SchemaLoader:
    def __init__(self, schema_dir: Optional[str] = None, cache_limit: int = 48, custom_schema_dir: Optional[str] = None):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.schema_dir = schema_dir or os.path.join(root, "data", "app_schemas")
        self.custom_schema_dir = custom_schema_dir
        self.cache_limit = max(8, int(cache_limit or 48))
        self._lock = threading.RLock()
        self._cache: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()

    def load_schema(self, app_id: str) -> Optional[Dict[str, Any]]:
        clean = str(app_id or "").strip().lower()
        if not clean:
            return None
        with self._lock:
            if clean in self._cache:
                self._cache.move_to_end(clean)
                return self._cache[clean]
            fp = None
            if self.custom_schema_dir:
                cand = os.path.join(self.custom_schema_dir, f"{clean}.json")
                if os.path.exists(cand):
                    fp = cand
            if fp is None:
                cand = os.path.join(self.schema_dir, f"{clean}.json")
                if os.path.exists(cand):
                    fp = cand
            if fp is None:
                return None
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._cache[clean] = data
                if len(self._cache) > self.cache_limit:
                    self._cache.popitem(last=False)
                return data
            except Exception:
                return None

    def get_action_schema(self, app_id: str, action_name: str) -> Optional[Dict[str, Any]]:
        doc = self.load_schema(app_id)
        if not doc:
            return None
        actions = doc.get("actions") or {}
        if action_name in actions:
            return dict(actions[action_name])
        return None

    def save_custom_schema(self, app_id: str, version: str, actions: Dict[str, Any]):
        clean = str(app_id or "").strip().lower()
        if not clean:
            return
        target_dir = self.custom_schema_dir or self.schema_dir
        os.makedirs(target_dir, exist_ok=True)
        fp = os.path.join(target_dir, f"{clean}.json")
        payload = {"app_id": clean, "version": version or "1.0.0", "actions": actions or {}}
        with self._lock:
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            self._cache.pop(clean, None)

    def loaded_cache_size(self) -> int:
        with self._lock:
            return len(self._cache)
