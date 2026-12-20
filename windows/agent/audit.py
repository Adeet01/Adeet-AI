"""
Audit Logging and Safety Policies for AdeetAI Autonomous Agent.
Audit log of every action persisted to a clean readable JSONL / Markdown file.
"""

import os
import json
import time
from typing import Dict, Any, Optional

try:
    from core.paths import get_user_data_dir
    AUDIT_LOG_FILE = os.path.join(get_user_data_dir(), "agent_audit.log")
except Exception:
    AUDIT_LOG_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "agent_audit.log")

def log_agent_action(tool_name: str, args: Dict[str, Any], risk: str, status: str, result: Dict[str, Any], user_approved: Optional[bool] = None):
    try:
        from agent.permissions import redact_secrets
        entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
            "tool": tool_name,
            "risk": risk,
            "args": json.loads(redact_secrets(json.dumps(args))),
            "status": status,
            "approved": user_approved,
            "result_summary": redact_secrets(str(result)[:300])
        }
        with open(AUDIT_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass

def get_recent_audit_logs(limit: int = 50):
    if not os.path.exists(AUDIT_LOG_FILE):
        return []
    try:
        logs = []
        with open(AUDIT_LOG_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    logs.append(json.loads(line))
        return logs[-limit:]
    except Exception:
        return []
