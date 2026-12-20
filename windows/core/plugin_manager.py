"""
Adeet AI — Modular Plugin & Tool Extensibility Manager
Manages built-in tools + external plugins (enable/disable, permissions, configuration,
and compatibility checks) without disturbing existing integrations.
"""

import importlib.util
import json
import os
import sys
import threading
from typing import Any, Dict, List, Optional

from core.paths import get_user_data_dir


class PluginManager:
    def __init__(self, config_path: Optional[str] = None, plugins_dir: Optional[str] = None):
        data_dir = get_user_data_dir()
        self.config_path = config_path or os.path.join(data_dir, "plugins_config.json")
        self.plugins_dir = plugins_dir or os.path.join(data_dir, "plugins")
        os.makedirs(self.plugins_dir, exist_ok=True)
        self._lock = threading.RLock()
        self._custom_plugins: Dict[str, Dict[str, Any]] = {}
        self._state = self._load_state()

    def _load_state(self) -> Dict[str, Any]:
        if not os.path.exists(self.config_path):
            return {"plugins": {}}
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                d = json.load(f) or {}
            d.setdefault("plugins", {})
            return d
        except Exception:
            return {"plugins": {}}

    def _save_state(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.config_path)), exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self._state, f, indent=2)

    def discover_custom_plugins(self) -> Dict[str, Dict[str, Any]]:
        found: Dict[str, Dict[str, Any]] = {}
        if not os.path.isdir(self.plugins_dir):
            return found
        for fn in sorted(os.listdir(self.plugins_dir)):
            if not fn.endswith(".py") or fn.startswith("_"):
                continue
            fpath = os.path.join(self.plugins_dir, fn)
            mod_name = f"adeet_user_plugin_{fn[:-3]}"
            try:
                spec = importlib.util.spec_from_file_location(mod_name, fpath)
                if not spec or not spec.loader:
                    continue
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                pname = str(getattr(mod, "PLUGIN_NAME", fn[:-3])).strip()
                run_fn = getattr(mod, "run", None)
                if callable(run_fn):
                    found[pname] = {
                        "name": pname,
                        "description": str(getattr(mod, "PLUGIN_DESCRIPTION", "Custom Adeet AI plugin")),
                        "risk": str(getattr(mod, "PLUGIN_PERMISSION", "ask")),
                        "version": str(getattr(mod, "PLUGIN_VERSION", "1.0.0")),
                        "path": fpath,
                        "run": run_fn,
                        "compatible": True,
                        "source": "user_plugin",
                    }
            except Exception as e:
                found[fn[:-3]] = {
                    "name": fn[:-3],
                    "description": "Custom plugin failed to load",
                    "risk": "blocked",
                    "compatible": False,
                    "compatibility_error": str(e),
                    "path": fpath,
                    "source": "user_plugin",
                }
        with self._lock:
            self._custom_plugins = found
        return found

    def get_plugin_state(self, name: str, default_risk: str = "safe") -> Dict[str, Any]:
        with self._lock:
            st = (self._state.get("plugins") or {}).get(name) or {}
            return {
                "enabled": bool(st.get("enabled", True)),
                "permission": str(st.get("permission", default_risk)),
                "config": dict(st.get("config") or {}),
            }

    def is_enabled(self, name: str) -> bool:
        return self.get_plugin_state(name).get("enabled", True)

    def configure_plugin(
        self,
        name: str,
        enabled: Optional[bool] = None,
        permission: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            cur = (self._state["plugins"]).setdefault(name, {"enabled": True})
            if enabled is not None:
                cur["enabled"] = bool(enabled)
            if permission in ("safe", "ask", "blocked"):
                cur["permission"] = permission
            if isinstance(config, dict):
                cur["config"] = config
            self._save_state()
            return {"status": "success", "name": name, **self.get_plugin_state(name)}

    def list_all_plugins(self) -> Dict[str, Any]:
        from agent.tools import get_orchestrated_tools
        cat = get_orchestrated_tools()
        builtin_items = cat.get("tools", [])
        custom_map = self.discover_custom_plugins()
        out: List[Dict[str, Any]] = []

        for t in builtin_items:
            name = t["name"]
            st = self.get_plugin_state(name, default_risk=t.get("risk", "safe"))
            out.append({
                "name": name,
                "source": "builtin_tool",
                "provider": t.get("provider"),
                "description": t.get("description"),
                "enabled": st["enabled"],
                "permission": st["permission"],
                "compatible": bool(t.get("available", True)),
                "compatibility_note": t.get("availability_note", ""),
                "config": st["config"],
            })

        for name, cp in custom_map.items():
            st = self.get_plugin_state(name, default_risk=cp.get("risk", "ask"))
            out.append({
                "name": name,
                "source": "user_plugin",
                "provider": "local_plugin_dir",
                "description": cp.get("description"),
                "enabled": st["enabled"],
                "permission": st["permission"],
                "compatible": bool(cp.get("compatible", True)),
                "compatibility_note": cp.get("compatibility_error", ""),
                "config": st["config"],
            })

        return {"status": "success", "count": len(out), "plugins_dir": self.plugins_dir, "plugins": out}


plugin_manager = PluginManager()
