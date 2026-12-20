"""
Shared test helper for Adeet AI test suites.
Provisions authenticated sessions for the Creator account without
requiring a PBKDF2 password (Creator authenticates via Google/Firebase in production).
"""

import sys
import os

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from core.auth_engine import AuthEngine, CREATOR_EMAIL, CREATOR_NAME, CREATOR_DISPLAY


def get_creator_session(auth: AuthEngine, remember: bool = True):
    """
    Provisions a valid Creator session by looking up the Creator user record
    and calling _create_session() directly. This bypasses the PBKDF2/cross-provider
    gate because the canonical Creator authenticates via Google/Firebase, not local password.
    Returns dict with status, user, token — same shape as auth.login().
    """
    with auth._get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE LOWER(email) = ?", (CREATOR_EMAIL,))
        row = cursor.fetchone()
        if not row:
            raise RuntimeError(f"Creator account {CREATOR_EMAIL} not found in database")

    user_id = row["id"]
    email = row["email"]
    name = row["name"]
    role = row["role"]
    is_creator = (email.lower() == CREATOR_EMAIL and role == "creator")

    days = 90 if remember else 1
    token = auth._create_session(user_id, email, name, days=days, remember=remember)

    if remember:
        auth.save_os_session(token, email)

    display_name = CREATOR_DISPLAY if is_creator else name

    return {
        "status": "success",
        "message": f"Test session for {display_name}",
        "user": {
            "id": user_id,
            "email": email,
            "name": name,
            "display_name": display_name,
            "role": role,
            "is_creator": is_creator,
            "auth_provider": row["auth_provider"] if "auth_provider" in row.keys() else "google",
            "email_verified": True
        },
        "token": token
    }
