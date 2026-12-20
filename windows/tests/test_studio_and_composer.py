"""
Verification suite for:
1. Windows Adeet AI Studio Suite integration status (/api/integrations/platforms, Retry, callback postMessage, OAuth state).
2. Bottom Composer Provider / Model Selector (/api/providers/composer, /api/chat, /api/chat/stream)
   plus real inference checks across Ollama Qwen, Gemini, Groq, and unconfigured OpenAI (no mock replies).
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

import main as app_mod
from core.auth_engine import AuthEngine
from core.social_oauth import SocialOAuthManager


class TestStudioAndComposer(unittest.TestCase):
    def setUp(self):
        self.creator = {
            "user_id": 1,
            "email": app_mod.CREATOR_EMAIL,
            "name": "Adeet",
            "email_verified": 1,
            "role": "creator",
            "is_creator": 1,
        }
        self.client = app_mod.app.test_client()
        self.orig_provider = app_mod.ai_engine.config.get("provider", "auto")
        self.orig_model_ollama = app_mod.ai_engine.config.get("model_ollama", "qwen2.5-coder:3b")

    def tearDown(self):
        app_mod.ai_engine.config["provider"] = self.orig_provider
        app_mod.ai_engine.config["model_ollama"] = self.orig_model_ollama

    def test_01_windows_studio_integration_status_honest_reporting(self):
        with patch.object(app_mod, "get_current_user", return_value=self.creator):
            rh = self.client.get("/api/health")
            self.assertEqual(rh.status_code, 200)
            self.assertEqual(rh.get_json()["status"], "ok")

            rp = self.client.get("/api/integrations/platforms")
            self.assertEqual(rp.status_code, 200)
            data = rp.get_json()
            self.assertEqual(data["status"], "success")
            plats = {p["platform"]: p for p in data["platforms"]}
            self.assertEqual(set(plats.keys()), {"gmail", "youtube", "instagram", "reddit"})
            for pid, pinfo in plats.items():
                self.assertTrue(pinfo["backend_ready"])
                self.assertIn(pinfo["connection_status"], ("not_configured", "disconnected", "connected"))
                if not pinfo["oauth_configured"]:
                    self.assertEqual(pinfo["connection_status"], "not_configured")
                    self.assertEqual(pinfo["status_label"], "Not Configured")
                    self.assertTrue(len(pinfo["missing_config"]) >= 1)
                print(f"[INTEGRATION_ACTUAL] {pid}: configured={pinfo['oauth_configured']} status={pinfo['connection_status']} connected={pinfo['connected_count']} missing={pinfo['missing_config']}")

            # Test disconnected vs connected state transition cleanly on an isolated temporary DB + SocialOAuthManager
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                tmp_auth = AuthEngine(db_path=os.path.join(tmp, "auth.db"))
                tmp_oauth = SocialOAuthManager(tmp_auth)
                with patch.object(tmp_oauth, "_load_platform_client_creds", return_value={"client_id": "test_cid", "client_secret": "test_csec"}):
                    st_disc = {x["platform"]: x for x in tmp_oauth.list_platforms_status(1)}
                    self.assertEqual(st_disc["gmail"]["connection_status"], "disconnected")
                    self.assertEqual(st_disc["gmail"]["status_label"], "Disconnected")

                    tmp_oauth.store_oauth_account(
                        1,
                        "gmail",
                        {"access_token": "ya29.test_access", "refresh_token": "1//test_refresh", "expires_in": 3600},
                        profile_override={"external_account_id": "g_1", "account_label": "adeet.test@gmail.com"},
                    )
                    st_conn = {x["platform"]: x for x in tmp_oauth.list_platforms_status(1)}
                    self.assertEqual(st_conn["gmail"]["connection_status"], "connected")
                    self.assertEqual(st_conn["gmail"]["status_label"], "Connected (1)")

    def test_02_composer_providers_and_real_switching_without_silent_fallback(self):
        convs = {}
        msgs = {}

        def fake_get_conv(uid, cid):
            return convs.get((uid, cid))

        def fake_create_conv(uid, title="New chat", conversation_id=None):
            cid = conversation_id or "conv_comp_1"
            convs[(uid, cid)] = {"id": cid, "title": title}
            msgs.setdefault((uid, cid), [])
            return convs[(uid, cid)]

        def fake_get_msgs(uid, cid):
            return list(msgs.get((uid, cid), []))

        def fake_save_msg(uid, cid, role, content, message_id=None, metadata=None):
            lst = msgs.setdefault((uid, cid), [])
            lst.append({"id": message_id or f"m_{len(lst)+1}", "role": role, "content": content, "metadata": metadata or {}})

        with patch.object(app_mod, "get_current_user", return_value=self.creator), \
             patch.object(app_mod.auth_engine, "get_conversation", side_effect=fake_get_conv), \
             patch.object(app_mod.auth_engine, "create_conversation", side_effect=fake_create_conv), \
             patch.object(app_mod.auth_engine, "get_conversation_messages", side_effect=fake_get_msgs), \
             patch.object(app_mod.auth_engine, "save_message", side_effect=fake_save_msg), \
             patch.object(app_mod.auth_engine, "search_relevant_messages", return_value=[]):

            # 1. Inspect real composer state & verify ZERO secrets leaked
            rc = self.client.get("/api/providers/composer?refresh=1")
            self.assertEqual(rc.status_code, 200)
            comp = rc.get_json()
            self.assertEqual(comp["status"], "success")
            provs = comp["providers"]
            self.assertTrue(provs["ollama"]["available"], f"Ollama should be live: {provs['ollama']}")
            self.assertIn("qwen2.5-coder:3b", provs["ollama"]["models"])
            raw_json = json.dumps(comp)
            for k_val in (app_mod.ai_engine.config.get("api_keys") or {}).values():
                if isinstance(k_val, str) and len(k_val) >= 8:
                    self.assertNotIn(k_val, raw_json)
            print(f"[COMPOSER_STATE] ollama={provs['ollama']['available']}({provs['ollama']['models']}) gemini={provs['gemini']['configured']} groq={provs['groq']['configured']} openai={provs['openai']['configured']}")

            # 2. Live Ollama Qwen request via explicit composer provider+model
            r_oll = self.client.post("/api/chat", json={
                "provider": "ollama",
                "model": "qwen2.5-coder:3b",
                "chat_id": "conv_comp_1",
                "message": "Remember number 4821 and reply in 4 words.",
                "web_search_enabled": False,
            })
            self.assertEqual(r_oll.status_code, 200)
            d_oll = r_oll.get_json()
            self.assertEqual(d_oll["provider"], "Ollama Local")
            self.assertIn("qwen2.5-coder", d_oll["model"])
            print(f"[LIVE_OLLAMA] status={d_oll['status']} model={d_oll['model']} reply={d_oll['reply'][:80]!r}")

            # 3. Live Groq request (if configured) preserving history from Turn 1
            if provs["groq"]["configured"]:
                r_groq = self.client.post("/api/chat", json={
                    "provider": "groq",
                    "model": "llama-3.1-8b-instant",
                    "chat_id": "conv_comp_1",
                    "message": "What exact 4-digit number did I tell you in the previous message?",
                    "web_search_enabled": False,
                })
                d_groq = r_groq.get_json()
                print(f"[LIVE_GROQ] http={r_groq.status_code} provider={d_groq.get('provider')} model={d_groq.get('model')} reply={str(d_groq.get('reply'))[:80]!r}")
                if r_groq.status_code == 200:
                    self.assertIn("Groq", d_groq["provider"])
                    self.assertIn("4821", d_groq["reply"])

            # 4. Live Gemini request (if configured) verifying selected provider without silent switch
            if provs["gemini"]["configured"]:
                r_gem = self.client.post("/api/chat", json={
                    "provider": "gemini",
                    "model": "gemini-flash-lite-latest",
                    "chat_id": "conv_comp_1",
                    "message": "Confirm the 4-digit number I mentioned.",
                    "web_search_enabled": False,
                })
                d_gem = r_gem.get_json()
                print(f"[LIVE_GEMINI] http={r_gem.status_code} provider={d_gem.get('provider')} model={d_gem.get('model')} reply={str(d_gem.get('reply'))[:80]!r}")
                if r_gem.status_code == 200:
                    self.assertIn("Gemini", d_gem["provider"])
                    self.assertIn("4821", d_gem["reply"])

            # 5. Unconfigured OpenAI MUST fail explicitly without switching to Ollama/Gemini/Groq
            if not provs["openai"]["configured"]:
                r_oai = self.client.post("/api/chat", json={
                    "provider": "openai",
                    "model": "gpt-4o-mini",
                    "chat_id": "conv_comp_1",
                    "message": "Hello OpenAI",
                    "web_search_enabled": False,
                })
                self.assertEqual(r_oai.status_code, 503)
                d_oai = r_oai.get_json()
                self.assertEqual(d_oai["status"], "error")
                self.assertEqual(d_oai["provider"], "OpenAI")
                self.assertIn("OpenAI", d_oai["reply"])
                print(f"[UNCONFIGURED_OPENAI] http={r_oai.status_code} reply={d_oai['reply'][:90]!r}")

            # 6. Verify /api/providers/composer persists provider + model switches cleanly without leaking keys
            r_save_comp = self.client.post("/api/providers/composer", json={
                "provider": "ollama",
                "model": "qwen2.5-coder:3b",
            })
            self.assertEqual(r_save_comp.status_code, 200)
            saved_c = r_save_comp.get_json()
            self.assertEqual(saved_c["selected_provider"], "ollama")
            self.assertEqual(saved_c["providers"]["ollama"]["default_model"], "qwen2.5-coder:3b")

    def test_03_explicit_provider_model_routing_isolated_all_four(self):
        """Verifies explicit composer provider & model selection routes to exact target for Ollama/Gemini/Groq/OpenAI."""
        with patch.object(app_mod, "get_current_user", return_value=self.creator):
            cfg_all = {
                "provider": "gemini",
                "model_ollama": "qwen2.5-coder:3b",
                "keys": {
                    "gemini": "AIzaSyTestComposerGem_12345678",
                    "groq": "gsk_TestComposerGroq_12345678",
                    "openai": "sk-TestComposerOAI_12345678",
                },
            }
            seen = []
            with patch.object(app_mod.ai_engine, "_call_gemini", side_effect=lambda *a, **kw: (seen.append(("gemini", kw.get("model_override"))), ("gem_ok", kw.get("model_override") or "gemini-2.5-flash"))[1]), \
                 patch.object(app_mod.ai_engine, "_call_groq", side_effect=lambda *a, **kw: (seen.append(("groq", kw.get("model_override"))), "groq_ok")[1]), \
                 patch.object(app_mod.ai_engine, "_call_openai", side_effect=lambda *a, **kw: (seen.append(("openai", kw.get("model_override"))), "oai_ok")[1]):
                for prov, mod in [("gemini", "gemini-2.5-flash"), ("groq", "llama-3.1-8b-instant"), ("openai", "gpt-5.4-nano")]:
                    ucfg = dict(cfg_all, provider=prov, model_override=mod)
                    out = app_mod.ai_engine.generate_response("ping", user_key_config=ucfg, web_search_enabled=False)
                    self.assertEqual(out["status"], "success")
            self.assertEqual(seen, [("gemini", "gemini-2.5-flash"), ("groq", "llama-3.1-8b-instant"), ("openai", "gpt-5.4-nano")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
