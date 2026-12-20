"""
Base definitions and safe path validation for AdeetAI agent tools.
Safely authorizes workspace directories and Windows Desktop destinations.
"""

from core.paths import (
    get_desktop_dir,
    get_authorized_roots,
    resolve_safe_path,
    SecurityBoundaryError
)

__all__ = ["get_desktop_dir", "get_authorized_roots", "resolve_safe_path", "SecurityBoundaryError"]
