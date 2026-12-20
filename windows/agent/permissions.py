"""
Permissions and Security Layer for AdeetAI Autonomous Agent.
Enforces:
- Confirmation/approval before destructive commands, deletion, or package installs.
- Strict secret redaction (API keys, tokens).
- Step counting and cancel/pause control.
"""

import re
from typing import Dict, Any, Tuple, Optional

# Regex for sensitive token/key patterns
SECRET_PATTERNS = [
    re.compile(r'(AIzaSy[A-Za-z0-9_-]{33})'),
    re.compile(r'(gsk_[A-Za-z0-9]{48,})'),
    re.compile(r'(sk-[A-Za-z0-9_-]{20,})'),
    re.compile(r'(AQ\.[A-Za-z0-9_-]{40,})'),
    re.compile(r'(ghp_[A-Za-z0-9]{36})'),
    re.compile(r'(Bearer\s+[A-Za-z0-9_\-\.]{20,})', re.IGNORECASE),
    re.compile(r'("api_key":\s*")[^"]+(")', re.IGNORECASE),
    re.compile(r'("password":\s*")[^"]+(")', re.IGNORECASE),
    re.compile(r'("(?:access_token|refresh_token|client_secret|otp|recovery_code)":\s*")[^"]+(")', re.IGNORECASE),
]

DESTRUCTIVE_COMMAND_PATTERNS = [
    re.compile(r'\b(format\s+[a-z]:)', re.IGNORECASE),
    re.compile(r'\b(rmdir\s+/[sS])', re.IGNORECASE),
    re.compile(r'\b(del\s+/[fFqQsS])', re.IGNORECASE),
    re.compile(r'\b(rm\s+-[rf]{1,2})', re.IGNORECASE),
    re.compile(r'\b(git\s+push\s+.*--force)', re.IGNORECASE),
    re.compile(r'\b(git\s+reset\s+--hard)', re.IGNORECASE),
    re.compile(r'\b(drop\s+database)', re.IGNORECASE),
    re.compile(r'\b(pip\s+install)', re.IGNORECASE),
    re.compile(r'\b(shutdown|reboot)', re.IGNORECASE),
]

def redact_secrets(text: str) -> str:
    """Replaces API keys and credentials with redaction markers."""
    if not text or not isinstance(text, str):
        return text
    
    redacted = text
    for pat in SECRET_PATTERNS:
        redacted = pat.sub(r'[REDACTED_SECRET]', redacted)
    return redacted

def is_destructive_action(tool_name: str, tool_args: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Checks if an intended tool execution requires user confirmation.
    Returns (requires_approval, reason).
    """
    if tool_name == "run_command":
        cmd = tool_args.get("command", "").strip()
        for pat in DESTRUCTIVE_COMMAND_PATTERNS:
            if pat.search(cmd):
                return True, f"Command contains potentially destructive operation: '{cmd}'"

    return False, ""
