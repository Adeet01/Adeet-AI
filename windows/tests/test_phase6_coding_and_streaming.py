"""
Phase C Regression Suite: Coding Prompt Routing, Ollama Streaming & Edge TTS Circuit-Breaker.
"""

import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import main as app_mod
from core.voice_engine import VoiceEngine


class _FakeStreamResp:
    status_code = 200

    def __init__(self, lines):
        self._lines = lines

    def iter_lines(self, chunk_size=1, decode_unicode=True):
        assert chunk_size == 1, f"Expected unbuffered chunk_size=1, got {chunk_size}"
        for line in self._lines:
            yield line


class TestPhase6CodingAndStreaming(unittest.TestCase):
    def test_01_coding_and_prose_prompts_never_hijack_to_vscode(self):
        vsc = app_mod.universal_controller.registry.get_app("vscode")
        self.assertIsNotNone(vsc)
        self.assertNotIn("code", [a.lower() for a in (vsc.get("aliases") or [])])

        for prompt in (
            "Create a complete 2-file Python solution without placeholders: 1) math_utils.py and 2) test_math_utils.py. Provide complete code.",
            "Write five separate short sentences about Python, SQLite, Redis, SSDs, and RAM caching.",
            "Implement a JavaScript debouncer function with unit tests.",
        ):
            out = app_mod.command_engine.handle_natural_command(
                1,
                prompt,
                source="chat",
                mode="code",
                ai_generator_fn=lambda _p: {"reply": '{"steps":[{"app_id":"vscode","action":"open_app","args":{}}]}'},
            )
            self.assertFalse(out.get("handled"), f"Prompt unexpectedly hijacked by command engine: {prompt} -> {out}")

    def test_02_explicit_desktop_open_vscode_still_routes(self):
        steps = app_mod.universal_controller.router.decompose_natural_request(
            1,
            "open vs code",
            platform="windows",
        )
        self.assertTrue(steps)
        self.assertEqual(steps[0]["app_id"], "vscode")

    def test_03_ollama_streaming_emits_genuine_incremental_deltas(self):
        ndjson = [
            json.dumps({"message": {"content": "One "}, "done": False}),
            json.dumps({"message": {"content": "two "}, "done": False}),
            json.dumps({"message": {"content": "three "}, "done": False}),
            json.dumps({"message": {"content": "four."}, "done": True, "done_reason": "stop"}),
        ]
        user = {"user_id": 1, "email": "alice@example.com", "email_verified": 1, "role": "user"}
        with patch.object(
            app_mod.ai_engine,
            "get_ollama_status",
            return_value={
                "connected": True,
                "endpoint": "http://127.0.0.1:11434",
                "model_installed": True,
                "installed_names": ["qwen2.5-coder:3b"],
            },
        ), patch("core.ai_engine.requests.post", return_value=_FakeStreamResp(ndjson)):
            evs = list(
                app_mod.ai_engine.generate_response_stream(
                    "Count to four.",
                    current_user=user,
                    web_search_enabled=False,
                    user_key_config={"provider": "ollama", "model_ollama": "qwen2.5-coder:3b", "keys": {}},
                )
            )
        deltas = [e["text"] for e in evs if e.get("event") == "delta"]
        completes = [e for e in evs if e.get("event") == "complete"]
        self.assertEqual(deltas, ["One ", "two ", "three ", "four."])
        self.assertEqual(len(completes), 1)
        self.assertEqual(completes[0]["reply"], "One two three four.")

    def test_04_edge_tts_timeout_trips_cooldown_and_reports_sapi_fallback(self):
        ve = VoiceEngine.__new__(VoiceEngine)
        ve.voice_type = "neural_free"
        ve.neural_voice = "en-US-ChristopherNeural"
        ve.speech_rate = 1.0
        ve.speech_volume = 1.0
        ve.elevenlabs_key = ""
        ve._edge_cooldown_until = 0.0
        ve._edge_last_err = ""
        ve._audio_cache = {}
        ve._audio_cache_lock = __import__("threading").Lock()
        ve._audio_cache_max = 16
        ve.resolve_voice_candidates = lambda text, base_voice=None, lang_hint=None, lock_voice=False: ("en", ["en-US-ChristopherNeural"])
        ve._clean_for_speech = lambda t: str(t or "").strip()
        ve._format_edge_rate = lambda rate=None, default_pct=0: "+0%"
        ve._cache_get_audio = lambda k: None
        ve._cache_put_audio = lambda k, v: None

        edge_attempts = {"count": 0}

        def fake_edge(*args, **kwargs):
            edge_attempts["count"] += 1
            raise TimeoutError("edge websocket timeout")

        ve._run_edge_coro = fake_edge
        ve._synthesize_sapi_wav = lambda text, rate=None: b"RIFF" + b"\x00" * 300

        r1 = ve.synthesize_detailed("First sentence.")
        r2 = ve.synthesize_detailed("Second sentence.")

        self.assertEqual(edge_attempts["count"], 1, "Cooldown must skip repeated Edge timeouts on subsequent chunks")
        self.assertEqual(r1["engine"], "windows_sapi")
        self.assertTrue(r1["fallback_used"])
        self.assertIn("TimeoutError", r1["fallback_reason"])
        self.assertEqual(r2["engine"], "windows_sapi")
        self.assertTrue(r2["fallback_used"])
        self.assertIn("neural_cooldown", r2["fallback_reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
