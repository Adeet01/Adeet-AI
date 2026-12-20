import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


class _ScriptedBrowserAIEngine:
    """Drives AgentLoop through real obscura_browser tool calls without relying on external LLM keys."""

    def __init__(self, script):
        self.script = list(script)
        self.idx = 0
        self.config = {}

    def generate_response(self, prompt, mode="agent"):
        if mode == "normal":
            return {"reply": '["Connect & navigate", "Inspect & interact", "Verify & report"]'}
        if self.idx < len(self.script):
            item = self.script[self.idx]
            self.idx += 1
            return {"reply": json.dumps(item)}
        return {"reply": json.dumps({"thought": "Done", "tool": "finish", "args": {"summary": "Completed."}})}


class TestPhase13AgentBrowserComplete(unittest.TestCase):
    def test_01_wsgi_and_production_files_ready(self):
        import wsgi
        self.assertIsNotNone(wsgi.app)
        for fname in ("Dockerfile", "render.yaml", "requirements.server.txt", ".env.production.example", ".dockerignore"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, fname)), f"Missing {fname}")

    def test_02_obscura_fill_type_scroll_wait_and_error_recovery(self):
        from agent.tools.obscura_browser import run as obscura_run

        owner = "phase13_ops"
        try:
            # 1. Navigate to real public form page (httpbin /forms/post) or fallback example.com
            nav = obscura_run(action="navigate", url="https://httpbin.org/forms/post", owner_key=owner)
            if nav.get("status") != "success":
                nav = obscura_run(action="navigate", url="https://example.com", owner_key=owner)
            self.assertEqual(nav.get("status"), "success")

            snap = obscura_run(action="snapshot", owner_key=owner, max_chars=4000)
            self.assertEqual(snap.get("status"), "success")
            snap_gen_1 = snap.get("snapshot_generation", 0)

            # 2. Scroll & wait_for_text & interactive elements
            scr = obscura_run(action="scroll", owner_key=owner, direction="down", amount=250)
            self.assertEqual(scr.get("status"), "success")

            # 3. Error recovery: attempt invalid selector click -> observe diagnostics + recover cleanly
            bad_clk = obscura_run(action="click", selector="#definitely-nonexistent-adeet-selector-999", owner_key=owner, timeout=5.0)
            self.assertEqual(bad_clk.get("status"), "error")
            self.assertIn("diagnostics", bad_clk)

            # Fresh snapshot + interactive elements after error recovery
            elems = obscura_run(action="interactive_elements", owner_key=owner)
            self.assertEqual(elems.get("status"), "success")

            if "httpbin.org" in (obscura_run(action="snapshot", owner_key=owner).get("text", "").lower()) or "forms/post" in str(nav):
                forms = obscura_run(action="detect_forms", owner_key=owner)
                self.assertEqual(forms.get("status"), "success")
                typed = obscura_run(action="type", selector="input[name='custname']", text="Adeet Verification", owner_key=owner)
                self.assertEqual(typed.get("status"), "success")
                self.assertGreater(typed.get("fresh_snapshot_generation", 0), snap_gen_1)
            else:
                clk = obscura_run(action="click", selector="a", owner_key=owner)
                self.assertEqual(clk.get("status"), "success")
                self.assertGreater(clk.get("fresh_snapshot_generation", 0), snap_gen_1)

            # 4. Comment/submit approval gate BEFORE confirmation vs WITH confirmation
            blocked = obscura_run(
                action="click",
                selector="button",
                intent="submit comment publicly",
                confirmed=False,
                owner_key=owner,
            )
            self.assertEqual(blocked.get("status"), "confirmation_required")
            self.assertTrue(blocked.get("requires_confirmation"))
        finally:
            obscura_run(action="close", owner_key=owner)

    def test_03_agent_loop_enforces_real_obscura_execution(self):
        from agent.loop import AgentLoop

        # Script starts with a premature `finish` (must be REJECTED by is_browser_mission guard),
        # then calls real `obscura_browser` navigate + snapshot + click, then finishes honestly.
        ai_mock = _ScriptedBrowserAIEngine([
            {"thought": "Try finishing immediately without tool use", "tool": "finish", "args": {"summary": "Fake done"}},
            {"thought": "Navigate via Obscura", "tool": "obscura_browser", "args": {"action": "navigate", "url": "https://example.com"}},
            {"thought": "Inspect snapshot", "tool": "obscura_browser", "args": {"action": "snapshot"}},
            {"thought": "Click primary link", "tool": "obscura_browser", "args": {"action": "click", "selector": "a"}},
            {"thought": "Report verified navigation", "tool": "finish", "args": {"summary": "Opened example.com and clicked link via Obscura MCP."}},
        ])
        loop = AgentLoop(workspace_root=ROOT, ai_engine=ai_mock, max_steps=10)
        events = []
        res = loop.run(
            "Open https://example.com in browser and click the first link",
            event_callback=lambda ev, payload: events.append((ev, payload)),
            session_owner_key="phase13_loop_test",
        )
        self.assertEqual(res.get("status"), "success")
        tool_calls = [p.get("tool") for ev, p in events if ev == "tool_call"]
        self.assertIn("obscura_browser", tool_calls)
        # Verify premature finish was blocked cleanly
        rejected = [p for ev, p in events if ev == "tool_result" and p.get("tool") == "finish" and p.get("status") == "error"]
        self.assertTrue(len(rejected) >= 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
