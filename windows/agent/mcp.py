"""
Model Context Protocol (MCP) and Tool Extensibility Manager for AdeetAI.
Allows outside tools to be loaded and called via configuration in mcp_servers.json.
"""

import os
import json
import subprocess
from typing import Dict, Any, List, Optional

try:
    from core.paths import get_user_data_dir
    MCP_CONFIG_PATH = os.path.join(get_user_data_dir(), "mcp_servers.json")
except Exception:
    MCP_CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "mcp_servers.json")

class MCPManager:
    def __init__(self, config_path: str = MCP_CONFIG_PATH):
        self.config_path = config_path
        self.servers: Dict[str, Dict[str, Any]] = self._load_config()

    def _load_config(self) -> Dict[str, Dict[str, Any]]:
        if not os.path.exists(self.config_path):
            sample = {
                "mcpServers": {
                    "filesystem": {
                        "command": "npx",
                        "args": ["-y", "@modelcontextprotocol/server-filesystem", "."],
                        "enabled": False,
                        "risk": "ask"
                    }
                }
            }
            try:
                with open(self.config_path, "w", encoding="utf-8") as f:
                    json.dump(sample, f, indent=2)
                return sample.get("mcpServers", {})
            except Exception:
                return {}
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("mcpServers", {})
        except Exception:
            return {}

    def list_servers(self) -> List[Dict[str, Any]]:
        out = []
        for name, cfg in self.servers.items():
            out.append({
                "name": name,
                "command": cfg.get("command"),
                "args": cfg.get("args", []),
                "enabled": cfg.get("enabled", False),
                "risk": cfg.get("risk", "ask")
            })
        return out

    def toggle_server(self, name: str, enabled: bool) -> bool:
        if name in self.servers:
            self.servers[name]["enabled"] = enabled
            try:
                with open(self.config_path, "w", encoding="utf-8") as f:
                    json.dump({"mcpServers": self.servers}, f, indent=2)
                return True
            except Exception:
                return False
        return False

MCP_REGISTRY = MCPManager()
