import gc
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from core.auth_engine import AuthEngine
from core.social_oauth import SocialOAuthManager, TokenVault
from core.platform_store import PlatformStore
from core.instagram_engine import InstagramEngine
from core.smart_home_engine import SmartHomeEngine, ELECTRICAL_SAFETY_NOTICE
from core.automation_engine import AutomationEngine
from core.command_engine import UnifiedCommandEngine


class FakeResp:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json = json_data
        self.text = text or (json.dumps(json_data) if json_data is not None else "")
        self.content = self.text.encode("utf-8")

    def json(self):
        return self._json if self._json is not None else {}


class TestMasterAdvancedCapabilities(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_adv.db")
        self.auth = AuthEngine(db_path=self.db_path)
        self.vault = TokenVault(key_file_path=os.path.join(self.tmp.name, ".vault.key"))
        self.oauth = SocialOAuthManager(self.auth, vault=self.vault)
        self.store = PlatformStore(self.auth, vault=self.vault)
        self.ig = InstagramEngine(self.oauth, store=self.store)
        self.sh = SmartHomeEngine(self.store)
        self.aut = AutomationEngine(self.store, smart_home=self.sh, instagram=self.ig)
        self.cmd = UnifiedCommandEngine(self.store, smart_home=self.sh, instagram=self.ig, automation=self.aut)

        self.u1 = self.auth.register("owner_adv@example.com", "StrongPass123", "AlexOne", save_os=False)["user"]["id"]
        self.u2 = self.auth.register("other_adv@example.com", "StrongPass123", "AlexTwo", save_os=False)["user"]["id"]

    def tearDown(self):
        self.cmd = None
        self.aut = None
        self.sh = None
        self.ig = None
        self.store = None
        self.oauth = None
        self.auth = None
        gc.collect()
        try:
            self.tmp.cleanup()
        except PermissionError:
            pass

    def test_instagram_dual_accounts_personal_restrictions_and_brand_approval(self):
        # Connect My Instagram (Personal) and Adeet AI Instagram (Brand Business)
        self.oauth.store_oauth_account(
            self.u1,
            "instagram_personal",
            {"access_token": "secret_pers_tok_999", "expires_in": 3600},
            profile_override={"external_account_id": "ig_p_1", "account_label": "@my_personal_ig", "account_type": "PERSONAL"},
        )
        self.oauth.store_oauth_account(
            self.u1,
            "instagram",
            {"access_token": "secret_brand_tok_888", "expires_in": 3600},
            profile_override={"external_account_id": "17841400001", "ig_user_id": "17841400001", "account_label": "@adeet_ai_official", "account_type": "BUSINESS"},
        )

        # Verify raw tokens NEVER stored unencrypted in DB
        with sqlite3.connect(self.db_path) as conn:
            dump = "\n".join(str(r) for r in conn.execute("SELECT encrypted_tokens FROM connected_accounts").fetchall())
            self.assertNotIn("secret_pers_tok_999", dump)
            self.assertNotIn("secret_brand_tok_888", dump)

        dual = self.ig.list_dual_accounts(self.u1)
        self.assertTrue(dual["my_instagram"]["connected"])
        self.assertFalse(dual["my_instagram"]["capabilities"]["can_publish"])
        self.assertTrue(dual["brand_instagram"]["connected"])
        self.assertTrue(dual["brand_instagram"]["capabilities"]["can_publish"])

        # Personal draft works, but publishing / live comment / insights MUST fail transparently as unsupported
        draft_pers = self.ig.save_calendar_item(self.u1, "Personal Caption Draft", caption="Testing personal draft", account_role="personal", scheduled_for="2026-12-20T10:00")
        self.assertEqual(draft_pers["status"], "success")
        pers_pub = self.ig.publish_calendar_item(self.u1, draft_pers["id"], confirmed=True)
        self.assertEqual(pers_pub["status"], "unsupported")
        self.assertEqual(pers_pub["code"], "UNSUPPORTED_FOR_PERSONAL_ACCOUNT")

        pers_rep = self.ig.reply_to_comment(self.u1, "cmt_1", "Thanks!", confirmed=True, account_role="personal")
        self.assertEqual(pers_rep["status"], "unsupported")
        self.assertEqual(pers_rep["draft_reply"], "Thanks!")

        # Brand Instagram AI content generation + mandatory approval gate + verified publish
        fake_ai = lambda prompt: {"status": "success", "provider": "gemini", "model": "gemini-2.5-flash", "reply": json.dumps({
            "hook": "Adeet AI Smart Home",
            "caption": "Control your room by voice cleanly.",
            "hashtags": ["AdeetAI", "SmartHome"],
            "image_brief": "Minimal studio room",
            "video_script": [{"scene": 1, "visual": "Room lights", "narration": "Turn on bedroom lights", "duration_sec": 3}],
            "alt_text": "Smart bedroom",
            "posting_notes": "Best evening",
        })}
        gen = self.ig.generate_studio_content(self.u1, "Smart Home launch", content_kind="REELS", account_role="brand", ai_generator_fn=fake_ai)
        self.assertEqual(gen["status"], "success")
        self.assertEqual(gen["generated"]["hook"], "Adeet AI Smart Home")

        brand_draft = self.ig.save_calendar_item(
            self.u1, "Adeet Reel 1", caption="Launch day!", hashtags=["AdeetAI"], content_kind="REELS",
            account_role="brand", media_url="https://cdn.example.com/reel1.mp4", scheduled_for="2026-12-20T18:00"
        )
        # User 2 isolation
        self.assertEqual(self.ig.list_calendar_items(self.u2), [])
        self.assertFalse(self.ig.delete_calendar_item(self.u2, brand_draft["id"]))

        # Unconfirmed publish routes to approval queue
        need_apr = self.ig.publish_calendar_item(self.u1, brand_draft["id"], confirmed=False)
        self.assertTrue(need_apr["requires_confirmation"])

        def mock_post(url, data=None, timeout=15, **kwargs):
            if url.endswith("/media"):
                return FakeResp(200, {"id": "cont_991"})
            if url.endswith("/media_publish"):
                return FakeResp(200, {"id": "ig_pub_777"})
            return FakeResp(400, {"error": {"message": "bad"}})

        with patch("core.instagram_engine.requests.post", side_effect=mock_post):
            pub_ok = self.ig.publish_calendar_item(self.u1, brand_draft["id"], confirmed=True)
        self.assertEqual(pub_ok["status"], "success")
        self.assertEqual(pub_ok["id"], "ig_pub_777")

    def test_smart_home_ha_fan_compatibility_light_and_room_verification(self):
        ha_states = {
            "light.bedroom_ceiling": {"entity_id": "light.bedroom_ceiling", "state": "off", "attributes": {"friendly_name": "Bedroom Ceiling Light", "supported_color_modes": ["brightness", "rgb"]}},
            "switch.bedroom_lamp_relay": {"entity_id": "switch.bedroom_lamp_relay", "state": "off", "attributes": {"friendly_name": "Bedroom Normal Lamp Relay"}},
            "fan.ceiling_ir": {"entity_id": "fan.ceiling_ir", "state": "off", "attributes": {"friendly_name": "Bedroom Ceiling Fan Broadlink IR", "supported_features": 1, "percentage": 0}},
            "fan.den_rf": {"entity_id": "fan.den_rf", "state": "on", "attributes": {"friendly_name": "Den Bond RF Fan", "supported_features": 1, "percentage": 50}},
            "light.porch_offline": {"entity_id": "light.porch_offline", "state": "unavailable", "attributes": {"friendly_name": "Porch Light"}},
        }

        def mock_get(url, headers=None, timeout=8, **kwargs):
            if url.endswith("/api/config"):
                if "bad" in (headers or {}).get("Authorization", ""):
                    return FakeResp(401, {"message": "Unauthorized"})
                return FakeResp(200, {"location_name": "Adeet House", "version": "2026.11.0"})
            if url.endswith("/api/states"):
                return FakeResp(200, list(ha_states.values()))
            for eid, ent in ha_states.items():
                if url.endswith(f"/api/states/{eid}"):
                    return FakeResp(200, ent)
            return FakeResp(404, {})

        def mock_post(url, headers=None, json=None, timeout=10, **kwargs):
            eid = (json or {}).get("entity_id", "")
            if "/services/light/turn_on" in url and eid in ha_states:
                ha_states[eid]["state"] = "on"
                return FakeResp(200, [ha_states[eid]])
            if "/services/switch/turn_on" in url and eid in ha_states:
                ha_states[eid]["state"] = "on"
                return FakeResp(200, [ha_states[eid]])
            if "/services/fan/turn_off" in url and eid in ha_states:
                ha_states[eid]["state"] = "off"
                return FakeResp(200, [ha_states[eid]])
            if "/services/fan/turn_on" in url and eid in ha_states:
                # Simulate mismatch on ceiling_ir if desired later; keep honest on match
                ha_states[eid]["state"] = "on"
                return FakeResp(200, [ha_states[eid]])
            if "/services/fan/set_percentage" in url and eid in ha_states:
                ha_states[eid]["state"] = "on"
                ha_states[eid]["attributes"]["percentage"] = json.get("percentage", 50)
                return FakeResp(200, [ha_states[eid]])
            return FakeResp(400, {})

        with patch("core.smart_home_engine.requests.get", side_effect=mock_get), patch("core.smart_home_engine.requests.post", side_effect=mock_post):
            bad_conn = self.sh.connect_home_assistant(self.u1, "http://192.168.1.50:8123", "bad_token_123456")
            self.assertEqual(bad_conn["status"], "error")

            ok_conn = self.sh.connect_home_assistant(self.u1, "http://192.168.1.50:8123", "valid_long_lived_ha_token_abc")
            self.assertEqual(ok_conn["status"], "success")
            self.assertEqual(ok_conn["discovered_count"], 5)

            # Verify HA token encrypted in SQLite
            with sqlite3.connect(self.db_path) as conn:
                enc = conn.execute("SELECT encrypted_credentials FROM smart_integrations WHERE user_id = ?", (self.u1,)).fetchone()[0]
                self.assertNotIn("valid_long_lived_ha_token_abc", enc)

            # Room assignment & safety notice check
            self.sh.assign_device_room(self.u1, "light.bedroom_ceiling", "Bedroom")
            self.sh.assign_device_room(self.u1, "switch.bedroom_lamp_relay", "Bedroom")
            devs = self.sh.list_devices(self.u1)
            relay = next(d for d in devs if d["external_entity_id"] == "switch.bedroom_lamp_relay")
            self.assertEqual(relay["hardware_type"], "normal_light_relay")
            self.assertIn("qualified electrician", relay["bridge_info"]["safety_notice"])
            self.assertIn("qualified electrician", ELECTRICAL_SAFETY_NOTICE)

            # Fan compatibility check
            compat = self.sh.inspect_fan_compatibility(self.u1)
            protos = {f["entity_id"]: f["detected_protocol"] for f in compat["fans"]}
            self.assertIn("IR Bridge", protos["fan.ceiling_ir"])
            self.assertIn("RF Bridge", protos["fan.den_rf"])

            # Room lights control & unavailable check
            unavail = self.sh.control_device(self.u1, "light.porch_offline", "turn_on")
            self.assertEqual(unavail["code"], "DEVICE_UNAVAILABLE")

            # Cross-user isolation: User 2 cannot control User 1's devices
            u2_ctrl = self.sh.control_device(self.u2, "light.bedroom_ceiling", "turn_on")
            self.assertEqual(u2_ctrl["status"], "error")

            # Unified voice/chat commands across multiple modes
            v_res = self.cmd.handle_natural_command(self.u1, "Hey Adeet, turn on my bedroom lights.", source="voice", mode="classic_jarvis")
            self.assertTrue(v_res["handled"])
            self.assertEqual(v_res["status"], "success")
            self.assertEqual(ha_states["light.bedroom_ceiling"]["state"], "on")
            self.assertEqual(ha_states["switch.bedroom_lamp_relay"]["state"], "on")

            f_state = self.cmd.handle_natural_command(self.u1, "Is my fan running?", source="chat", mode="grok_abuse")
            self.assertTrue(f_state["handled"])
            self.assertIn("off", f_state["reply"].lower())

            # Automation Center agent proposal approval gate
            aut_cmd = self.cmd.handle_natural_command(self.u1, "Activate Night Mode every night automation", source="chat")
            self.assertTrue(aut_cmd["handled"])
            self.assertTrue(aut_cmd["requires_confirmation"])
            rule_id = aut_cmd["result"]["rule"]["id"]
            # Cannot enable without approval
            blocked = self.aut.update_rule(self.u1, rule_id, {"enabled": True})
            self.assertEqual(blocked["code"], "APPROVAL_REQUIRED")
            # Approve & verify active
            self.aut.approve_rule(self.u1, rule_id, enable=True)
            self.assertTrue(self.aut.get_rule(self.u1, rule_id)["enabled"])

            # Disconnect HA cleans stored token & devices
            self.sh.disconnect_home_assistant(self.u1)
            self.assertFalse(self.sh.get_connection_status(self.u1)["connected"])
            self.assertEqual(self.sh.list_devices(self.u1), [])

    def test_flask_advanced_http_routes_auth_and_wiring(self):
        import main as app_mod

        client = app_mod.app.test_client()
        fake_user = {"user_id": self.u1, "email": "owner_adv@example.com", "role": "user", "is_creator": 0, "email_verified": 1}

        # Unauthenticated requests when get_current_user returns None fail closed with 401
        with patch.object(app_mod, "get_current_user", return_value=None):
            for path in (
                "/api/studio/instagram/overview",
                "/api/smart-home/status",
                "/api/automation/rules",
                "/api/automation/approvals",
                "/api/command",
            ):
                r = client.get(path)
                self.assertEqual(r.status_code, 401, f"Expected 401 on {path}, got {r.status_code}")

        # Authenticated requests work cleanly and expose 17 unified tools
        with patch.object(app_mod, "get_current_user", return_value=fake_user):
            r_cmd = client.get("/api/command")
            self.assertEqual(r_cmd.status_code, 200)
            tools = {t["name"] for t in r_cmd.get_json().get("tools", [])}
            self.assertIn("home_control_device", tools)
            self.assertIn("instagram_publish_post", tools)
            self.assertIn("automation_create", tools)

            r_reg = client.get("/api/tools/registry")
            self.assertEqual(r_reg.status_code, 200)
            self.assertIn("unified_commands", r_reg.get_json())

    def test_android_and_windows_ui_settings_and_auth_fixes(self):
        import re

        _win_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        root = _win_root if os.path.isdir(os.path.join(_win_root, "android")) else os.path.dirname(_win_root)
        with open(os.path.join(root, "android", "app", "src", "main", "assets", "www", "index.html"), "r", encoding="utf-8") as f:
            android_html = f.read()
        with open(os.path.join(_win_root, "ui", "templates", "index.html"), "r", encoding="utf-8") as f:
            win_html = f.read()
        with open(os.path.join(root, "android", "app", "src", "main", "java", "com", "adeet", "ai", "WebAppInterface.java"), "r", encoding="utf-8") as f:
            java_src = f.read()
        with open(os.path.join(root, "android", "app", "src", "main", "assets", "www", "adeet_suite.js"), "r", encoding="utf-8") as f:
            suite_js = f.read()
        with open(os.path.join(root, "android", "app", "src", "main", "assets", "www", "adeet_advanced_suite.js"), "r", encoding="utf-8") as f:
            adv_js = f.read()

        # 1. Six sidebar quick-launch buttons removed from Android .drawer-nav and Windows #sideContext
        m_drawer = re.search(r'<nav class="drawer-nav"[\s\S]*?</nav>', android_html)
        self.assertIsNotNone(m_drawer)
        drawer_block = m_drawer.group(0)
        for label in ("Social Studio", "Smart Home", "Automation", "Accounts", "Devices", "Approvals"):
            self.assertNotIn(label, drawer_block, f"Removed quick-launch button '{label}' still in Android drawer-nav")
        self.assertIn("btnOpenAdeetSuite", suite_js)

        m_side = re.search(r'<aside\b[^>]*id="sideContext"[\s\S]*?</aside>', win_html)
        self.assertIsNotNone(m_side)
        for label in ("Social Studio", "Smart Home", "Automation", "Accounts", "Devices", "Approvals"):
            self.assertNotIn(label, m_side.group(0))
        with open(os.path.join(_win_root, "ui", "static", "js", "adeet_suite.js"), "r", encoding="utf-8") as f:
            win_suite_js = f.read()
        self.assertIn("btnOpenAdeetSuite", win_suite_js)

        # 2. Prominent AI Provider & API Keys settings subpage + Test/Show-Hide/Remove + fallback order
        self.assertIn('data-sub="AI Provider and API Keys"', android_html)
        self.assertIn("testProviderKeyLive", android_html)
        self.assertIn("/api/keys/", android_html)
        self.assertIn("Auto (Gemini &rarr; Groq &rarr; OpenAI)", android_html)

        # 3. Authentication token lifecycle & Google loopback refreshToken preservation
        self.assertIn("refreshToken:u.refreshToken||''", java_src)
        self.assertIn("decodeJwtExpMs", android_html)
        self.assertIn(r"/adeet-ai-official\.netlify\.app/i.test(serverUrl)", android_html)
        self.assertIn("window.openAuthScreen = openAuthScreen", android_html)
        self.assertIn("resolveBearerTokenAsync(true)", suite_js)
        self.assertIn("btnAdvSignInRefresh", adv_js)
        self.assertIn("btnCloseAdeetSuite", adv_js)


if __name__ == "__main__":
    unittest.main()
