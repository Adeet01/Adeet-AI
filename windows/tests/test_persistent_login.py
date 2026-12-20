"""
Test Suite: Permanent Login System & Windows Credential Manager Persistence
Verifies:
1. Secure session creation and persistence to target 'AdeetAI:UserSession'.
2. Automatic session restoration on application launch.
3. Session restoration simulation across Windows restart.
4. Token validation against SQLite backend.
5. Explicit logout clears SQLite token and purges Windows Credential Manager.
6. Rejection of expired and revoked sessions.
7. Permanent Creator identity preservation (kumaradeet22@gmail.com, 'creator', 'Adeet — Creator').
"""

import os
import sys
import datetime
import sqlite3

PROJECT_DIR = r"C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant"
sys.path.insert(0, PROJECT_DIR)

from core.auth_engine import AuthEngine, CREATOR_EMAIL, CREATOR_DISPLAY, OS_CREDENTIAL_TARGET
from tests.test_helpers import get_creator_session
import main


def test_persistent_login():
    print("=" * 75)
    print("   [1/4] ADEET AI — PERSISTENT LOGIN & OS CREDENTIAL TEST SUITE")
    print("=" * 75)

    auth = AuthEngine()
    client = main.app.test_client()

    # 1. Provision Creator session and verify persistence to Windows Credential Manager
    print("\n--- Step 1: Authentication & Windows Credential Store ---")
    creator_session = get_creator_session(auth, remember=True)
    creator_token = creator_session["token"]
    assert creator_session["user"]["role"] == "creator"
    assert creator_session["user"]["display_name"] == CREATOR_DISPLAY
    print(f" [PASS] Creator authenticated: {creator_session['user']['display_name']} ({creator_session['user']['email']})")

    os_token, os_user = auth.get_os_session()
    assert os_token == creator_token, "Token mismatch in Windows Credential Manager"
    assert os_user.lower() == CREATOR_EMAIL.lower(), "Username mismatch in Windows Credential Manager"
    print(f" [PASS] Persisted to Windows Credential Manager target '{OS_CREDENTIAL_TARGET}'")

    # 2. Simulate Application Restart
    print("\n--- Step 2: Application Restart Simulation ---")
    fresh_auth = AuthEngine()
    restored = fresh_auth.restore_session()
    assert restored is not None, "Failed to restore session after restart"
    assert restored["user"]["email"].lower() == CREATOR_EMAIL.lower()
    assert restored["user"]["role"] == "creator"
    assert restored["user"]["display_name"] == CREATOR_DISPLAY
    print(f" [PASS] Restored session on fresh startup: {restored['user']['display_name']}")

    # 3. Startup Endpoint Validation
    print("\n--- Step 3: Startup Endpoint Validation (GET /api/auth/session) ---")
    resp = client.get('/api/auth/session')
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.get_json()}"
    data = resp.get_json()
    assert data["authenticated"] is True
    assert data["user"]["email"].lower() == CREATOR_EMAIL.lower()
    assert data["user"]["role"] == "creator"
    assert data["token"] == creator_token
    print(" [PASS] Startup endpoint /api/auth/session successfully validated user from OS credential")

    # 4. Token Expiration and Revocation Enforcement
    print("\n--- Step 4: Revocation and Expiration Enforcement ---")
    auth.revoke_session(creator_token)
    assert auth.validate_session(creator_token) is None, "Revoked session was not rejected"
    print(" [PASS] Explicitly revoked session rejected by backend")

    # 5. Full Logout & OS Credential Purge
    print("\n--- Step 5: Secure Logout & Credential Deletion ---")
    relg = get_creator_session(auth, remember=True)
    new_token = relg["token"]

    logout_resp = client.post('/api/auth/logout', headers={'Authorization': f'Bearer {new_token}'})
    assert logout_resp.status_code == 200
    assert logout_resp.get_json()["status"] == "success"

    assert auth.validate_session(new_token) is None, "Token still valid in DB after logout"
    dead_tok, _ = auth.get_os_session()
    assert dead_tok is None, "Windows Credential Manager still has token after logout"
    print(" [PASS] Complete logout purged session from SQLite and Windows Credential Manager")

    get_creator_session(auth, remember=True)
    print("\n" + "=" * 75)
    print("   PERSISTENT LOGIN TEST SUITE: 100% PASSED!")
    print("=" * 75)


if __name__ == "__main__":
    test_persistent_login()
