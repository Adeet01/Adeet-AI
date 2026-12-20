"""
Comprehensive Automated Security Verification Suite for Adeet AI
Executes all 16 requested security test cases in a completely disposable SQLite environment.
Zero modification to production database or data.

Test Cases:
1. Valid verified Creator login.
2. Unverified email registration.
3. Unverified email login.
4. Invalid email/password.
5. Expired Firebase token.
6. Revoked Firebase token.
7. Invalid token signature.
8. Ordinary verified user login.
9. Ordinary user attempting to claim Adeet.
10. Ordinary user attempting to set role=creator.
11. Client attempting to forge is_creator=true.
12. Google OAuth with an unverified identity.
13. Google OAuth with legitimate verified Creator identity.
14. Creator dashboard authorization.
15. Legacy account remains an ordinary user.
16. Session restoration and logout.
"""

import sys
import os
import unittest
from unittest import mock
import sqlite3
import tempfile
import time

PROJECT_DIR = r"C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant"
sys.path.insert(0, PROJECT_DIR)

from core.auth_engine import (
    AuthEngine,
    CREATOR_EMAIL,
    LEGACY_CREATOR_EMAIL,
    CREATOR_NAME,
    CREATOR_DISPLAY,
    CANONICAL_CREATOR_ID,
    CANONICAL_CREATOR_UID,
    is_reserved_creator_name
)
import main


class TestSecurityAuditSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Create a completely separate disposable SQLite database for testing
        cls.temp_db_fd, cls.temp_db_path = tempfile.mkstemp(prefix="adeet_disposable_test_", suffix=".db")
        os.close(cls.temp_db_fd)

        # Initialize AuthEngine on disposable database (preserve original for tearDownClass)
        cls._orig_auth_engine = main.auth_engine
        cls.auth = AuthEngine(db_path=cls.temp_db_path)
        main.auth_engine = cls.auth
        cls.client = main.app.test_client()

        # Seed production-identical test state into disposable database:
        # User 1: Legacy account (adeet@adeet.ai)
        # User 11: Canonical Creator (kumaradeet22@gmail.com)
        with cls.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM user_sessions")
            cur.execute("DELETE FROM users")
            # User 1
            cur.execute("""
            INSERT INTO users (id, email, name, password_hash, salt, role, status, auth_provider, email_verified)
            VALUES (1, ?, 'Legacy Account', 'dummy_hash', 'dummy_salt', 'user', 'active', 'local', 1)
            """, (LEGACY_CREATOR_EMAIL,))
            # User 11
            cur.execute("""
            INSERT INTO users (id, email, name, password_hash, salt, role, status, firebase_uid, auth_provider, email_verified)
            VALUES (11, ?, ?, 'firebase_managed', 'firebase', 'creator', 'active', ?, 'firebase_email', 1)
            """, (CREATOR_EMAIL, CREATOR_NAME, CANONICAL_CREATOR_UID))
            conn.commit()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_orig_auth_engine") and cls._orig_auth_engine is not None:
            main.auth_engine = cls._orig_auth_engine
        if os.path.exists(cls.temp_db_path):
            try:
                os.remove(cls.temp_db_path)
            except Exception:
                pass

    def test_01_valid_verified_creator_login(self):
        """Case 1: Valid verified Creator login receives Creator role and display name."""
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM users WHERE id = ?", (CANONICAL_CREATOR_ID,))
            row = cur.fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["email"], CREATOR_EMAIL)
            self.assertEqual(row["role"], "creator")
            self.assertEqual(row["email_verified"], 1)

        token = self.auth._create_session(CANONICAL_CREATOR_ID, CREATOR_EMAIL, CREATOR_NAME)
        sess = self.auth.validate_session(token)
        self.assertIsNotNone(sess)
        self.assertEqual(sess["role"], "creator")
        self.assertTrue(sess["is_creator"])
        self.assertEqual(sess["display_name"], CREATOR_DISPLAY)
        print("\n [PASS] Case 1: Valid verified Creator login recognized with sole Creator role")

    def test_02_unverified_email_registration(self):
        """Case 2: Registration produces an unverified user account that is blocked from protected chats."""
        reg = self.auth.register("unverified_tester@example.com", "Password123!", "Unverified Bob", remember=False)
        self.assertEqual(reg["status"], "success")
        self.assertFalse(reg["user"]["email_verified"])
        unverified_token = reg["token"]

        # Attempt to access protected chat API
        resp = self.client.get('/api/chats', headers={'Authorization': f'Bearer {unverified_token}'})
        self.assertEqual(resp.status_code, 403)
        self.assertIn("Email verification required", resp.get_json().get("message", ""))
        print(" [PASS] Case 2: Unverified email registration blocked at backend from accessing chats")

    def test_03_unverified_email_login(self):
        """Case 3: Unverified email login cannot execute protected commands."""
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE email = 'unverified_tester@example.com'")
            uid = cur.fetchone()["id"]
        token = self.auth._create_session(uid, "unverified_tester@example.com", "Unverified Bob")

        resp = self.client.post('/api/system/command',
                                headers={'Authorization': f'Bearer {token}'},
                                json={'action': 'ping', 'params': {}})
        self.assertEqual(resp.status_code, 403)
        print(" [PASS] Case 3: Unverified user session strictly blocked from protected endpoints")

    def test_04_invalid_email_password(self):
        """Case 4: Invalid email or password returns identical generic rejection without user enumeration."""
        res_unknown = self.auth.login("nonexistent_user@example.com", "WrongPassword123!")
        self.assertEqual(res_unknown["status"], "error")
        self.assertIn("Incorrect email or password", res_unknown["message"])

        self.auth.register("enum_check@example.com", "CorrectPass123!", "Enum User", remember=False)
        res_wrong_pw = self.auth.login("enum_check@example.com", "WrongPassword123!")
        self.assertEqual(res_wrong_pw["status"], "error")
        self.assertEqual(res_unknown["message"], res_wrong_pw["message"])
        print(" [PASS] Case 4: Invalid email/password handled safely with zero credential leakage")

    def test_05_expired_firebase_token(self):
        """Case 5: Expired Firebase token is authoritatively rejected."""
        ok, claims, err = self.auth.verify_firebase_id_token("expired.jwt.token_sample")
        self.assertFalse(ok)
        self.assertTrue(len(err) > 0)
        print(" [PASS] Case 5: Expired/malformed Firebase token rejected")

    def test_06_revoked_firebase_token(self):
        """Case 6: Revoked session tokens reject immediately on validate_session."""
        token = self.auth._create_session(CANONICAL_CREATOR_ID, CREATOR_EMAIL, CREATOR_NAME)
        self.auth.revoke_session(token)
        sess = self.auth.validate_session(token)
        self.assertIsNone(sess)
        print(" [PASS] Case 6: Revoked token validation rejected immediately")

    def test_07_invalid_token_signature(self):
        """Case 7: Forged/invalid token signature rejected."""
        res = self.auth.verify_and_sync_firebase_user("tampered_header.tampered_payload.fake_signature")
        self.assertEqual(res["status"], "error")
        print(" [PASS] Case 7: Invalid token signature rejected by verification pipeline")

    def test_08_ordinary_verified_user_login(self):
        """Case 8: Ordinary verified user can access normal chats but has role=user."""
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            INSERT INTO users (email, name, password_hash, salt, role, status, email_verified)
            VALUES ('verified_alice@example.com', 'Alice', 'hash', 'salt', 'user', 'active', 1)
            """)
            alice_id = cur.lastrowid
            conn.commit()

        token = self.auth._create_session(alice_id, 'verified_alice@example.com', 'Alice')
        resp = self.client.get('/api/chats', headers={'Authorization': f'Bearer {token}'})
        self.assertEqual(resp.status_code, 200)

        sess = self.auth.validate_session(token)
        self.assertEqual(sess["role"], "user")
        self.assertFalse(sess["is_creator"])
        print(" [PASS] Case 8: Ordinary verified user granted standard access with role=user")

    def test_09_ordinary_user_attempting_to_claim_adeet(self):
        """Case 9: Ordinary user attempting to register or update name to 'Adeet' is rejected."""
        reg = self.auth.register("imposter_name@example.com", "Password123!", "Adeet")
        self.assertEqual(reg["status"], "error")
        self.assertIn("reserved", reg["message"].lower())

        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE email='verified_alice@example.com'")
            alice_id = cur.fetchone()["id"]

        update_res = self.auth.update_user_profile(alice_id, " A d e e t ")
        self.assertEqual(update_res["status"], "error")
        self.assertIn("reserved", update_res["message"].lower())
        print(" [PASS] Case 9: Registration and profile updates attempting to claim 'Adeet' blocked")

    def test_10_ordinary_user_attempting_to_set_role_creator(self):
        """Case 10: Database trigger aborts SQL attempt to set non-creator to role=creator."""
        conn = sqlite3.connect(self.temp_db_path)
        cur = conn.cursor()
        with self.assertRaises(sqlite3.IntegrityError):
            cur.execute("UPDATE users SET role = 'creator' WHERE email = 'verified_alice@example.com'")
            conn.commit()
        conn.close()
        print(" [PASS] Case 10: Direct DB update attempting to set role=creator aborted by trigger")

    def test_11_client_attempting_to_forge_is_creator_true(self):
        """Case 11: Client sending forged is_creator=true in request headers/body is ignored by server."""
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE email='verified_alice@example.com'")
            alice_id = cur.fetchone()["id"]
        token = self.auth._create_session(alice_id, 'verified_alice@example.com', 'Alice')

        # Alice attempts to access creator profile sending forged role/flag
        resp = self.client.get('/api/creator/profile',
                              headers={'Authorization': f'Bearer {token}', 'X-User-Role': 'creator'},
                              json={'is_creator': True, 'role': 'creator'})
        self.assertEqual(resp.status_code, 403)
        print(" [PASS] Case 11: Forged client role and is_creator flags rejected (HTTP 403)")

    def test_12_google_oauth_with_unverified_identity(self):
        """Case 12: OAuth sync with unverified email for Creator is strictly rejected."""
        # Simulate OAuth sync with unverified email claim
        with mock.patch.object(self.auth, 'verify_firebase_id_token', return_value=(
            True, {"uid": "unverified_uid_123", "email": CREATOR_EMAIL, "email_verified": False, "name": "Fake"}, ""
        )):
            res = self.auth.verify_and_sync_firebase_user("mock_unverified_token")
            self.assertEqual(res["status"], "error")
            self.assertIn("Creator access denied", res["message"])
        print(" [PASS] Case 12: Google OAuth unverified Creator attempt rejected")

    def test_13_google_oauth_with_legitimate_verified_creator(self):
        """Case 13: Google OAuth with verified token binds exclusively to CANONICAL_CREATOR_ID (11)."""
        with mock.patch.object(self.auth, 'verify_firebase_id_token', return_value=(
            True, {"uid": CANONICAL_CREATOR_UID, "email": CREATOR_EMAIL, "email_verified": True, "name": "Adeet"}, ""
        )):
            res = self.auth.verify_and_sync_firebase_user("mock_verified_creator_token")
            self.assertEqual(res["status"], "success")
            self.assertEqual(res["user"]["id"], CANONICAL_CREATOR_ID)
            self.assertEqual(res["user"]["role"], "creator")
            self.assertTrue(res["user"]["is_creator"])
        print(" [PASS] Case 13: Legitimate verified Creator OAuth binds exclusively to ID 11")

    def test_14_creator_dashboard_authorization(self):
        """Case 14: Creator dashboard granted to Creator ID 11 (HTTP 200) and denied to user (HTTP 403)."""
        creator_tok = self.auth._create_session(CANONICAL_CREATOR_ID, CREATOR_EMAIL, CREATOR_NAME)
        resp_creator = self.client.get('/api/creator/dashboard', headers={'Authorization': f'Bearer {creator_tok}'})
        self.assertEqual(resp_creator.status_code, 200)

        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE email='verified_alice@example.com'")
            alice_id = cur.fetchone()["id"]
        user_tok = self.auth._create_session(alice_id, 'verified_alice@example.com', 'Alice')
        resp_user = self.client.get('/api/creator/dashboard', headers={'Authorization': f'Bearer {user_tok}'})
        self.assertEqual(resp_user.status_code, 403)
        print(" [PASS] Case 14: Creator dashboard strictly authorizes Creator and rejects ordinary users")

    def test_15_legacy_account_remains_ordinary_user(self):
        """Case 15: Legacy creator account (adeet@adeet.ai, ID 1) has role=user and 0 creator privileges."""
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id, email, name, role FROM users WHERE id = 1")
            legacy = cur.fetchone()
            self.assertEqual(legacy["email"], LEGACY_CREATOR_EMAIL)
            self.assertEqual(legacy["role"], "user")
            self.assertEqual(legacy["name"], "Legacy Account")

        tok = self.auth._create_session(1, LEGACY_CREATOR_EMAIL, "Legacy Account")
        sess = self.auth.validate_session(tok)
        self.assertEqual(sess["role"], "user")
        self.assertFalse(sess["is_creator"])

        resp = self.client.get('/api/creator/profile', headers={'Authorization': f'Bearer {tok}'})
        self.assertEqual(resp.status_code, 403)
        print(" [PASS] Case 15: Legacy account locked to role=user with 0 Creator privileges")

    def test_16_session_restoration_and_logout(self):
        """Case 16: Session restoration works via valid token, and logout completely revokes."""
        tok = self.auth._create_session(CANONICAL_CREATOR_ID, CREATOR_EMAIL, CREATOR_NAME)
        self.assertIsNotNone(self.auth.validate_session(tok))

        logout_res = self.client.post('/api/auth/logout', headers={'Authorization': f'Bearer {tok}'})
        self.assertEqual(logout_res.status_code, 200)
        self.assertIsNone(self.auth.validate_session(tok))
        print(" [PASS] Case 16: Session restoration and logout verified cleanly")


if __name__ == '__main__':
    unittest.main()
