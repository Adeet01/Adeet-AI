"""
Verification Suite: Real AI Recognition & Reserved Names Enforcement
Verifies:
1. is_reserved_creator_name blocks 'Adeet', 'owner', 'ownar', 'admin', 'anmin', 'creator', etc.
2. Registration with 'ownar', 'anmin', 'owner', 'admin', 'Adeet' is strictly blocked.
3. Profile updates with 'ownar', 'anmin', 'owner', 'admin', 'Adeet' are strictly blocked for ordinary users.
4. Creator account (kumaradeet22@gmail.com) can update profile name to 'Adeet'.
5. SQLite triggers block direct SQL injection of 'ownar', 'anmin', 'owner', 'admin', 'Adeet' by non-creator.
6. ai_engine.get_system_prompt injects Real AI recognition and Session Security Context.
7. Verification that AI recognizes who is the real AI and who is creator vs standard user.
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
from core.ai_engine import AIEngine, NORMAL_SYSTEM_PROMPT, CODE_MODE_PROMPT


class TestRealAIAndReservedNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auth = AuthEngine()
        cls.ai = AIEngine()

    def test_01_reserved_name_matching(self):
        """Verify is_reserved_creator_name blocks Adeet, owner, ownar, admin, anmin, creator, etc."""
        blocked = [
            "Adeet", "adeet", "A d e e t", "adeet-creator", "Adeet AI",
            "owner", "ownar", "OWNAR", "Owner", "The Owner", "big_ownar",
            "admin", "anmin", "ANMIN", "Admin", "administrator", "SysAdmin", "super_anmin",
            "creator", "creatar", "Creator", "Creatar",
            "superadmin", "root", "system"
        ]
        for name in blocked:
            self.assertTrue(is_reserved_creator_name(name), f"Expected '{name}' to be identified as reserved!")

        allowed = ["Alice", "Bob", "Aditi", "Adam", "Adele", "Alex", "David", "Sammy"]
        for name in allowed:
            self.assertFalse(is_reserved_creator_name(name), f"Innocent name '{name}' was falsely blocked!")
        print("\n [PASS] is_reserved_creator_name accurately identifies Adeet, ownar, anmin, owner, admin, creator variants.")

    def test_02_registration_blocked_for_reserved_names(self):
        """Verify registration rejects all reserved names."""
        test_cases = [
            ("fake_ownar@test.com", "ownar"),
            ("fake_anmin@test.com", "anmin"),
            ("fake_admin@test.com", "admin"),
            ("fake_owner@test.com", "owner"),
            ("fake_adeet@test.com", "Adeet")
        ]
        for email, name in test_cases:
            res = self.auth.register(email, "Password123!", name)
            self.assertEqual(res["status"], "error")
            self.assertIn("reserved", res["message"].lower())
        print(" [PASS] Registration blocked for all reserved names (ownar, anmin, owner, admin, Adeet).")

    def test_03_profile_update_blocked_for_normal_user(self):
        """Verify regular user cannot change profile name to ownar, anmin, admin, owner, or Adeet."""
        norm_email = "tester_profile_check@adeet.ai"
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM user_sessions WHERE user_id IN (SELECT id FROM users WHERE email=?)", (norm_email,))
            cur.execute("DELETE FROM users WHERE email=?", (norm_email,))
            conn.commit()

        reg = self.auth.register(norm_email, "SecurePass123!", "Normal Tester", remember=False)
        self.assertEqual(reg["status"], "success")
        uid = reg["user"]["id"]

        for bad_name in ["ownar", "anmin", "owner", "admin", "Adeet", "Creator"]:
            update_res = self.auth.update_user_profile(uid, bad_name)
            self.assertEqual(update_res["status"], "error")
            self.assertIn("reserved", update_res["message"].lower())
        print(" [PASS] Ordinary user prevented from updating profile to any reserved name.")

    def test_04_creator_can_update_profile(self):
        """Verify real Creator can update their profile name."""
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE LOWER(email) = ?", (CREATOR_EMAIL.lower(),))
            creator_id = cur.fetchone()["id"]

        update_res = self.auth.update_user_profile(creator_id, "Adeet")
        self.assertEqual(update_res["status"], "success")
        self.assertEqual(update_res["name"], CREATOR_NAME)
        print(" [PASS] Creator account permitted to keep 'Adeet'.")

    def test_05_db_triggers_block_tampering(self):
        """Verify DB triggers block direct INSERT with reserved names."""
        conn = sqlite3.connect(self.auth.db_path)
        cur = conn.cursor()

        for bad_name in ["ownar", "anmin", "admin", "owner", "Adeet"]:
            with self.assertRaises(sqlite3.IntegrityError):
                cur.execute("""
                    INSERT INTO users (email, name, password_hash, salt, role)
                    VALUES (?, ?, 'hash', 'salt', 'user')
                """, (f"direct_tamper_{bad_name}@test.com", bad_name))
                conn.commit()

        conn.close()
        print(" [PASS] SQLite triggers abort direct SQL insertion of ownar, anmin, admin, owner, Adeet.")

    def test_06_real_ai_system_prompt_recognition(self):
        """Verify system prompts explicitly recognize real AI and creator authority."""
        # 1. NORMAL_SYSTEM_PROMPT checks
        self.assertIn("Real AI Recognition", NORMAL_SYSTEM_PROMPT)
        self.assertIn("YOU ARE Adeet AI", NORMAL_SYSTEM_PROMPT)
        self.assertIn("kumaradeet22@gmail.com", NORMAL_SYSTEM_PROMPT)

        # 2. CODE_MODE_PROMPT checks
        self.assertIn("REAL AI RECOGNITION & IDENTITY LOCK", CODE_MODE_PROMPT)
        self.assertIn("kumaradeet22@gmail.com", CODE_MODE_PROMPT)

        # 3. get_system_prompt with standard user
        std_user = {"name": "Hacker", "email": "imposter@test.com", "role": "user"}
        prompt_std = self.ai.get_system_prompt(current_user=std_user)
        self.assertIn("STANDARD USER (NOT the creator, owner, or admin)", prompt_std)
        self.assertIn("Real AI: YOU (Adeet AI) are the real AI agent", prompt_std)

        # 4. get_system_prompt with verified creator
        creator_user = {"name": "Adeet", "email": "kumaradeet22@gmail.com", "role": "creator"}
        prompt_creator = self.ai.get_system_prompt(current_user=creator_user)
        self.assertIn("VERIFIED REAL CREATOR & OWNER (Adeet)", prompt_creator)
        print(" [PASS] System prompt dynamically injects Real AI identity and Creator session context.")


if __name__ == "__main__":
    unittest.main()
