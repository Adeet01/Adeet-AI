import os
import sys
import unittest
from unittest.mock import patch

import numpy as np

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.dots.models import DEFAULT_PRIVACY_PREFS
from core.computer_use import AdeetComputerUseEngine
from core.computer_use.control_bar import _ALLOWED_BRIDGE_CHANNELS
from core.voice_handsfree import HandsFreeVoiceService, WAKE_WORD_RE


class TestPhase7HandsFreeVoice(unittest.TestCase):
    def test_01_defaults_and_ipc_channel_allowlist(self):
        self.assertEqual(DEFAULT_PRIVACY_PREFS["voice_listening_mode"], "tap")
        self.assertTrue(DEFAULT_PRIVACY_PREFS["voice_auto_run"])
        self.assertEqual(DEFAULT_PRIVACY_PREFS["voice_silence_delay_ms"], 900)
        self.assertEqual(DEFAULT_PRIVACY_PREFS["voice_followup_sec"], 8)
        self.assertFalse(DEFAULT_PRIVACY_PREFS["voice_wake_word"])
        self.assertFalse(DEFAULT_PRIVACY_PREFS["voice_speak_replies"])

        for ch in ("voice:start", "voice:stop", "voice:transcript", "voice:level", "voice:state"):
            self.assertIn(ch, _ALLOWED_BRIDGE_CHANNELS)

    def test_02_silero_vad_and_wake_word_regex(self):
        svc = HandsFreeVoiceService()
        vad_model = svc._ensure_vad()
        self.assertIsNotNone(vad_model)
        silence = np.zeros(512, dtype=np.float32)
        prob = svc._speech_prob(silence, vad_model)
        self.assertLess(prob, 0.3)

        self.assertIsNotNone(WAKE_WORD_RE.search("Hey Adeet, show numbers"))
        self.assertIsNone(WAKE_WORD_RE.search("open calculator please"))

    def test_03_consequential_voice_commands_always_require_confirmation(self):
        class FakeDots:
            def get_privacy_prefs(self, _uid):
                return dict(DEFAULT_PRIVACY_PREFS, desktop_control_enabled=True)

        cu = AdeetComputerUseEngine(dots_manager=FakeDots())
        for phrase in ("buy this", "send message to Alex", "delete everything", "pay now", "move that file", "record audio"):
            res = cu.execute_command(1, phrase, source="voice", confirmed=False)
            self.assertTrue(res.get("requires_confirmation"), f"Missing confirmation gate for: {phrase}")
            self.assertEqual(res.get("status"), "requires_confirmation")

        # Draw / Clear drawings / Pause / Resume execute directly
        draw_res = cu.execute_command(1, "draw mode", source="voice")
        self.assertEqual(draw_res.get("action"), "draw_mode")
        clr_res = cu.execute_command(1, "clear drawings", source="voice")
        self.assertEqual(clr_res.get("action"), "clear_drawings")
        pause_res = cu.execute_command(1, "pause", source="voice")
        self.assertEqual(pause_res.get("status"), "paused")
        res_res = cu.execute_command(1, "resume", source="voice")
        self.assertEqual(res_res.get("action"), "resume")

    def test_04_flask_handsfree_routes_and_bar_v4_markup(self):
        import main as adeet_main
        client = adeet_main.app.test_client()

        remote_env = {"REMOTE_ADDR": "203.0.113.10"}
        self.assertEqual(client.post("/api/voice/handsfree/start", json={}, environ_base=remote_env).status_code, 401)
        self.assertEqual(client.post("/api/voice/handsfree/stop", json={}, environ_base=remote_env).status_code, 401)
        self.assertEqual(client.get("/api/voice/handsfree/events", environ_base=remote_env).status_code, 401)
        self.assertEqual(client.get("/api/voice/handsfree/status", environ_base=remote_env).status_code, 401)

        html = client.get("/adeet-bar").get_data(as_text=True)
        self.assertIn('id="bar" class="compact"', html)
        self.assertNotIn("btnRun", html)
        self.assertIn("Sends voice and screen to Google", html)

        with patch.object(adeet_main, "get_current_user", return_value={"user_id": 999999, "email": "test@local", "email_verified": 1, "role": "user"}):
            st = client.get("/api/voice/handsfree/status")
            self.assertEqual(st.status_code, 200)
            self.assertEqual(st.get_json()["status"], "success")
            ev = client.get("/api/voice/handsfree/events?since=0")
            self.assertEqual(ev.status_code, 200)
            # Barge-in stop via voice command returns stopped cleanly
            stp = client.post("/api/voice/command", json={"text": "stop"})
            self.assertEqual(stp.status_code, 200)
            self.assertEqual(stp.get_json()["status"], "stopped")


if __name__ == "__main__":
    unittest.main(verbosity=2)
