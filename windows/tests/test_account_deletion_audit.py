"""
Comprehensive Account Deletion & Lifecycle Security Audit
Tests:
1. Creator protection: deletion of Creator account (kumaradeet22@gmail.com / role 'creator') is blocked.
2. Independent Suspend: user status -> 'disabled' and sessions invalidated.
3. Independent Activate: user status -> 'active'.
4. Independent Delete: complete foreign-key cleanup across users, sessions, conversations, messages, fcm_tokens.
5. Atomic Transaction Integrity: simulated failure mid-deletion triggers complete rollback with zero orphaned/partial deletes.
"""

import sys
import os
import unittest
import sqlite3
from unittest.mock import patch

PROJECT_DIR = r"C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant"
sys.path.insert(0, PROJECT_DIR)

from core.auth_engine import AuthEngine, CREATOR_EMAIL, CREATOR_NAME


class TestAccountDeletionAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auth = AuthEngine()

    def test_01_creator_account_cannot_be_deleted(self):
        """Audit: Creator account must never be deletable."""
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE LOWER(email) = ?", (CREATOR_EMAIL.lower(),))
            creator_id = cur.fetchone()["id"]

        res = self.auth.delete_user(creator_id)
        self.assertEqual(res["status"], "error")
        self.assertIn("creator identity is permanent", res["message"].lower())

        # Verify Creator account still exists and is untouched
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM users WHERE id = ?", (creator_id,))
            creator_row = cur.fetchone()
            self.assertIsNotNone(creator_row)
            self.assertEqual(creator_row["role"], "creator")
        print("\n [PASS] Creator account deletion is strictly blocked.")

    def test_02_independent_suspend_and_activate(self):
        """Audit: Suspend and Activate operate independently and invalidate sessions."""
        reg = self.auth.register("lifecycle_tester@example.com", "SecurePass123!", "Lifecycle User", remember=False)
        self.assertEqual(reg["status"], "success")
        uid = reg["user"]["id"]
        token = reg["token"]

        # 1. Suspend
        susp_res = self.auth.set_user_status(uid, "disabled")
        self.assertEqual(susp_res["status"], "success")
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT status FROM users WHERE id = ?", (uid,))
            self.assertEqual(cur.fetchone()["status"], "disabled")
            cur.execute("SELECT is_revoked FROM user_sessions WHERE user_id = ?", (uid,))
            self.assertEqual(cur.fetchone()["is_revoked"], 1)

        # 2. Validate session fails on suspended user
        val = self.auth.validate_session(token)
        self.assertIsNone(val)

        # 3. Activate
        act_res = self.auth.set_user_status(uid, "active")
        self.assertEqual(act_res["status"], "success")
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT status FROM users WHERE id = ?", (uid,))
            self.assertEqual(cur.fetchone()["status"], "active")

        # Cleanup test user
        self.auth.delete_user(uid)
        print(" [PASS] Suspend & Activate state transitions verified with session invalidation.")

    def test_03_independent_delete_with_foreign_key_cleanup(self):
        """Audit: Deleting a user cleans up all relational tables."""
        reg = self.auth.register("delete_target@example.com", "SecurePass123!", "Delete Target", remember=False)
        uid = reg["user"]["id"]

        # Create conversation & messages
        conv = self.auth.create_conversation(uid, "Audit Test Chat")
        conv_id = conv["id"]
        self.auth.save_message(uid, conv_id, "user", "Message from user")
        self.auth.save_message(uid, conv_id, "assistant", "Message from assistant")
        self.auth.register_fcm_token("fake_fcm_token_12345", user_id=uid)

        # Delete user
        del_res = self.auth.delete_user(uid)
        self.assertEqual(del_res["status"], "success")

        # Verify all relational data is purged
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM users WHERE id = ?", (uid,))
            self.assertIsNone(cur.fetchone(), "User row still exists!")
            cur.execute("SELECT * FROM user_sessions WHERE user_id = ?", (uid,))
            self.assertIsNone(cur.fetchone(), "Sessions still exist!")
            cur.execute("SELECT * FROM conversations WHERE user_id = ?", (uid,))
            self.assertIsNone(cur.fetchone(), "Conversations still exist!")
            cur.execute("SELECT * FROM messages WHERE user_id = ?", (uid,))
            self.assertIsNone(cur.fetchone(), "Messages still exist!")
            cur.execute("SELECT * FROM fcm_tokens WHERE user_id = ?", (uid,))
            self.assertIsNone(cur.fetchone(), "FCM tokens still exist!")
        print(" [PASS] Complete relational foreign-key cleanup verified on user deletion.")

    def test_04_atomic_rollback_on_failed_delete(self):
        """Audit: If any error occurs during delete, transaction rolls back completely."""
        email = "rollback_tester@example.com"
        with self.auth._get_connection() as conn:
            conn.execute("DELETE FROM user_sessions WHERE user_id IN (SELECT id FROM users WHERE email=?)", (email,))
            conn.execute("DELETE FROM messages WHERE user_id IN (SELECT id FROM users WHERE email=?)", (email,))
            conn.execute("DELETE FROM conversations WHERE user_id IN (SELECT id FROM users WHERE email=?)", (email,))
            conn.execute("DELETE FROM users WHERE email=?", (email,))
            conn.commit()

        reg = self.auth.register(email, "SecurePass123!", "Rollback Guy", remember=False)
        self.assertEqual(reg["status"], "success")
        uid = reg["user"]["id"]
        conv = self.auth.create_conversation(uid, "Important Chat")
        self.auth.save_message(uid, conv["id"], "user", "Do not lose me")

        # Install a temporary trigger that aborts the deletion at the users table step
        with self.auth._get_connection() as conn:
            conn.execute(f"CREATE TRIGGER trg_test_abort_delete BEFORE DELETE ON users FOR EACH ROW WHEN OLD.id = {uid} BEGIN SELECT RAISE(ABORT, 'Simulated failure on users table'); END;")
            conn.commit()

        # Attempt delete -> must fail and catch exception, returning error and executing rollback
        res = self.auth.delete_user(uid)
        self.assertEqual(res["status"], "error")
        self.assertIn("rolled back", res["message"].lower())

        # Verify that rollback restored ALL data (no partial deletion)
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM users WHERE id = ?", (uid,))
            self.assertIsNotNone(cur.fetchone(), "User row was corrupted or prematurely deleted!")
            cur.execute("SELECT * FROM user_sessions WHERE user_id = ?", (uid,))
            self.assertIsNotNone(cur.fetchone(), "User session was prematurely deleted!")
            cur.execute("SELECT * FROM conversations WHERE user_id = ?", (uid,))
            self.assertIsNotNone(cur.fetchone(), "Conversation was prematurely deleted!")
            cur.execute("SELECT * FROM messages WHERE user_id = ?", (uid,))
            self.assertIsNotNone(cur.fetchone(), "Messages were prematurely deleted!")

            # Drop temporary abort trigger
            conn.execute("DROP TRIGGER IF EXISTS trg_test_abort_delete")
            conn.commit()

        # Clean up properly now that trigger is removed
        clean_res = self.auth.delete_user(uid)
        self.assertEqual(clean_res["status"], "success")
        print(" [PASS] Atomic transaction rollback verified: failed deletion restores all tables with zero data corruption.")


if __name__ == "__main__":
    unittest.main()
