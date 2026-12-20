"""
Live Verification Suite for Local Ollama (qwen2.5-coder:3b) & Complete Code Mode
Tests real communication with http://localhost:11434 (zero mock AI for Ollama tests).
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import main as app_mod
from core.user_keys_vault import UserKeysVault


class TestWindowsOllamaQwen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Verify real Ollama daemon is reachable before running live suite
        r = requests.get("http://127.0.0.1:11434/api/tags", timeout=3)
        assert r.status_code == 200, "Ollama must be running on localhost:11434 for live tests."

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.test_vault = UserKeysVault(
            vault_dir=os.path.join(self.tmp.name, "vault"),
            key_file_path=os.path.join(self.tmp.name, ".vault.key"),
        )
        self.alice = {
            "user_id": "uid_ollama_alice",
            "email": "alice@example.com",
            "email_verified": 1,
            "role": "user",
            "is_creator": 0,
        }
        self.convs = {}
        self.msgs = {}
        self.orig_num_ctx = app_mod.ai_engine.config.get("ollama_num_ctx")
        self.orig_num_predict = app_mod.ai_engine.config.get("ollama_num_predict")
        self.orig_ollama_url = app_mod.ai_engine.config.get("ollama_url", "http://localhost:11434")
        app_mod.ai_engine.config["ollama_url"] = "http://localhost:11434"
        app_mod.ai_engine._ollama_status_cache = None

    def tearDown(self):
        if self.orig_num_ctx is None:
            app_mod.ai_engine.config.pop("ollama_num_ctx", None)
        else:
            app_mod.ai_engine.config["ollama_num_ctx"] = self.orig_num_ctx
        if self.orig_num_predict is None:
            app_mod.ai_engine.config.pop("ollama_num_predict", None)
        else:
            app_mod.ai_engine.config["ollama_num_predict"] = self.orig_num_predict
        app_mod.ai_engine.config["ollama_url"] = self.orig_ollama_url
        app_mod.ai_engine._ollama_status_cache = None
        self.tmp.cleanup()

    def _patched_env(self):
        test_self = self

        def fake_get_conv(uid, cid):
            return test_self.convs.get((uid, cid))

        def fake_create_conv(uid, title="New chat", conversation_id=None):
            cid = conversation_id or f"conv_test_{len(test_self.convs) + 1}"
            obj = {"id": cid, "title": title}
            test_self.convs[(uid, cid)] = obj
            test_self.msgs.setdefault((uid, cid), [])
            return obj

        def fake_get_msgs(uid, cid):
            return list(test_self.msgs.get((uid, cid), []))

        def fake_save_msg(uid, cid, role, content, message_id=None, metadata=None):
            lst = test_self.msgs.setdefault((uid, cid), [])
            if message_id and any(m.get("id") == message_id for m in lst):
                return
            lst.append({"id": message_id or f"m_{len(lst)+1}", "role": role, "content": content, "metadata": metadata or {}})

        return [
            patch.object(app_mod, "user_keys_vault", self.test_vault),
            patch.object(app_mod, "get_current_user", side_effect=lambda **kw: self.alice),
            patch.object(app_mod.auth_engine, "get_conversation", side_effect=fake_get_conv),
            patch.object(app_mod.auth_engine, "create_conversation", side_effect=fake_create_conv),
            patch.object(app_mod.auth_engine, "get_conversation_messages", side_effect=fake_get_msgs),
            patch.object(app_mod.auth_engine, "save_message", side_effect=fake_save_msg),
            patch.object(app_mod.auth_engine, "search_relevant_messages", return_value=[]),
        ]

    def test_01_detect_ollama_and_qwen_model(self):
        with self._patched_env()[0], self._patched_env()[1]:
            client = app_mod.app.test_client()
            r = client.get("/api/ollama/status?refresh=1")
            self.assertEqual(r.status_code, 200)
            data = r.get_json()
            self.assertTrue(data["connected"], f"Expected connected Ollama: {data}")
            self.assertIn("qwen2.5-coder:3b", data["installed_names"])
            self.assertTrue(data["model_installed"])
            self.assertIn("localhost:11434", data["endpoint"])

    def test_02_real_prompt_streaming_history_and_zero_cloud_calls(self):
        client = app_mod.app.test_client()
        patches = self._patched_env()
        real_post = requests.post
        outbound_urls = []
        chat_payloads = []

        def tracked_post(url, *args, **kwargs):
            u = str(url)
            outbound_urls.append(u)
            for forbidden in ("generativelanguage.googleapis.com", "api.groq.com", "api.openai.com", "adeet-ai-official.netlify.app"):
                if forbidden in u:
                    raise AssertionError(f"Local Ollama request attempted forbidden cloud call: {u}")
            if "/api/chat" in u:
                chat_payloads.append(kwargs.get("json") or {})
            return real_post(url, *args, **kwargs)

        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], \
             patch("core.ai_engine.requests.post", side_effect=tracked_post):
            # Save preference provider="ollama", zero cloud keys configured
            r_pref = client.post("/api/settings", json={"provider": "ollama", "model_ollama": "qwen2.5-coder:3b"})
            self.assertEqual(r_pref.status_code, 200)

            # Turn 1 via real live Ollama SSE stream (/api/chat/stream)
            rs1 = client.post("/api/chat/stream", json={
                "message": "Remember this exact project codename: COBALT_9182. Briefly acknowledge that you have stored it.",
                "mode": "normal",
                "chat_id": "conv_qwen_hist",
                "web_search_enabled": False,
            })
            self.assertEqual(rs1.status_code, 200)
            raw_sse = rs1.data.decode("utf-8")
            deltas = []
            completed = None
            for block in raw_sse.strip().split("\n\n"):
                if not block.startswith("data:"):
                    continue
                ev = json.loads(block[5:].strip())
                if ev.get("event") == "response_delta":
                    deltas.append(ev["data"]["delta"])
                elif ev.get("event") == "response_completed":
                    completed = ev["data"]
            self.assertGreaterEqual(len(deltas), 2, f"Expected multi-chunk live stream, got {len(deltas)}")
            self.assertIsNotNone(completed)
            self.assertEqual(completed["provider"], "Ollama Local")
            self.assertIn("qwen2.5-coder", completed["model"])
            self.assertTrue(len((completed.get("reply") or "").strip()) > 0, "Expected non-empty live Ollama reply on Turn 1")

            # Turn 2 via /api/chat verifying stored conversation history is sent to Ollama cleanly
            rc2 = client.post("/api/chat", json={
                "message": "What exact project codename did I ask you to remember? Answer clearly in one short sentence.",
                "mode": "normal",
                "chat_id": "conv_qwen_hist",
                "web_search_enabled": False,
            })
            self.assertEqual(rc2.status_code, 200)
            d2 = rc2.get_json()
            self.assertEqual(d2["provider"], "Ollama Local")
            self.assertTrue(len((d2.get("reply") or "").strip()) > 0, "Expected non-empty live Ollama reply on Turn 2")
            self.assertTrue(len(chat_payloads) >= 2)
            turn2_hist_text = " ".join(str(m.get("content") or "") for m in (chat_payloads[-1].get("messages") or []))
            self.assertIn("COBALT_9182", turn2_hist_text, "Persisted Turn 1 history missing from Turn 2 Ollama payload")
            self.assertTrue(all(("localhost:11434" in u or "127.0.0.1:11434" in u) for u in outbound_urls))
            self.assertEqual(len(self.msgs[("uid_ollama_alice", "conv_qwen_hist")]), 4)

    def test_02b_deterministic_ollama_stream_and_history_recall_fixture(self):
        """Deterministic fixture asserting exact SSE token assembly and history recall content."""
        class _DetResp:
            def __init__(self, status_code=200, lines=None, json_body=None):
                self.status_code = status_code
                self._lines = lines or []
                self._json_body = json_body

            def iter_lines(self, chunk_size=1, decode_unicode=True):
                for line in self._lines:
                    yield line

            def json(self):
                return self._json_body

        client = app_mod.app.test_client()
        patches = self._patched_env()
        captured = []

        def fake_post(url, *args, **kwargs):
            u = str(url)
            if "/api/tags" in u:
                return _DetResp(json_body={"models": [{"name": "qwen2.5-coder:3b"}]})
            payload = kwargs.get("json") or {}
            captured.append(payload)
            if payload.get("stream"):
                ndjson = [
                    json.dumps({"message": {"content": "Acknowledged "}, "done": False}),
                    json.dumps({"message": {"content": "codename "}, "done": False}),
                    json.dumps({"message": {"content": "COBALT_9182."}, "done": True, "done_reason": "stop"}),
                ]
                return _DetResp(lines=ndjson)
            hist_text = " ".join(str(m.get("content") or "") for m in (payload.get("messages") or []))
            reply_txt = "Your codename is COBALT_9182." if "COBALT_9182" in hist_text else "Unknown"
            return _DetResp(json_body={"message": {"content": reply_txt}, "done_reason": "stop"})

        def fake_get(url, *args, **kwargs):
            return _DetResp(json_body={"models": [{"name": "qwen2.5-coder:3b"}]})

        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], \
             patch("core.ai_engine.requests.get", side_effect=fake_get), \
             patch("core.ai_engine.requests.post", side_effect=fake_post):
            client.post("/api/settings", json={"provider": "ollama", "model_ollama": "qwen2.5-coder:3b"})
            rs1 = client.post("/api/chat/stream", json={
                "message": "Remember codename COBALT_9182.",
                "mode": "normal",
                "chat_id": "conv_det_hist",
                "web_search_enabled": False,
            })
            self.assertEqual(rs1.status_code, 200)
            events = [json.loads(b[5:].strip()) for b in rs1.data.decode("utf-8").strip().split("\n\n") if b.startswith("data:")]
            deltas = [e["data"]["delta"] for e in events if e.get("event") == "response_delta"]
            comp = [e["data"] for e in events if e.get("event") == "response_completed"][0]
            self.assertEqual(deltas, ["Acknowledged ", "codename ", "COBALT_9182."])
            self.assertEqual(comp["reply"], "Acknowledged codename COBALT_9182.")

            rc2 = client.post("/api/chat", json={
                "message": "Repeat my codename.",
                "mode": "normal",
                "chat_id": "conv_det_hist",
                "web_search_enabled": False,
            })
            self.assertEqual(rc2.status_code, 200)
            self.assertEqual(rc2.get_json()["reply"], "Your codename is COBALT_9182.")
            self.assertEqual(len(self.msgs[("uid_ollama_alice", "conv_det_hist")]), 4)

    def test_03_multipart_complete_code_and_real_continuation(self):
        client = app_mod.app.test_client()
        patches = self._patched_env()
        real_post = requests.post
        chat_post_calls = []

        def tracked_post(url, *args, **kwargs):
            if "/api/chat" in str(url):
                chat_post_calls.append(kwargs.get("json") or {})
            return real_post(url, *args, **kwargs)

        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], \
             patch("core.ai_engine.requests.post", side_effect=tracked_post):
            client.post("/api/settings", json={"provider": "ollama", "model_ollama": "qwen2.5-coder:3b"})

            # A. Multi-file Complete Code request
            rc = client.post("/api/chat", json={
                "message": (
                    "Create a complete 2-file Python solution without placeholders: "
                    "1) `math_utils.py` containing add(a, b) and factorial(n) with validation, and "
                    "2) `test_math_utils.py` using unittest testing both functions. "
                    "Label each file cleanly with its filename and provide complete code."
                ),
                "mode": "code",
                "chat_id": "conv_qwen_code",
                "web_search_enabled": False,
            })
            self.assertEqual(rc.status_code, 200)
            dc = rc.get_json()
            reply = dc["reply"]
            self.assertIn("math_utils.py", reply)
            self.assertIn("test_math_utils.py", reply)
            self.assertIn("def factorial", reply)
            self.assertIn("unittest", reply)
            self.assertNotIn("implement this yourself", reply.lower())
            self.assertEqual(reply.count("```") % 2, 0)

            # B. Force real low num_predict cap so Qwen hits done_reason=="length" and verify real continuation stitches cleanly
            chat_post_calls.clear()
            app_mod.ai_engine.config["ollama_num_predict"] = 256
            rc_cont = client.post("/api/chat", json={
                "message": "Write a complete Python module `stack_queue.py` implementing both a Stack class and a Queue class with push, pop, peek, size, and is_empty methods, plus clean docstrings and a short __main__ self-check.",
                "mode": "code",
                "chat_id": "conv_qwen_cont",
                "web_search_enabled": False,
            })
            self.assertEqual(rc_cont.status_code, 200)
            d_cont = rc_cont.get_json()
            self.assertGreaterEqual(len(chat_post_calls), 2, f"Expected multi-turn automatic continuation, saw {len(chat_post_calls)} call(s)")
            self.assertIn("class Stack", d_cont["reply"])
            self.assertIn("class Queue", d_cont["reply"])

    def test_04_disconnected_ollama_no_cloud_fallback_and_clean_history(self):
        client = app_mod.app.test_client()
        patches = self._patched_env()

        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], \
             patch.object(app_mod.ai_engine, "_call_gemini") as m_gem, \
             patch.object(app_mod.ai_engine, "_call_groq") as m_groq, \
             patch.object(app_mod.ai_engine, "_call_openai") as m_oai:
            # Put user keys for all 3 cloud providers to prove Ollama NEVER falls back to cloud
            self.test_vault.set_user_key("uid_ollama_alice", "gemini", "AIzaSyShouldNotBeUsedForOllama1234")
            self.test_vault.set_user_key("uid_ollama_alice", "groq", "gsk_ShouldNotBeUsedForOllama1234")
            self.test_vault.set_user_key("uid_ollama_alice", "openai", "sk-ShouldNotBeUsedForOllama1234")
            self.test_vault.set_preferences("uid_ollama_alice", provider="ollama", model_ollama="qwen2.5-coder:3b")

            # Reject public/non-localhost Ollama URL cleanly
            with self.assertRaises(ValueError):
                app_mod.ai_engine.normalize_local_ollama_url("https://evil-public.example.com:11434")

            # Point Ollama to closed local port -> disconnected
            app_mod.ai_engine.config["ollama_url"] = "http://127.0.0.1:19999"
            app_mod.ai_engine._ollama_status_cache = None

            st_resp = client.get("/api/ollama/status?refresh=1")
            st_json = st_resp.get_json()
            self.assertFalse(st_json["connected"])
            self.assertIn("disconnected", st_json["error"].lower())

            r_fail = client.post("/api/chat", json={
                "message": "Hello Qwen",
                "chat_id": "conv_offline_ollama",
                "web_search_enabled": False,
            })
            self.assertEqual(r_fail.status_code, 503)
            err_json = r_fail.get_json()
            self.assertEqual(err_json["code"], "OLLAMA_UNAVAILABLE")
            self.assertFalse(m_gem.called)
            self.assertFalse(m_groq.called)
            self.assertFalse(m_oai.called)
            # Disconnected error must not leave broken/assistant messages inside conversation history
            self.assertEqual(len(self.msgs.get(("uid_ollama_alice", "conv_offline_ollama"), [])), 0)

            rs_fail = client.post("/api/chat/stream", json={
                "message": "Hello Qwen stream",
                "chat_id": "conv_offline_ollama",
                "web_search_enabled": False,
            })
            self.assertEqual(rs_fail.status_code, 200)
            sse_err = rs_fail.data.decode("utf-8")
            self.assertIn('"event": "error"', sse_err)
            self.assertIn("OLLAMA_UNAVAILABLE", sse_err)
            self.assertFalse(m_gem.called)


if __name__ == "__main__":
    unittest.main(verbosity=2)
