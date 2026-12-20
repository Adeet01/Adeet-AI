import os
import tempfile
import unittest
from pathlib import Path

from core.video_studio import VideoStudioEngine, resolve_ffmpeg_binaries


class TestPhase6VideoStudio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.studio = VideoStudioEngine(output_dir=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ffmpeg_command_builder_and_srt_generation_and_ai_suggestions(self):
        caps = self.studio.get_capabilities()
        self.assertIn("9:16", caps["aspect_ratios"])
        self.assertIn("1080p", caps["quality_presets"])

        srt_res = self.studio.generate_srt_subtitles(
            [
                {"start": 0.0, "end": 2.5, "text": "Welcome to Adeet AI Studio"},
                {"start": 2.5, "end": 5.0, "text": "Trim, add text, and publish cleanly."},
            ],
            user_id=7,
        )
        self.assertEqual(srt_res["status"], "success")
        self.assertEqual(srt_res["cue_count"], 2)
        srt_text = Path(srt_res["srt_path"]).read_text(encoding="utf-8")
        self.assertIn("00:00:00,000 --> 00:00:02,500", srt_text)

        dummy_in = str(Path(self.tmp.name, "in.mp4"))
        Path(dummy_in).write_bytes(b"FAKE")
        cmd = self.studio.build_ffmpeg_command(
            "ffmpeg",
            dummy_in,
            str(Path(self.tmp.name, "out.mp4")),
            {
                "trim_start": 1.5,
                "trim_end": 12.0,
                "rotate_deg": 90,
                "aspect_ratio": "9:16",
                "quality": "1080p",
                "brightness": 0.1,
                "contrast": 1.2,
                "effects": ["fade", "vignette"],
                "text_overlay": "Adeet AI",
                "subtitles_srt_path": srt_res["srt_path"],
                "volume": 1.25,
            },
        )
        joined = " ".join(cmd)
        self.assertIn("-ss 1.5", joined)
        self.assertIn("-t 10.5", joined)
        self.assertIn("transpose=1", joined)
        self.assertIn("scale=1080:1920", joined)
        self.assertIn("eq=brightness=0.10:contrast=1.20", joined)
        self.assertIn("drawtext=", joined)
        self.assertIn("volume=1.25", joined)

        ai_res = self.studio.ai_analyze_and_suggest(video_path=dummy_in, topic_or_transcript="Python Coding Tutorial")
        self.assertEqual(ai_res["status"], "success")
        self.assertGreaterEqual(len(ai_res["suggested_highlights"]), 1)
        self.assertGreaterEqual(len(ai_res["suggested_titles"]), 1)

        # Missing ffmpeg reports honest capability status without fake export
        bins = resolve_ffmpeg_binaries()
        if not bins["ffmpeg"]:
            job = self.studio.start_export_job(7, {"input_path": dummy_in})
            self.assertEqual(job["status"], "error")
            self.assertEqual(job["code"], "FFMPEG_NOT_INSTALLED")


if __name__ == "__main__":
    unittest.main()
