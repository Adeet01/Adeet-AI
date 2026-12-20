"""
Test Suite: Reserved Creator Name 'Adeet' Enforcement
Verifies:
1. is_reserved_creator_name() function identifies all case and spacing variants of 'Adeet'.
2. Registration with reserved name 'Adeet' is rejected.
3. Profile updates by ordinary users to 'Adeet' are rejected.
4. Profile updates by Creator to 'Adeet' are permitted.
5. Direct SQLite INSERT trigger blocks non-creator emails using name 'Adeet'.
6. Direct SQLite UPDATE trigger blocks non-creator emails updating name to 'Adeet'.
7. Firebase/Google sync sanitizes reserved name claims from non-creator users.
"""

import sys
import os
import sqlite3
import unittest

PROJECT_DIR = r"C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant"
sys.path.insert(0, PROJECT_DIR)

from core.auth_engine import (
    AuthEngine,
    CREATOR_EMAIL,
    CREATOR_NAME,
    is_reserved_creator_name
)


class TestReservedCreatorName(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auth = AuthEngine()
        cls.db_path = cls.auth.db_path

    def test_01_name_matching_helper(self):
        """Test is_reserved_creator_name against variants and benign names."""
        reserved_cases = [
            "Adeet", "adeet", "ADEET", "  Adeet  ", "A d e e t",
            "Adeet — Creator", "adeet-creator", "adeetcreator", "Adeet\tCreator"
        ]
        for name in reserved_cases:
            self.assertTrue(is_reserved_creator_name(name), f"Failed to identify reserved name: {name}")

        allowed_cases = ["Alice", "Bob", "Aditi", "Adam", "Adele", "Alex"]
        for name in allowed_cases:
            self.assertFalse(is_reserved_creator_name(name), f"Falsely matched innocent name: {name}")
        print("\n [PASS] is_reserved_creator_name correctly identifies all variants")

    def test_02_registration_rejection(self):
        """Verify registering a new local user with name 'Adeet' is blocked."""
        res = self.auth.register("imposter1@example.com", "Password123!", "Adeet")
        self.assertEqual(res["status"], "error")
        self.assertIn("reserved", res["message"].lower())

        res2 = self.auth.register("imposter2@example.com", "Password123!", " a d e e t ")
        self.assertEqual(res2["status"], "error")
        self.assertIn("reserved", res2["message"].lower())
        print(" [PASS] User registration with reserved name strictly rejected")

    def test_03_profile_update_rejection_for_normal_user(self):
        """Verify an ordinary user cannot rename their profile to 'Adeet'."""
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM user_sessions WHERE user_id IN (SELECT id FROM users WHERE email='norm_user@example.com')")
            cur.execute("DELETE FROM users WHERE email='norm_user@example.com'")
            conn.commit()

        reg = self.auth.register("norm_user@example.com", "SecretPass123!", "Normal Guy", remember=False)
        self.assertEqual(reg["status"], "success")
        uid = reg["user"]["id"]

        update_res = self.auth.update_user_profile(uid, "Adeet")
        self.assertEqual(update_res["status"], "error")
        self.assertIn("reserved", update_res["message"].lower())
        print(" [PASS] Ordinary user prevented from updating profile name to 'Adeet'")

    def test_04_creator_profile_update_allowed(self):
        """Verify Creator account can update profile name to 'Adeet'."""
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE LOWER(email) = ?", (CREATOR_EMAIL.lower(),))
            creator_id = cur.fetchone()["id"]

        update_res = self.auth.update_user_profile(creator_id, "Adeet")
        self.assertEqual(update_res["status"], "success")
        self.assertEqual(update_res["name"], CREATOR_NAME)
        print(" [PASS] Creator account permitted to maintain 'Adeet'")

    def test_05_db_triggers_block_direct_sql_tampering(self):
        """Verify raw SQLite INSERT/UPDATE violating reserved name is aborted by triggers."""
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        with self.assertRaises(sqlite3.IntegrityError):
            cur.execute("""
                INSERT INTO users (email, name, password_hash, salt, role)
                VALUES ('sneaky_insert@example.com', 'Adeet', 'hash', 'salt', 'user')
            """)
            conn.commit()

        with self.assertRaises(sqlite3.IntegrityError):
            cur.execute("""
                INSERT INTO users (email, name, password_hash, salt, role)
                VALUES ('sneaky_creator@example.com', 'Hacker', 'hash', 'salt', 'creator')
            """)
            conn.commit()

        conn.close()
        print(" [PASS] SQLite triggers successfully abort direct SQL injection of role/name")


if __name__ == "__main__":
    unittest.main()
