import os
import sys
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.desktop_pointer import (
    _resolve_agent_svg_path,
    desktop_control_service,
)
from core.dots.models import DEFAULT_PRIVACY_PREFS


class TestPhase1BarAndPhase4Cursor(unittest.TestCase):
    def test_01_supplied_assets_and_src_agent_exist(self):
        for fn in ("adeet-cursor.svg", "adeet-cursor-with-tag.svg", "adeet-cursor-states.svg"):
            p = _resolve_agent_svg_path(fn)
            self.assertIsNotNone(p, f"Missing staged asset: {fn}")
            self.assertTrue(os.path.isfile(p))
        for js_fn in ("cursor.js", "overlay.js", "voice.js", "voiceState.js"):
            jp = os.path.join(PROJECT_ROOT, "src", "agent", js_fn)
            self.assertTrue(os.path.isfile(jp), f"Missing /src/agent/{js_fn}")

    def test_02_privacy_defaults_show_ai_cursor_and_no_auto_capture(self):
        self.assertIn("show_ai_cursor", DEFAULT_PRIVACY_PREFS)
        self.assertTrue(DEFAULT_PRIVACY_PREFS["show_ai_cursor"])
        self.assertFalse(DEFAULT_PRIVACY_PREFS["screen_capture_enabled"])
        self.assertEqual(DEFAULT_PRIVACY_PREFS.get("bar_theme"), "system")

    def test_03_cursor_states_and_hotspot_metadata(self):
        desktop_control_service.set_enabled(True)
        desktop_control_service.set_cursor_visible(True)
        for st, expected_asset in (
            ("idle", "adeet-cursor.svg"),
            ("thinking", "adeet-cursor.svg"),
            ("clicking", "adeet-cursor.svg"),
            ("drawing", "adeet-cursor.svg"),
            ("working", "adeet-cursor-with-tag.svg"),
        ):
            snap = desktop_control_service.set_cursor_visual_state(st, label="Test")
            self.assertEqual(snap["cursor_visual_state"], st)
            self.assertEqual(snap["asset"], expected_asset)
            self.assertEqual(snap["hotspot"], {"x": 5, "y": 3, "viewBox": "0 0 32 32"})
            self.assertTrue(snap["overlay_visible"])

        # Toggle Show AI cursor off -> cursor hidden cleanly
        off_snap = desktop_control_service.set_cursor_visible(False)
        self.assertFalse(off_snap["cursor_visible"])
        self.assertFalse(off_snap["overlay_visible"])
        desktop_control_service.set_cursor_visible(True)

    def test_04_smooth_move_and_overlay_draw_clear(self):
        desktop_control_service.set_enabled(True)
        desktop_control_service.set_cursor_visible(True)
        mv = desktop_control_service.move_cursor_smooth(420, 310, state="working", label="Adeet", duration_ms=680)
        self.assertEqual(mv["cursor_visual_state"], "working")
        self.assertEqual(mv["x"], 420)
        self.assertEqual(mv["y"], 310)

        drw = desktop_control_service.overlay_draw({"kind": "pen_trail", "points": [[100, 100], [220, 180], [340, 160]]})
        self.assertEqual(drw["cursor_visual_state"], "drawing")
        self.assertEqual(drw["x"], 340)
        self.assertEqual(drw["y"], 160)

        clr = desktop_control_service.overlay_clear()
        self.assertEqual(clr["cursor_visual_state"], "idle")
        self.assertIsNone(clr["highlight_rect"])

    def test_05_qt_svg_render_and_negative_monitor_mapping(self):
        from PyQt6.QtGui import QGuiApplication
        from PyQt6.QtSvg import QSvgRenderer
        app = QGuiApplication.instance() or QGuiApplication([])
        for fn, exp_w in (("adeet-cursor.svg", 64), ("adeet-cursor-with-tag.svg", 190)):
            r = QSvgRenderer(_resolve_agent_svg_path(fn))
            self.assertTrue(r.isValid())
            self.assertEqual(r.defaultSize().width(), exp_w)
            self.assertEqual(r.defaultSize().height(), 64)
            self.assertEqual(r.viewBoxF().x(), 0.0)
            self.assertEqual(r.viewBoxF().y(), 0.0)
            self.assertEqual(r.viewBoxF().height(), 32.0)

        # Hotspot offset check inside _PointerOverlayWidget: (PAD_X + 10, PAD_Y + 6) == (58, 54)
        from core.desktop_pointer import _physical_to_qt_logical
        lx, ly, dpr = _physical_to_qt_logical(-1200, -300, QGuiApplication)
        self.assertIsInstance(lx, int)
        self.assertIsInstance(ly, int)
        self.assertGreaterEqual(dpr, 1.0)

    def test_06_flask_bar_and_ipc_routes_fail_closed(self):
        from unittest.mock import patch
        import main as adeet_main
        client = adeet_main.app.test_client()
        # Public /adeet-bar and allowlisted /src/agent files load; unauthorized agent paths 404
        r_bar = client.get("/adeet-bar")
        self.assertEqual(r_bar.status_code, 200)
        html = r_bar.get_data(as_text=True)
        self.assertIn('class="mark"', html)
        self.assertIn("Ask Adeet…", html)
        self.assertIn("handleRequest", html)
        self.assertEqual(client.get("/src/agent/cursor.js").status_code, 200)
        self.assertEqual(client.get("/src/agent/overlay.js").status_code, 200)
        self.assertEqual(client.get("/src/agent/voice.js").status_code, 200)
        self.assertEqual(client.get("/src/agent/voiceState.js").status_code, 200)
        self.assertEqual(client.get("/src/agent/secret.txt").status_code, 404)

        # Remote/unauthenticated callers must be rejected cleanly on state-changing IPC endpoints
        remote_env = {"REMOTE_ADDR": "203.0.113.10"}
        self.assertEqual(client.post("/api/overlay/draw", json={"kind": "cursor_only"}, environ_base=remote_env).status_code, 401)
        self.assertEqual(client.post("/api/overlay/clear", json={}, environ_base=remote_env).status_code, 401)
        self.assertEqual(client.post("/api/agent/cursor-state", json={"state": "thinking"}, environ_base=remote_env).status_code, 401)
        self.assertEqual(client.post("/api/agent/cursor-move", json={"x": 200, "y": 200}, environ_base=remote_env).status_code, 401)

        # Verified caller validates payload & drives Phase 4 cursor/overlay
        with patch.object(adeet_main, "get_current_user", return_value={"user_id": 999999, "email": "test@local", "email_verified": 1, "role": "user"}):
            with patch.object(adeet_main.dots_manager, "update_privacy_prefs", return_value={}):
                bad_mv = client.post("/api/agent/cursor-move", json={})
                self.assertEqual(bad_mv.status_code, 400)
                ok_mv = client.post("/api/agent/cursor-move", json={"x": 300, "y": 240, "state": "clicking", "duration_ms": 680})
                self.assertEqual(ok_mv.status_code, 200)
                self.assertEqual(ok_mv.get_json()["desktop_control"]["cursor_visual_state"], "clicking")
                ok_clr = client.post("/api/overlay/clear", json={})
                self.assertEqual(ok_clr.status_code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
