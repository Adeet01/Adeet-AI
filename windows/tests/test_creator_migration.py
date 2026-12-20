"""
Test Suite: Creator Identity Migration Verification
Verifies:
1. Exactly one user has role='creator' and it is 'kumaradeet22@gmail.com'.
2. Old 'adeet@adeet.ai' has role='user', name='Legacy Account'.
3. All sessions for 'adeet@adeet.ai' are revoked (is_revoked=1).
4. Old Creator's conversations and messages are preserved (not deleted or orphaned).
5. Old Creator user ID is preserved.
6. New Creator display name resolves to 'Adeet — Creator'.
7. SQLite triggers trg_enforce_creator_insert and trg_enforce_creator_update exist.
8. PRAGMA foreign_key_check passes with 0 issues.
"""

import sys
import os
import sqlite3
import unittest

PROJECT_DIR = r"C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant"
sys.path.insert(0, PROJECT_DIR)

from core.auth_engine import AuthEngine, CREATOR_EMAIL, LEGACY_CREATOR_EMAIL, CREATOR_NAME, CREATOR_DISPLAY


class TestCreatorMigration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auth = AuthEngine()
        cls.db_path = cls.auth.db_path

    def _get_cursor(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn, conn.cursor()

    def test_01_sole_creator_identity(self):
        """Verify exactly one user in the database has role='creator' and it matches CREATOR_EMAIL."""
        conn, cursor = self._get_cursor()
        cursor.execute("SELECT id, email, name, role FROM users WHERE role = 'creator'")
        creators = cursor.fetchall()
        conn.close()

        self.assertEqual(len(creators), 1, f"Expected exactly 1 creator, found {len(creators)}")
        creator = creators[0]
        self.assertEqual(creator["email"].lower(), CREATOR_EMAIL.lower())
        self.assertEqual(creator["name"], CREATOR_NAME)
        self.assertEqual(creator["role"], "creator")
        print(f"\n [PASS] Sole creator confirmed: id={creator['id']}, email={creator['email']}, name={creator['name']}")

    def test_02_legacy_account_demoted(self):
        """Verify legacy email adeet@adeet.ai has role='user' and name='Legacy Account'."""
        conn, cursor = self._get_cursor()
        cursor.execute("SELECT id, email, name, role FROM users WHERE LOWER(email) = ?", (LEGACY_CREATOR_EMAIL.lower(),))
        legacy = cursor.fetchone()
        conn.close()

        self.assertIsNotNone(legacy, f"Legacy account {LEGACY_CREATOR_EMAIL} missing from DB")
        self.assertEqual(legacy["role"], "user")
        self.assertEqual(legacy["name"], "Legacy Account")
        print(f" [PASS] Legacy account demoted: id={legacy['id']}, role={legacy['role']}, name={legacy['name']}")

    def test_03_legacy_sessions_revoked(self):
        """Verify all sessions associated with legacy email are revoked."""
        conn, cursor = self._get_cursor()
        cursor.execute("""
            SELECT count(*) FROM user_sessions 
            WHERE is_revoked = 0 AND (
                LOWER(email) = ? OR user_id IN (SELECT id FROM users WHERE LOWER(email) = ?)
            )
        """, (LEGACY_CREATOR_EMAIL.lower(), LEGACY_CREATOR_EMAIL.lower()))
        active_legacy_count = cursor.fetchone()[0]
        conn.close()

        self.assertEqual(active_legacy_count, 0, f"Found {active_legacy_count} active sessions for legacy account")
        print(" [PASS] All sessions for legacy account are revoked (active count: 0)")

    def test_04_chat_history_preservation(self):
        """Verify old account conversations and messages were NOT deleted or orphaned."""
        conn, cursor = self._get_cursor()
        cursor.execute("SELECT id FROM users WHERE LOWER(email) = ?", (LEGACY_CREATOR_EMAIL.lower(),))
        legacy = cursor.fetchone()
        self.assertIsNotNone(legacy)
        legacy_id = legacy["id"]

        cursor.execute("SELECT count(*) FROM conversations WHERE user_id = ?", (legacy_id,))
        conv_count = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM messages WHERE user_id = ?", (legacy_id,))
        msg_count = cursor.fetchone()[0]
        conn.close()

        self.assertGreater(conv_count, 0, "Legacy account lost all conversations")
        self.assertGreater(msg_count, 0, "Legacy account lost all messages")
        print(f" [PASS] Preserved legacy chats: {conv_count} conversations, {msg_count} messages")

    def test_05_creator_display_name_resolution(self):
        """Verify session validation produces display_name = 'Adeet — Creator'."""
        conn, cursor = self._get_cursor()
        cursor.execute("SELECT id, email, name FROM users WHERE LOWER(email) = ?", (CREATOR_EMAIL.lower(),))
        creator = cursor.fetchone()
        conn.close()

        token = self.auth._create_session(creator["id"], creator["email"], creator["name"], days=1, remember=False)
        sess = self.auth.validate_session(token)
        self.assertIsNotNone(sess)
        self.assertEqual(sess["display_name"], CREATOR_DISPLAY)
        self.assertEqual(sess["role"], "creator")
        self.assertTrue(sess["is_creator"])
        self.auth.revoke_session(token)
        print(f" [PASS] Creator display name validated: {sess['display_name']}")

    def test_06_database_triggers_exist(self):
        """Verify sqlite triggers preventing non-creator accounts from claiming role='creator' exist."""
        conn, cursor = self._get_cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
        triggers = [r[0] for r in cursor.fetchall()]
        conn.close()

        self.assertIn("trg_enforce_creator_insert", triggers)
        self.assertIn("trg_enforce_creator_update", triggers)
        print(f" [PASS] DB integrity triggers verified: {triggers}")

    def test_07_foreign_key_integrity(self):
        """Verify PRAGMA foreign_key_check passes cleanly."""
        conn, cursor = self._get_cursor()
        issues = cursor.execute("PRAGMA foreign_key_check").fetchall()
        conn.close()

        self.assertEqual(len(issues), 0, f"Foreign key check failed with {len(issues)} issues: {issues}")
        print(" [PASS] Foreign key check clean (0 issues)")


if __name__ == "__main__":
    unittest.main()
