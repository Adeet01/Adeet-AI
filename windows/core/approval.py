"""
Approval utilities for human-in-the-loop actions.

Provides a simple console prompt to request explicit user consent before
performing potentially destructive operations such as overwriting files or
installing untrusted dependencies.
"""

import sys

"""
Approval utilities for human-in-the-loop actions.

Provides a simple console prompt to request explicit user consent before
performing potentially destructive operations such as overwriting files or
installing untrusted dependencies.
"""

import sys

def request_user_approval(message: str) -> bool:
    """Prompt the user for explicit interactive yes/no approval.

    Fails closed (returns False) in non-interactive/headless contexts or on EOF.
    """
    try:
        if not sys.stdin or not hasattr(sys.stdin, 'isatty') or not sys.stdin.isatty():
            return False
        resp = input(f"[APPROVAL REQUIRED] {message} (y/N): ").strip().lower()
    except (EOFError, Exception):
        return False
    return resp.startswith('y')
