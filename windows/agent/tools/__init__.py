"""
AdeetAI Tool Registry
Auto-discovers and registers every tool module in agent/tools/.
Adding a new tool only requires adding a Python file with:
- TOOL_NAME: str
- TOOL_DESCRIPTION: str
- TOOL_RISK: "safe" | "ask" | "blocked"
- TOOL_SCHEMA: dict
- run(**kwargs) -> dict
"""

import os
import importlib
from typing import Dict, Any, List, Callable

TOOLS_REGISTRY: Dict[str, Dict[str, Any]] = {}

_BUILTIN_TOOL_MODULES = [
    "analyze_image", "create_directory", "desktop_control", "edit_file", "fetch_url",
    "get_system_stats", "list_directory", "memory_save", "memory_search",
    "notify", "obscura_browser", "open_app", "open_url", "read_file", "run_command",
    "run_python", "schedule_task", "screen_capture", "search_files",
    "search_web", "spawn_subagent", "write_file",
]


def _preload_frozen_builtins():
    # Static import hints so PyInstaller bundles every built-in agent tool module into PYZ.
    def _try(fn):
        try:
            fn()
        except Exception:
            pass
    _try(lambda: __import__("agent.tools.analyze_image"))
    _try(lambda: __import__("agent.tools.create_directory"))
    _try(lambda: __import__("agent.tools.desktop_control"))
    _try(lambda: __import__("agent.tools.edit_file"))
    _try(lambda: __import__("agent.tools.fetch_url"))
    _try(lambda: __import__("agent.tools.get_system_stats"))
    _try(lambda: __import__("agent.tools.list_directory"))
    _try(lambda: __import__("agent.tools.memory_save"))
    _try(lambda: __import__("agent.tools.memory_search"))
    _try(lambda: __import__("agent.tools.notify"))
    _try(lambda: __import__("agent.tools.obscura_browser"))
    _try(lambda: __import__("agent.tools.open_app"))
    _try(lambda: __import__("agent.tools.open_url"))
    _try(lambda: __import__("agent.tools.read_file"))
    _try(lambda: __import__("agent.tools.run_command"))
    _try(lambda: __import__("agent.tools.run_python"))
    _try(lambda: __import__("agent.tools.schedule_task"))
    _try(lambda: __import__("agent.tools.screen_capture"))
    _try(lambda: __import__("agent.tools.search_files"))
    _try(lambda: __import__("agent.tools.search_web"))
    _try(lambda: __import__("agent.tools.spawn_subagent"))
    _try(lambda: __import__("agent.tools.write_file"))


def _auto_discover_tools():
    _preload_frozen_builtins()
    tools_dir = os.path.dirname(__file__)
    module_names = []
    if os.path.isdir(tools_dir):
        for filename in os.listdir(tools_dir):
            if filename.endswith(".py") and not filename.startswith(("_", "base")):
                module_names.append(filename[:-3])
    for mod_name in _BUILTIN_TOOL_MODULES:
        if mod_name not in module_names:
            module_names.append(mod_name)

    for module_name in module_names:
        try:
            mod = importlib.import_module(f"agent.tools.{module_name}")
            tool_name = getattr(mod, "TOOL_NAME", module_name)
            description = getattr(mod, "TOOL_DESCRIPTION", "")
            risk = getattr(mod, "TOOL_RISK", "safe")
            schema = getattr(mod, "TOOL_SCHEMA", {
                "name": tool_name,
                "description": description,
                "parameters": {}
            })
            run_fn = getattr(mod, "run", None)

            if run_fn and callable(run_fn):
                TOOLS_REGISTRY[tool_name] = {
                    "name": tool_name,
                    "description": description,
                    "risk": risk,
                    "schema": schema,
                    "run": run_fn,
                    "module": module_name
                }
        except Exception:
            pass

# Run discovery on import
_auto_discover_tools()

def get_tool(name: str) -> Dict[str, Any]:
    return TOOLS_REGISTRY.get(name)

def get_all_tool_schemas() -> List[Dict[str, Any]]:
    return [t["schema"] for t in TOOLS_REGISTRY.values()]

def get_all_tools() -> Dict[str, Dict[str, Any]]:
    return TOOLS_REGISTRY

def get_orchestrated_tools() -> Dict[str, Any]:
    from core.tool_orchestrator import build_orchestrated_tool_catalog
    return build_orchestrated_tool_catalog(TOOLS_REGISTRY)

# Backwards compatibility export
AVAILABLE_TOOLS = {name: data["run"] for name, data in TOOLS_REGISTRY.items()}
TOOL_SCHEMAS = get_all_tool_schemas()
