import os
import secrets
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from core.auth_engine import AuthEngine, CREATOR_EMAIL
from core.social_oauth import SocialOAuthManager, SocialPlatformSpec, TokenVault


class TestPhase3AuthOAuthIsolation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_adeet.db")
        os.environ["ADEET_AI_CREATOR_PASSWORD"] = "TestOwnerStrongPass#2026"
        self.auth = AuthEngine(db_path=self.db_path)
        self.sent_otps = []
        self.auth.set_otp_dispatcher(lambda ch, tgt, code, purp: self.sent_otps.append((ch, tgt, code, purp)) or {"delivered": True, "provider": "test"})
        self.vault = TokenVault(key_file_path=os.path.join(self.tmp.name, ".test_vault.key"))
        self.oauth = SocialOAuthManager(self.auth, vault=self.vault)

    def tearDown(self):
        os.environ.pop("ADEET_AI_CREATOR_PASSWORD", None)
        import gc
        self.auth = None
        self.oauth = None
        gc.collect()
        try:
            self.tmp.cleanup()
        except PermissionError:
            pass

    def test_multi_device_otp_trust_and_cross_user_isolation(self):
        reg_a = self.auth.register("alice@example.com", "AlicePass123", "Alice", save_os=False)
        reg_b = self.auth.register("bob@example.com", "BobPass123", "Bob", save_os=False)
        self.assertEqual(reg_a["status"], "success")
        self.assertEqual(reg_b["status"], "success")
        uid_a = reg_a["user"]["id"]
        uid_b = reg_b["user"]["id"]

        # New unknown device triggers OTP
        res_new = self.auth.login(
            "alice@example.com", "AlicePass123", save_os=False,
            device_id="phone_1", device_name="Realme RMX5101", platform="Android 16", approx_location="IN"
        )
        self.assertTrue(res_new.get("requires_otp"))
        ch_id = res_new["challenge_id"]
        otp_code = self.sent_otps[-1][2]

        # Wrong OTP fails
        bad = self.auth.verify_new_device_otp(ch_id, "000000", save_os=False)
        self.assertEqual(bad["status"], "error")

        # Correct OTP verifies and marks device trusted
        ok = self.auth.verify_new_device_otp(ch_id, otp_code, save_os=False)
        self.assertEqual(ok["status"], "success")
        tok_a1 = ok["token"]

        # Subsequent login from phone_1 succeeds directly without OTP
        res_repeat = self.auth.login(
            "alice@example.com", "AlicePass123", save_os=False,
            device_id="phone_1", device_name="Realme RMX5101", platform="Android 16"
        )
        self.assertEqual(res_repeat["status"], "success")
        self.assertFalse(res_repeat.get("requires_otp", False))

        # Bob cannot revoke Alice's session
        alice_sess = self.auth.list_user_sessions_with_devices(uid_a, current_token=tok_a1)
        self.assertGreaterEqual(len(alice_sess["sessions"]), 1)
        target_sid = alice_sess["sessions"][0]["session_id"]
        bob_attack = self.auth.revoke_user_device_session(uid_b, session_id=target_sid, device_id="phone_1")
        self.assertEqual(bob_attack["status"], "error")

        # Alice revoking phone_1 invalidates device trust and forces OTP next time
        alice_rev = self.auth.revoke_user_device_session(uid_a, device_id="phone_1")
        self.assertEqual(alice_rev["status"], "success")
        res_after_rev = self.auth.login("alice@example.com", "AlicePass123", save_os=False, device_id="phone_1")
        self.assertTrue(res_after_rev.get("requires_otp"))

    def test_owner_lockout_15_failures_and_7_day_trusted_session_and_recovery_codes(self):
        # Owner logs in
        own = self.auth.login(CREATOR_EMAIL, "TestOwnerStrongPass#2026", save_os=False)
        self.assertEqual(own["status"], "success")
        uid = own["user"]["id"]
        tok = own["token"]
        self.assertFalse(self.auth.is_owner_session_trusted(uid, tok))

        # Non-owner cannot initiate owner OTP
        reg = self.auth.register("user1@example.com", "Pass1234", "UserOne", save_os=False)
        non_owner = self.auth.initiate_owner_otp(reg["user"]["id"], "Pass1234", channel="email")
        self.assertEqual(non_owner["status"], "error")

        # 15 consecutive failed owner password attempts trigger 15-minute lockout
        for i in range(14):
            r = self.auth.initiate_owner_otp(uid, "WrongPass", channel="email")
            self.assertEqual(r["status"], "error", msg=f"Attempt {i+1}")
        r15 = self.auth.initiate_owner_otp(uid, "WrongPass", channel="email")
        self.assertEqual(r15["status"], "locked")

        # Even right password is blocked while locked
        r_blocked = self.auth.initiate_owner_otp(uid, "TestOwnerStrongPass#2026", channel="email")
        self.assertEqual(r_blocked["status"], "locked")

        # Simulate 24h auto-reset
        with self.auth._get_connection() as conn:
            past = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=25)).strftime("%Y-%m-%d %H:%M:%S")
            conn.cursor().execute("UPDATE owner_security_state SET first_failure_at = ?, locked_until = ? WHERE user_id = ?", (past, past, uid))
            conn.commit()

        # Request & verify Owner OTP over email
        otp_req = self.auth.initiate_owner_otp(uid, "TestOwnerStrongPass#2026", channel="email")
        self.assertEqual(otp_req["status"], "otp_sent")
        code = self.sent_otps[-1][2]
        ver = self.auth.verify_owner_otp(uid, otp_req["challenge_id"], code, session_token=tok)
        self.assertEqual(ver["status"], "success")
        self.assertTrue(self.auth.is_owner_session_trusted(uid, tok))

        # Generate 5 backup recovery codes (single-use)
        codes1 = self.auth.generate_owner_recovery_codes(uid)
        self.assertEqual(len(codes1), 5)
        codes2 = self.auth.generate_owner_recovery_codes(uid)
        self.assertEqual(len(codes2), 5)
        # Old batch must be invalidated
        old_try = self.auth.verify_owner_recovery_code(uid, codes1[0], session_token=tok)
        self.assertEqual(old_try["status"], "error")
        # New batch code works ONCE
        ok_rec = self.auth.verify_owner_recovery_code(uid, codes2[0], session_token=tok)
        self.assertEqual(ok_rec["status"], "success")
        reuse_rec = self.auth.verify_owner_recovery_code(uid, codes2[0], session_token=tok)
        self.assertEqual(reuse_rec["status"], "error")

        # Privacy scrubber strips sensitive tokens/messages
        self.auth.record_owner_alert("login_event", "Test", metadata={"device_name": "PC", "password": "LEAK", "otp_code": "123456", "private_message": "secret chat"})
        alerts = self.auth.list_owner_alerts(limit=5)
        self.assertTrue(len(alerts) > 0)
        for a in alerts:
            self.assertNotIn("password", a["metadata"])
            self.assertNotIn("otp_code", a["metadata"])
            self.assertNotIn("private_message", a["metadata"])

        # Logout invalidates trusted owner session
        self.auth.logout(tok, clear_os=False)
        self.assertFalse(self.auth.is_owner_session_trusted(uid, tok))

    def test_broadcast_server_enforced_24h_expiry(self):
        own = self.auth.login(CREATOR_EMAIL, "TestOwnerStrongPass#2026", save_os=False)
        uid = own["user"]["id"]

        b_now = self.auth.create_broadcast(uid, "Maintenance Notice", "Server maintenance at 10 PM.", priority="priority")
        self.assertEqual(b_now["status"], "success")
        bid_now = b_now["broadcast"]["id"]

        active = self.auth.list_active_broadcasts_for_user()
        self.assertTrue(any(x["id"] == bid_now for x in active))

        # Backdate expires_at past 24h -> must disappear automatically server-side
        with self.auth._get_connection() as conn:
            expired = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
            conn.cursor().execute("UPDATE broadcast_announcements SET expires_at = ? WHERE id = ?", (expired, bid_now))
            conn.commit()
        active_after = self.auth.list_active_broadcasts_for_user()
        self.assertFalse(any(x["id"] == bid_now for x in active_after))

        # Scheduled broadcast begins its 24h expiry only when published
        sched_past = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)).strftime("%Y-%m-%d %H:%M:%S")
        b_sched = self.auth.create_broadcast(uid, "Scheduled Launch", "Welcome to v3", priority="normal", scheduled_for=sched_past)
        self.assertIsNone(b_sched["broadcast"]["expires_at"])
        promoted = self.auth.list_active_broadcasts_for_user()
        match = [x for x in promoted if x["id"] == b_sched["broadcast"]["id"]]
        self.assertEqual(len(match), 1)
        self.assertIsNotNone(match[0]["expires_at"])

    def test_modular_oauth_vault_and_user_isolation(self):
        u1 = self.auth.register("u1@example.com", "Password111", "U1", save_os=False)["user"]["id"]
        u2 = self.auth.register("u2@example.com", "Password222", "U2", save_os=False)["user"]["id"]

        self.oauth.register_platform_adapter(SocialPlatformSpec(platform_id="custom_demo", display_name="DemoPlatform", auth_url="https://example.com/auth", token_url="https://example.com/token"))
        self.assertIn("custom_demo", [p["platform"] for p in self.oauth.list_platforms_status(u1)])

        # Store multi-account for u1 with encrypted tokens
        a1 = self.oauth.store_oauth_account(
            u1, "gmail", {"access_token": "tok_a1_secret", "refresh_token": "ref_a1", "expires_in": 3600},
            profile_override={"external_account_id": "g1", "account_label": "work@gmail.com"}
        )
        a2 = self.oauth.store_oauth_account(
            u1, "gmail", {"access_token": "tok_a2_secret", "refresh_token": "ref_a2", "expires_in": 3600},
            profile_override={"external_account_id": "g2", "account_label": "personal@gmail.com"}
        )
        self.assertEqual(len(self.oauth.list_connected_accounts(u1, "gmail")), 2)
        self.assertEqual(len(self.oauth.list_connected_accounts(u2, "gmail")), 0)

        # Encrypted token is never exposed in list API
        listed_str = str(self.oauth.list_connected_accounts(u1))
        self.assertNotIn("tok_a1_secret", listed_str)
        self.assertNotIn("ref_a1", listed_str)

        # User 2 cannot retrieve User 1's decrypted token or disconnect User 1's account
        tok_denied, _, err_denied = self.oauth.get_valid_access_token(u2, a1["account"]["id"])
        self.assertIsNone(tok_denied)
        self.assertIn("not found", err_denied.lower())
        disc_denied = self.oauth.disconnect_account(u2, a2["account"]["id"])
        self.assertEqual(disc_denied["status"], "error")

        # User 1 CAN decrypt validly
        tok_ok, meta_ok, _ = self.oauth.get_valid_access_token(u1, a1["account"]["id"])
        self.assertEqual(tok_ok, "tok_a1_secret")
        self.assertEqual(meta_ok["account_label"], "work@gmail.com")

    def test_google_signin_flow_cancellation_state_session_and_android_fixes(self):
        from unittest.mock import patch
        import main as app_mod

        client = app_mod.app.test_client()

        # 1. Start Google Sign-In flow without opening real browser window
        with patch("threading.Thread") as mock_thread:
            r_start = client.post("/oauth/google/start")
            self.assertEqual(r_start.status_code, 200)
            st = r_start.get_json()["state"]
            self.assertTrue(len(st) >= 16)
            mock_thread.return_value.start.assert_called_once()

        # 2. Invalid OAuth state must fail closed on /oauth/google/complete & /oauth/google/callback
        r_bad_state = client.post("/oauth/google/complete", json={"state": "tampered_state", "idToken": "fake"})
        self.assertEqual(r_bad_state.status_code, 400)
        r_bad_cb = client.get("/oauth/google/callback?code=abc&state=tampered_state")
        self.assertEqual(r_bad_cb.status_code, 400)

        # 3. Valid Google OAuth completion creates verified user session, restores session, and unlocks /api/keys & /api/integrations/platforms
        from core.user_keys_vault import UserKeysVault
        reg_g = self.auth.register("gsignin@example.com", "StrongGooglePass123", "GoogleTester", save_os=False)
        with self.auth._get_connection() as conn:
            conn.cursor().execute("UPDATE users SET email_verified = 1 WHERE id = ?", (reg_g["user"]["id"],))
            conn.commit()
        reg_g["user"]["email_verified"] = 1
        fake_res = {"status": "success", "user": reg_g["user"], "token": reg_g["token"]}
        tmp_vault = UserKeysVault(
            vault_dir=os.path.join(self.tmp.name, "kvault"),
            key_file_path=os.path.join(self.tmp.name, ".ukey.key"),
        )
        with patch.object(app_mod, "auth_engine", self.auth), \
             patch.object(app_mod, "user_keys_vault", tmp_vault), \
             patch.object(self.auth, "verify_and_sync_firebase_user", return_value=fake_res):
            r_ok = client.post("/oauth/google/complete", json={"state": st, "idToken": "valid_fb_jwt_mock", "remember": True})
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.get_json()["user"]["email"], "gsignin@example.com")

            # Replay same state must fail (single-use state)
            r_replay = client.post("/oauth/google/complete", json={"state": st, "idToken": "valid_fb_jwt_mock"})
            self.assertEqual(r_replay.status_code, 400)

            # 4. Protected endpoints succeed with the authenticated session (not "Sign In Required")
            hdrs = {"Authorization": f"Bearer {reg_g['token']}"}
            r_plat = client.get("/api/integrations/platforms", headers=hdrs)
            self.assertEqual(r_plat.status_code, 200)
            self.assertEqual(r_plat.get_json()["status"], "success")
            r_put_gem = client.put("/api/keys/gemini", headers=hdrs, json={"api_key": "AIzaSyFlaskTestGemini123456"})
            self.assertEqual(r_put_gem.status_code, 200)
            self.assertEqual(r_put_gem.get_json()["providers"]["gemini"]["configured"], True)
            r_del_gem = client.delete("/api/keys/gemini", headers=hdrs)
            self.assertEqual(r_del_gem.status_code, 200)
            self.assertEqual(r_del_gem.get_json()["providers"]["gemini"]["configured"], False)

            # Logout invalidates token -> protected endpoints reject cleanly with 401
            self.auth.logout(reg_g["token"])
            r_after_logout = client.get("/api/keys", headers=hdrs)
            self.assertEqual(r_after_logout.status_code, 401)

        # 5. Cancellation marks state used and poll reports cancellation cleanly
        with patch("threading.Thread"):
            st2 = client.post("/oauth/google/start").get_json()["state"]
        r_can = client.post(f"/oauth/google/cancel?state={st2}")
        self.assertEqual(r_can.status_code, 200)
        r_poll = client.get(f"/oauth/google/poll?state={st2}")
        self.assertEqual(r_poll.status_code, 200)
        self.assertTrue(r_poll.get_json().get("cancelled"))

        # 6. Android Manifest, Java Loopback & WebView HTML fixes present
        _win_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        root = _win_root if os.path.isdir(os.path.join(_win_root, "android")) else os.path.dirname(_win_root)
        with open(os.path.join(root, "android", "app", "src", "main", "AndroidManifest.xml"), "r", encoding="utf-8") as f:
            manifest = f.read()
        self.assertIn('android:host="oauth2redirect"', manifest)
        self.assertIn('android:path="/oauth2redirect"', manifest)

        with open(os.path.join(root, "android", "app", "src", "main", "java", "com", "adeet", "ai", "WebAppInterface.java"), "r", encoding="utf-8") as f:
            java_src = f.read()
        self.assertIn("openSystemBrowserForGoogleAuth", java_src)
        self.assertIn("consumePendingLoopbackGoogleSuccess", java_src)
        self.assertIn("firebase.auth.Auth.Persistence.LOCAL", java_src)

        with open(os.path.join(root, "android", "app", "src", "main", "assets", "www", "index.html"), "r", encoding="utf-8") as f:
            android_html = f.read()
        self.assertIn("parsed.searchParams.get('loopback') === '1'", android_html)
        self.assertIn("saveKeyWithVault", android_html)
        self.assertIn("btnTestGemKey", android_html)
        self.assertIn("btnEyeOpenaiKey", android_html)

        with open(os.path.join(root, "android", "app", "src", "main", "assets", "www", "adeet_suite.js"), "r", encoding="utf-8") as f:
            suite_js = f.read()
        self.assertIn("Adeet AI Session Verified", suite_js)


if __name__ == "__main__":
    unittest.main()
