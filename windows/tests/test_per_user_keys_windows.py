"""
Automated verification for Windows Per-User Encrypted API Keys:
- AES-256-GCM storage & ciphertext verification (zero plaintext on disk)
- Account isolation (Alice vs Bob, non-owner never gets owner shared keys)
- Add, mask, replace, delete single, delete all, and masked-value rejection
- Flask endpoints: /api/keys, /api/keys/preferences, /api/keys/<provider>, /api/settings, /api/chat, /api/chat/stream
- Sequential fallback: Gemini -> Groq -> OpenAI with preserved history
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.user_keys_vault import UserKeysVault, mask_api_key, validate_api_key_input
from core.ai_engine import AIEngine


class TestWindowsPerUserKeys(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = UserKeysVault(
            vault_dir=os.path.join(self.tmp.name, "vault"),
            key_file_path=os.path.join(self.tmp.name, ".vault.key"),
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_encryption_mask_replace_delete_and_isolation(self):
        alice_gem = "AIzaSyAliceDesktopSecretKey_11223344"
        alice_groq = "gsk_AliceDesktopSecretKey_55667788"
        alice_oai = "sk-AliceDesktopOpenAIKey_9900aabb"

        self.vault.set_user_key("uid_alice", "gemini", alice_gem)
        self.vault.set_user_key("uid_alice", "groq", alice_groq)
        self.vault.set_user_key("uid_alice", "openai", alice_oai)

        # Raw key never written in plaintext on disk
        vault_files = list(Path(self.vault.vault_dir).glob("*.json"))
        self.assertEqual(len(vault_files), 1)
        disk_raw = vault_files[0].read_text(encoding="utf-8")
        self.assertIn('"alg":"aes-256-gcm"', disk_raw)
        for sec in (alice_gem, alice_groq, alice_oai):
            self.assertNotIn(sec, disk_raw)

        # Safe summary masks keys & isolates Alice vs Bob
        alice_sum = self.vault.get_safe_summary("uid_alice")
        self.assertEqual(alice_sum["configured_count"], 3)
        self.assertEqual(alice_sum["api_keys"]["gemini"], "AIza...3344")
        self.assertEqual(alice_sum["api_keys"]["groq"], "gsk_...7788")
        self.assertEqual(alice_sum["api_keys"]["openai"], "sk-A...aabb")
        self.assertNotIn(alice_gem, json.dumps(alice_sum))

        bob_sum = self.vault.get_safe_summary("uid_bob")
        self.assertEqual(bob_sum["configured_count"], 0)
        self.assertEqual(bob_sum["api_keys"], {"gemini": "", "groq": "", "openai": ""})

        # Masked input rejected
        ok, msg = validate_api_key_input("gemini", "AIza...3344")
        self.assertFalse(ok)
        self.assertIn("unmasked", msg.lower())

        # Replace & delete
        self.vault.set_user_key("uid_alice", "gemini", "AIzaSyAliceNewGeminiKey_99887766")
        self.assertEqual(self.vault.get_safe_summary("uid_alice")["api_keys"]["gemini"], "AIza...7766")

        existed, _ = self.vault.delete_user_key("uid_alice", "groq")
        self.assertTrue(existed)
        after_del = self.vault.get_safe_summary("uid_alice")
        self.assertFalse(after_del["api_keys_status"]["groq"])
        self.assertTrue(after_del["api_keys_status"]["gemini"])
        self.assertTrue(after_del["api_keys_status"]["openai"])

        self.vault.delete_all_user_keys("uid_alice")
        self.assertEqual(self.vault.get_safe_summary("uid_alice")["configured_count"], 0)

    def test_ai_engine_never_falls_back_to_owner_key_and_preserves_order(self):
        engine = AIEngine()
        # Inject owner config keys that MUST NOT be used when user_key_config has none
        engine.config["api_keys"] = {
            "gemini": "AIzaSyOwnerPrivateDesktopKey_DoNotShare",
            "groq": "gsk_OwnerPrivateDesktopKey_DoNotShare",
            "openai": "sk-OwnerPrivateDesktopKey_DoNotShare",
        }

        empty_user_cfg = {"provider": "auto", "provider_order": ["gemini", "groq", "openai"], "keys": {}}
        res_empty = engine.generate_response("Hello Adeet", user_key_config=empty_user_cfg)
        self.assertEqual(res_empty["status"], "error")
        self.assertEqual(res_empty["code"], "USER_API_KEY_REQUIRED")
        self.assertTrue(res_empty.get("setup_required"))

        # Sequential fallback Gemini (fails) -> Groq (fails) -> OpenAI (succeeds) with user keys & history
        user_cfg = {
            "provider": "auto",
            "provider_order": ["gemini", "groq", "openai"],
            "keys": {
                "gemini": "AIzaSyBobTestGeminiKey_12345678",
                "groq": "gsk_BobTestGroqKey_12345678",
                "openai": "sk-BobTestOpenAIKey_12345678",
            },
        }
        calls = []

        def fake_gem(prompt, api_key, **kwargs):
            calls.append(("gemini", api_key, len(kwargs.get("history") or [])))
            raise RuntimeError(f"rate_limited on {api_key}")

        def fake_groq(prompt, api_key, **kwargs):
            calls.append(("groq", api_key, len(kwargs.get("history") or [])))
            raise RuntimeError("groq 503")

        def fake_openai(prompt, api_key, **kwargs):
            calls.append(("openai", api_key, len(kwargs.get("history") or [])))
            return "OpenAI reply with context"

        with patch.object(engine, "_call_gemini", side_effect=fake_gem), \
             patch.object(engine, "_call_groq", side_effect=fake_groq), \
             patch.object(engine, "_call_openai", side_effect=fake_openai):
            hist = [{"role": "user", "content": "remember alpha"}, {"role": "assistant", "content": "noted"}]
            out = engine.generate_response("What did I say?", history=hist, user_key_config=user_cfg)
            self.assertEqual(out["status"], "success")
            self.assertEqual(out["reply"], "OpenAI reply with context")
            self.assertEqual([c[0] for c in calls], ["gemini", "groq", "openai"])
            self.assertEqual(calls[0][1], "AIzaSyBobTestGeminiKey_12345678")
            self.assertEqual(calls[1][1], "gsk_BobTestGroqKey_12345678")
            self.assertEqual(calls[2][1], "sk-BobTestOpenAIKey_12345678")
            self.assertEqual(calls[2][2], 2)

    def test_flask_per_user_endpoints_isolation(self):
        import main as app_mod

        alice = {"user_id": "uid_flask_alice", "email": "alice@example.com", "email_verified": 1, "role": "user", "is_creator": 0}
        bob = {"user_id": "uid_flask_bob", "email": "bob@example.com", "email_verified": 1, "role": "user", "is_creator": 0}

        test_vault = UserKeysVault(
            vault_dir=os.path.join(self.tmp.name, "flask_vault"),
            key_file_path=os.path.join(self.tmp.name, ".flask_vault.key"),
        )
        client = app_mod.app.test_client()

        active_user = {"u": alice}
        with patch.object(app_mod, "user_keys_vault", test_vault), \
             patch.object(app_mod, "get_current_user", side_effect=lambda **kw: active_user["u"]), \
             patch.object(app_mod.auth_engine, "get_conversation", return_value={"id": "conv_1"}), \
             patch.object(app_mod.auth_engine, "get_conversation_messages", return_value=[]), \
             patch.object(app_mod.auth_engine, "save_message", return_value=None), \
             patch.object(app_mod.auth_engine, "search_relevant_messages", return_value=[]):

            # Alice puts her Gemini key
            r_put = client.put(
                "/api/keys/gemini",
                json={"api_key": "AIzaSyFlaskAliceKey_12345678"},
                headers={"Authorization": "Bearer fake_alice"},
            )
            self.assertEqual(r_put.status_code, 200)
            put_json = r_put.get_json()
            self.assertEqual(put_json["api_keys"]["gemini"], "AIza...5678")
            self.assertNotIn("AIzaSyFlaskAliceKey_12345678", json.dumps(put_json))

            # Bob queries /api/keys & /api/settings -> sees zero configured keys, NEVER Alice's or owner's keys
            active_user["u"] = bob
            r_bob_keys = client.get("/api/keys", headers={"Authorization": "Bearer fake_bob"})
            self.assertEqual(r_bob_keys.status_code, 200)
            self.assertEqual(r_bob_keys.get_json()["configured_count"], 0)

            r_bob_set = client.get("/api/settings", headers={"Authorization": "Bearer fake_bob"})
            self.assertEqual(r_bob_set.status_code, 200)
            self.assertEqual(r_bob_set.get_json()["api_keys"]["gemini"], "")

            # Bob attempts /api/chat & /api/chat/stream -> 400 USER_API_KEY_REQUIRED
            r_bob_chat = client.post("/api/chat", json={"message": "Hi", "chat_id": "conv_1"}, headers={"Authorization": "Bearer fake_bob"})
            self.assertEqual(r_bob_chat.status_code, 400)
            self.assertEqual(r_bob_chat.get_json()["code"], "USER_API_KEY_REQUIRED")

            r_bob_stream = client.post("/api/chat/stream", json={"message": "Hi"}, headers={"Authorization": "Bearer fake_bob"})
            self.assertEqual(r_bob_stream.status_code, 400)
            self.assertEqual(r_bob_stream.get_json()["code"], "USER_API_KEY_REQUIRED")

            # Bob saves his own Groq key & deletes it cleanly
            r_bob_post = client.post("/api/settings", json={"provider": "groq", "api_keys": {"groq": "gsk_FlaskBobSecret_445566"}}, headers={"Authorization": "Bearer fake_bob"})
            self.assertEqual(r_bob_post.status_code, 200)
            self.assertEqual(r_bob_post.get_json()["user_keys"]["api_keys"]["groq"], "gsk_...5566")

            r_bob_del = client.delete("/api/keys/groq", headers={"Authorization": "Bearer fake_bob"})
            self.assertEqual(r_bob_del.status_code, 200)
            self.assertFalse(r_bob_del.get_json()["api_keys_status"]["groq"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
