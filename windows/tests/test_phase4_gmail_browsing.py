import gc
import os
import tempfile
import unittest
from unittest.mock import MagicMock

from core.auth_engine import AuthEngine
from core.social_oauth import SocialOAuthManager, TokenVault
from core.gmail_engine import GmailEngine
from core.live_browser import LiveWebBrowserService, is_public_browsable_url, analyze_publication_freshness
from core.web_scraper import WebScraperEngine


class TestPhase4GmailAndLiveBrowsing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_p4.db")
        self.auth = AuthEngine(db_path=self.db_path)
        self.vault = TokenVault(key_file_path=os.path.join(self.tmp.name, ".vk"))
        self.oauth = SocialOAuthManager(self.auth, vault=self.vault)
        self.gmail = GmailEngine(self.oauth)

    def tearDown(self):
        self.gmail = None
        self.oauth = None
        self.auth = None
        gc.collect()
        try:
            self.tmp.cleanup()
        except PermissionError:
            pass

    def test_gmail_send_requires_explicit_confirmation_and_user_isolation(self):
        u1 = self.auth.register("g1@example.com", "Pass12345", "G1", save_os=False)["user"]["id"]
        u2 = self.auth.register("g2@example.com", "Pass12345", "G2", save_os=False)["user"]["id"]

        acc = self.oauth.store_oauth_account(
            u1, "gmail", {"access_token": "fake_tok", "expires_in": 3600},
            profile_override={"external_account_id": "g1", "account_label": "g1@gmail.com"},
        )["account"]

        # Unconfirmed send must stop at confirmation gate
        res = self.gmail.send_message(u1, to="friend@example.com", subject="Hi", body="Test body", confirmed=False, account_id=acc["id"])
        self.assertEqual(res["status"], "confirmation_required")
        self.assertTrue(res["requires_confirmation"])
        self.assertEqual(res["preview"]["from_account"], "g1@gmail.com")

        # User 2 cannot access User 1's Gmail account
        denied = self.gmail.list_messages(u2, account_id=acc["id"])
        self.assertEqual(denied["status"], "error")

    def test_ssrf_guard_freshness_date_extraction_and_stop(self):
        self.assertFalse(is_public_browsable_url("http://127.0.0.1:5000/secret"))
        self.assertFalse(is_public_browsable_url("http://169.254.169.254/latest/meta-data"))
        self.assertFalse(is_public_browsable_url("file:///C:/Windows/System32"))
        self.assertTrue(is_public_browsable_url("https://example.com/news"))

        old_info = analyze_publication_freshness("2020-01-15T10:00:00Z")
        self.assertTrue(old_info["is_outdated"])
        self.assertEqual(old_info["freshness"], "outdated")

        scraper = WebScraperEngine()
        parsed = scraper._parse_html_content(
            "<html><head><title>Article</title><meta property='article:published_time' content='2020-02-10T00:00:00Z'></head><body><h1>Main</h1><p>Hello world content.</p></body></html>",
            "https://example.com/article",
        )
        self.assertEqual(parsed["status"], "success")
        self.assertEqual(parsed["published_at"], "2020-02-10T00:00:00Z")

        # Stop browsing cancels cleanly
        fake_search = MagicMock()
        fake_search.search.return_value = [{"title": "Example", "url": "https://example.com/a", "source": "example.com"}]
        browser = LiveWebBrowserService(search_engine=fake_search, scraper=scraper)
        sid = browser.create_session(query="test")
        stop_res = browser.stop_session(sid)
        self.assertEqual(stop_res["status"], "success")
        out = browser.browse(query="test", session_id=sid)
        self.assertEqual(out["status"], "stopped")


if __name__ == "__main__":
    unittest.main()
