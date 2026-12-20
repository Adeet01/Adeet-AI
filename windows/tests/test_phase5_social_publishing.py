import gc
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from core.auth_engine import AuthEngine
from core.social_oauth import SocialOAuthManager, TokenVault
from core.youtube_oauth_publisher import YouTubeOAuthPublisher
from core.instagram_engine import InstagramEngine
from core.reddit_engine import RedditEngine
from core.publishing_center import CrossPlatformPublishingCenter


class TestPhase5SocialPublishing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_p5.db")
        self.auth = AuthEngine(db_path=self.db_path)
        self.vault = TokenVault(key_file_path=os.path.join(self.tmp.name, ".vk"))
        self.oauth = SocialOAuthManager(self.auth, vault=self.vault)
        self.yt = YouTubeOAuthPublisher(self.oauth)
        self.ig = InstagramEngine(self.oauth)
        self.rd = RedditEngine(self.oauth)
        self.pub = CrossPlatformPublishingCenter(self.auth, self.yt, self.ig, self.rd)

    def tearDown(self):
        self.pub = None
        self.rd = None
        self.ig = None
        self.yt = None
        self.oauth = None
        self.auth = None
        gc.collect()
        try:
            self.tmp.cleanup()
        except PermissionError:
            pass

    def test_youtube_preview_confirmation_and_instagram_eligibility_and_reddit_gate(self):
        u1 = self.auth.register("creator1@example.com", "Pass12345", "AlexTester", save_os=False)["user"]["id"]

        # Dummy video file
        vid = Path(self.tmp.name, "clip.mp4")
        vid.write_bytes(b"FAKE_MP4_HEADER")

        # Connect YouTube + Personal Instagram + Reddit
        self.oauth.store_oauth_account(
            u1, "youtube", {"access_token": "yt_tok", "expires_in": 3600},
            profile_override={"external_account_id": "ch1", "account_label": "Adeet Channel"},
        )
        self.oauth.store_oauth_account(
            u1, "instagram", {"access_token": "ig_tok", "expires_in": 3600},
            profile_override={"external_account_id": "ig_pers", "account_label": "@pers", "account_type": "PERSONAL"},
        )
        self.oauth.store_oauth_account(
            u1, "reddit", {"access_token": "rd_tok", "expires_in": 3600},
            profile_override={"external_account_id": "rd1", "account_label": "u/testuser"},
        )

        # YouTube upload requires explicit confirmation first
        yt_prev = self.yt.upload_video(u1, str(vid), "My Coding Tip", is_short=True, confirmed=False)
        self.assertEqual(yt_prev["status"], "confirmation_required")
        self.assertTrue(yt_prev["preview"]["is_short"])

        # Personal Instagram must explain official Professional requirement cleanly
        ig_res = self.ig.publish_media(u1, "https://example.com/photo.jpg", caption="hi", confirmed=True)
        self.assertEqual(ig_res["status"], "error")
        self.assertIn("Professional", ig_res["message"])

        # Reddit post requires explicit confirmation
        rd_prev = self.rd.submit_post(u1, "python", "New Tool", text="Hello", confirmed=False)
        self.assertEqual(rd_prev["status"], "confirmation_required")
        self.assertIn("subreddit rules", rd_prev["preview"]["policy_notice"].lower())

    def test_cross_platform_adaptation_separate_confirmations_and_idempotency(self):
        u1 = self.auth.register("p1@example.com", "Pass12345", "Pub1", save_os=False)["user"]["id"]
        u2 = self.auth.register("p2@example.com", "Pass12345", "Pub2", save_os=False)["user"]["id"]

        vid = Path(self.tmp.name, "short.mp4")
        vid.write_bytes(b"MP4")

        draft_res = self.pub.save_draft(
            user_id=u1,
            title="Build AI Agents Fast",
            base_caption="Learn how Adeet AI builds reliable agents.",
            media_path=str(vid),
            media_url="https://example.com/short.mp4",
            target_platforms=["youtube", "instagram", "reddit"],
            tags=["AI", "Coding", "Shorts"],
            subreddit="LocalLLaMA",
            is_short=True,
        )
        self.assertEqual(draft_res["status"], "success")
        did = draft_res["draft_id"]

        # Platform adaptation produces separate constrained payloads
        adapted = draft_res["adapted_payloads"]
        self.assertIn("#Shorts", adapted["youtube"]["title"])
        self.assertEqual(adapted["instagram"]["media_kind"], "REELS")
        self.assertEqual(adapted["reddit"]["subreddit"], "LocalLLaMA")

        # User 2 cannot edit or publish User 1's draft
        denied_pub = self.pub.publish_platform(u2, did, "youtube", confirmed=True)
        self.assertEqual(denied_pub["status"], "error")

        # Unconfirmed YouTube publish returns confirmation gate cleanly
        conf_req = self.pub.publish_platform(u1, did, "youtube", confirmed=False)
        self.assertEqual(conf_req["status"], "confirmation_required")

        # Mock YouTube upload success + verify idempotency prevents duplicate publish
        self.yt.upload_video = MagicMock(return_value={"status": "success", "video_id": "YT_VID_999", "url": "https://youtube.com/watch?v=YT_VID_999"})
        pub1 = self.pub.publish_platform(u1, did, "youtube", confirmed=True)
        self.assertEqual(pub1["status"], "success")
        pub2 = self.pub.publish_platform(u1, did, "youtube", confirmed=True)
        self.assertTrue(pub2.get("idempotent_replay"))
        self.assertEqual(self.yt.upload_video.call_count, 1)


if __name__ == "__main__":
    unittest.main()
