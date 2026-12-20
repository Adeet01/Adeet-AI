import os
import json
import secrets
import time
import shutil
import tempfile
import unittest
from unittest.mock import patch

_TMP_UM_DIR = tempfile.mkdtemp(prefix="adeet_um_tests_")
os.environ["ADEET_USER_DATA_DIR"] = _TMP_UM_DIR

import main as adeet_main
from core.auth_engine import AuthEngine, CREATOR_EMAIL
from core.universal_memory import UniversalMemoryEngine, contains_sensitive_secret
from tests.test_helpers import get_creator_session


class TestUniversalMemorySuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        adeet_main.app.config["TESTING"] = True
        cls.client = adeet_main.app.test_client()
        cls._orig_auth = adeet_main.auth_engine
        cls._orig_um = adeet_main.ai_engine.universal_memory

        cls._iso_db = os.path.join(_TMP_UM_DIR, f"um_iso_{secrets.token_hex(4)}.db")
        cls._iso_key = os.path.join(_TMP_UM_DIR, ".iso_vault.key")
        cls.auth = AuthEngine(db_path=cls._iso_db)
        cls.um = UniversalMemoryEngine(db_path=cls._iso_db, key_file_path=cls._iso_key)
        adeet_main.auth_engine = cls.auth
        adeet_main.ai_engine.universal_memory = cls.um
        cls.ai = adeet_main.ai_engine

        # Provision Creator + fresh unique ordinary accounts inside isolated temp DB
        cls.creator_sess = get_creator_session(cls.auth, remember=False)
        cls.creator_uid = cls.creator_sess["user"].get("user_id") or cls.creator_sess["user"]["id"]
        cls.creator_hdr = {"Authorization": f"Bearer {cls.creator_sess['token']}", "X-Adeet-Client": "windows"}

        suffix = secrets.token_hex(4)
        cls.alice_email = f"alice_um_{suffix}@example.local"
        cls.bob_email = f"bob_um_{suffix}@example.local"
        reg_a = cls.auth.register(cls.alice_email, "StrongPass123!", "Alice", save_os=False)
        reg_b = cls.auth.register(cls.bob_email, "StrongPass123!", "Bob", save_os=False)
        cls.alice_id = reg_a["user"]["id"]
        cls.bob_id = reg_b["user"]["id"]
        with cls.auth._get_connection() as conn:
            conn.execute("UPDATE users SET email_verified = 1 WHERE id IN (?, ?)", (cls.alice_id, cls.bob_id))
            conn.commit()
        cls.alice_tok = cls.auth._create_session(cls.alice_id, cls.alice_email, "Alice", remember=False)
        cls.bob_tok = cls.auth._create_session(cls.bob_id, cls.bob_email, "Bob", remember=False)
        cls.alice_hdr = {"Authorization": f"Bearer {cls.alice_tok}", "X-Adeet-Client": "windows"}
        cls.bob_hdr = {"Authorization": f"Bearer {cls.bob_tok}", "X-Adeet-Client": "windows"}

    @classmethod
    def tearDownClass(cls):
        try:
            if hasattr(cls.um, "stop"):
                cls.um.stop()
        except Exception:
            pass
        adeet_main.auth_engine = cls._orig_auth
        adeet_main.ai_engine.universal_memory = cls._orig_um
        shutil.rmtree(_TMP_UM_DIR, ignore_errors=True)

    def test_A_historical_learning_and_live_qwen_recall(self):
        # Use a brand-new isolated user per execution so prior consent never leaks
        run_tag = secrets.token_hex(4)
        fresh_email = f"consent_alice_{run_tag}@example.local"
        reg_c = self.auth.register(fresh_email, "StrongPass123!", "ConsentAlice", save_os=False)
        c_uid = reg_c["user"]["id"]
        with self.auth._get_connection() as conn:
            conn.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (c_uid,))
            conn.commit()
        c_tok = self.auth._create_session(c_uid, fresh_email, "ConsentAlice", remember=False)
        c_hdr = {"Authorization": f"Bearer {c_tok}", "X-Adeet-Client": "windows"}

        # Historical conversation stored for fresh user before consent
        c_old = self.auth.create_conversation(c_uid, title="Backend Stack Setup")
        cid = c_old["id"]
        self.auth.save_message(c_uid, cid, "user", "Remember that I always prefer pytest with SQLite WAL for backend services.", metadata={"mode": "normal"})
        self.auth.save_message(c_uid, cid, "assistant", "Got it, I will use pytest and SQLite WAL.", metadata={"mode": "normal"})

        # Without consent, indexing must return 403 consent_required
        r_no_consent = self.client.post("/api/universal-memory/index-history", json={}, headers=c_hdr)
        self.assertEqual(r_no_consent.status_code, 403)

        # Grant consent for ConsentAlice & index historical chats
        r_idx = self.client.post("/api/universal-memory/index-history", json={"grant_consent": True}, headers=c_hdr)
        self.assertEqual(r_idx.status_code, 200)
        idx_json = r_idx.get_json()
        self.assertGreaterEqual(idx_json.get("indexed_conversations", 0), 1)
        self.assertGreaterEqual(idx_json.get("memories_added", 0), 1)

        # Consent granted for ConsentAlice must NEVER leak to Bob (still returns 403)
        r_bob_no_consent = self.client.post("/api/universal-memory/index-history", json={}, headers=self.bob_hdr)
        self.assertEqual(r_bob_no_consent.status_code, 403)

        # New chat asks what she decided earlier using local Qwen2.5-Coder 3B
        prompt_ctx = self.um.format_prompt_context(c_uid, "Use the test runner and database settings we decided earlier.", mode="normal")
        self.assertIn("pytest", prompt_ctx.lower())
        self.assertIn("sqlite", prompt_ctx.lower())

        r_live = self.client.post(
            "/api/chat",
            json={
                "message": "What test runner and database mode did I ask you to always use in my earlier chat?",
                "provider": "ollama",
                "model": "qwen2.5-coder:3b",
                "web_search_enabled": False,
            },
            headers=c_hdr,
        )
        self.assertEqual(r_live.status_code, 200)
        live_json = r_live.get_json()
        self.assertEqual(live_json.get("provider"), "Ollama Local")
        low_rep = (live_json.get("reply") or "").lower()
        self.assertTrue("pytest" in low_rep or "sqlite" in low_rep, f"Expected historical recall in Qwen reply: {live_json}")
        print(f"\n[PASS Test A Historical Learning] Indexed={idx_json['indexed_conversations']} QwenReply={low_rep[:140]!r}")

    def test_B_continuous_learning_corrections_feedback_and_secret_scrubbing(self):
        # 1. Secret rejection check
        self.assertTrue(contains_sensitive_secret("My Gemini key is AIzaSyABCDEF12345678901234567890")[0])
        sec_res = self.client.post("/api/universal-memory", json={"content": "My API key is sk-live-secret1234567890123456"}, headers=self.alice_hdr)
        self.assertEqual(sec_res.status_code, 400)

        # 2. Learn initial length preference, then contradict via explicit correction + feedback
        self.um.learn_from_turn(self.alice_id, "Always give detailed explanation with long examples.", mode="normal")
        self.um.learn_from_turn(self.alice_id, "That's wrong, always keep answers short and concise instead.", mode="normal")
        mems = self.um.list_memories(self.alice_id, include_superseded=True)
        active_texts = [m["content"].lower() for m in mems if not m["suppressed"]]
        superseded_texts = [m["content"].lower() for m in mems if m["suppressed"]]
        self.assertTrue(any("short" in t or "concise" in t for t in active_texts))
        self.assertTrue(any("detailed" in t for t in superseded_texts), f"Expected old conflicting preference superseded: {mems}")

        # 3. Bare negative feedback logs without fabricating facts; style feedback tunes length
        fb_bad = self.client.post("/api/universal-memory/feedback", json={"rating": "not_helpful", "mode": "normal"}, headers=self.alice_hdr)
        self.assertEqual(fb_bad.status_code, 200)
        self.assertEqual(fb_bad.get_json().get("learned_updates"), 0)

        fb_len = self.client.post("/api/universal-memory/feedback", json={"rating": "too_long", "mode": "code"}, headers=self.alice_hdr)
        self.assertEqual(fb_len.status_code, 200)
        self.assertEqual(self.um.get_user_settings(self.alice_id)["style_profile"].get("preferred_length"), "concise")
        print("[PASS Test B Continuous Learning & Contradiction Resolution]")

    def test_C_and_D_cross_mode_and_cross_provider_memory_continuity(self):
        # Create memory while using Qwen (ollama) in Normal Chat
        self.um.learn_from_turn(self.alice_id, "Remember that my preferred coding stack is FastAPI with Ruff linting.", mode="normal", provider="ollama")
        alice_user = {"user_id": self.alice_id, "email": self.alice_email, "name": "Alice", "role": "user", "is_creator": False}

        # Verify retrieval across Normal, Code, Agent, and Grok Abuse modes
        self.ai._query_ctx.query = "Build a FastAPI endpoint"
        try:
            for m_name, is_cmp in (("normal", False), ("code", False), ("agent", False), ("grok_abuse", False), ("normal", True)):
                sp = self.ai.get_system_prompt(mode_override=m_name, current_user=alice_user, compact=is_cmp)
                self.assertIn("fastapi", sp.lower(), f"Mode {m_name} (compact={is_cmp}) missing Universal Memory!")
        finally:
            self.ai._query_ctx.query = ""

        # Verify Gemini / Groq provider path receives identical Alice Universal Memory context when switching off Ollama
        captured_prompts = []

        def _fake_gemini(prompt, key_cand, history=None, **kw):
            captured_prompts.append(self.ai.get_system_prompt(mode_override=kw.get("mode", "code"), current_user=alice_user, compact=False))
            return "Using FastAPI and Ruff as preferred.", "gemini-flash-lite-latest"

        with patch.object(self.ai, "_call_gemini", side_effect=_fake_gemini):
            gres = self.ai.generate_response(
                "Create a health route",
                mode="code",
                current_user=alice_user,
                web_search_enabled=False,
                user_key_config={"provider": "gemini", "keys": {"gemini": "fake_test_key_placeholder_123456"}, "provider_order": ["gemini"]},
            )
        self.assertEqual(gres.get("status"), "success")
        self.assertTrue(captured_prompts and "fastapi" in captured_prompts[0].lower())
        print("[PASS Test C & D Cross-Mode & Cross-Provider Continuity]")

    def test_E_project_continuity(self):
        self.um.learn_from_turn(
            self.alice_id,
            "Working on project AtlasBilling using FastAPI and SQLite; next task is invoice PDF export.",
            mode="code",
            conversation_id="conv_proj_1",
        )
        # Continue in a fresh conversation without repeating project details
        ctx = self.um.format_prompt_context(self.alice_id, "Continue my previous project.", mode="code", conversation_id="conv_proj_2")
        self.assertIn("AtlasBilling", ctx)
        self.assertIn("invoice PDF export", ctx)
        print("[PASS Test E Project Continuity]")

    def test_F_strict_multi_user_isolation(self):
        # Bob stores an isolated secret project preference
        self.um.learn_from_turn(self.bob_id, "Remember that Bob builds ZephyrDrone with Rust and embedded telemetry.", mode="normal")

        # Alice must NEVER see Bob's memories via API or prompt context
        r_alice = self.client.get("/api/universal-memory", headers=self.alice_hdr)
        self.assertEqual(r_alice.status_code, 200)
        alice_dump = json.dumps(r_alice.get_json()).lower()
        self.assertNotIn("zephyrdrone", alice_dump)

        alice_user = {"user_id": self.alice_id, "email": self.alice_email, "name": "Alice", "role": "user", "is_creator": False}
        sp_alice = self.ai.get_system_prompt(mode_override="normal", current_user=alice_user)
        self.assertNotIn("zephyrdrone", sp_alice.lower())

        # Even Creator/Owner must NOT retrieve Bob's private memories via Universal Memory API
        r_creator = self.client.get("/api/universal-memory?q=ZephyrDrone", headers=self.creator_hdr)
        self.assertEqual(r_creator.status_code, 200)
        self.assertEqual(len(r_creator.get_json().get("memories") or []), 0)
        self.assertNotIn("zephyrdrone", json.dumps(r_creator.get_json()).lower())

        # Alice cannot delete or edit Bob's memory ID
        bob_mems = self.client.get("/api/universal-memory", headers=self.bob_hdr).get_json()["memories"]
        bob_id_mem = bob_mems[0]["id"]
        self.assertEqual(self.client.delete(f"/api/universal-memory/{bob_id_mem}", headers=self.alice_hdr).status_code, 404)
        self.assertEqual(self.client.put(f"/api/universal-memory/{bob_id_mem}", json={"content": "tampered"}, headers=self.alice_hdr).status_code, 404)
        print("[PASS Test F Multi-User Isolation (including Creator non-access)]")

    def test_G_deletion_and_exclusions(self):
        add_r = self.client.post("/api/universal-memory", json={"content": "Temporary neon theme note X987", "manual": True}, headers=self.bob_hdr)
        self.assertEqual(add_r.status_code, 200)
        mid = add_r.get_json()["id"]

        # Present before deletion
        found_before = self.um.retrieve_context(self.bob_id, "X987")["items"]
        self.assertTrue(any(m["id"] == mid for m in found_before))

        # Delete via API -> absent in DB, FTS, and retrieval
        del_r = self.client.delete(f"/api/universal-memory/{mid}", headers=self.bob_hdr)
        self.assertEqual(del_r.status_code, 200)
        found_after = self.um.retrieve_context(self.bob_id, "X987")["items"]
        self.assertFalse(any(m["id"] == mid for m in found_after))

        # Conversation exclusion
        self.um.learn_from_turn(self.bob_id, "Remember secret pineapple token-992", conversation_id="conv_excl_1")
        self.client.post("/api/universal-memory/settings", json={"exclude_conversation": "conv_excl_1"}, headers=self.bob_hdr)
        ctx_after_ex = self.um.format_prompt_context(self.bob_id, "pineapple 992")
        self.assertNotIn("pineapple", ctx_after_ex.lower())
        print("[PASS Test G Deletion & Exclusions]")

    def test_H_learning_pause_and_resume(self):
        self.client.post("/api/universal-memory/settings", json={"learning_enabled": False}, headers=self.bob_hdr)
        self.um.learn_from_turn(self.bob_id, "Remember that Bob prefers paused marker Alpha777.", conversation_id="conv_pause")
        mems_paused = self.um.list_memories(self.bob_id, query="Alpha777")
        self.assertEqual(len(mems_paused), 0, "Paused learning must NOT create persistent memories!")

        self.client.post("/api/universal-memory/settings", json={"learning_enabled": True}, headers=self.bob_hdr)
        self.um.learn_from_turn(self.bob_id, "Remember that Bob prefers resumed marker Beta888.", conversation_id="conv_resume")
        mems_resumed = self.um.list_memories(self.bob_id, query="Beta888")
        self.assertGreaterEqual(len(mems_resumed), 1)
        print("[PASS Test H Learning Pause & Resume]")

    def test_I_scale_and_retrieval_latency(self):
        # Seed 250 memories + 60 conversations for an isolated perf user
        perf_reg = self.auth.register(f"perf_um_{secrets.token_hex(4)}@example.local", "StrongPass123!", "PerfUser", save_os=False)
        perf_uid = perf_reg["user"]["id"]
        with self.auth._get_connection() as conn:
            conn.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (perf_uid,))
            conn.commit()
        for i in range(250):
            self.um.add_memory(
                perf_uid,
                f"Performance preference #{i}: use module_{i} with caching tier_{i % 7}",
                layer="semantic" if i % 2 == 0 else "episodic",
                category="preference",
            )
        for c_idx in range(60):
            cv = self.auth.create_conversation(perf_uid, title=f"Topic {c_idx}")
            self.auth.save_message(perf_uid, cv["id"], "user", f"Discussing component_{c_idx} optimization and latency")

        t0 = time.perf_counter()
        res = self.um.retrieve_context(perf_uid, "optimize module_199 caching tier", mode="code")
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        self.assertLess(elapsed_ms, 250.0, f"Retrieval too slow: {elapsed_ms} ms")
        self.assertTrue(any("module_199" in m["content"] for m in res["items"]))
        diag = self.um.get_diagnostics(perf_uid)
        self.assertEqual(diag["active_memories"], 250)
        print(f"[PASS Test I Performance] 250 memories + 60 chats retrieved in {elapsed_ms}ms (hits={res['retrieved_count']})")


if __name__ == "__main__":
    unittest.main(verbosity=2)
