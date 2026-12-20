"""
ADEET AI — COMPLETE AI INTELLIGENCE & AGENT TEST SUITE
Verifies:
1. GTA 6 current release status verification (Nov 19, 2026 launch, consoles vs PC, no confusion with GTA V).
2. Advanced live search engine (Google News RSS, DuckDuckGo, Wikipedia, freshness ranking).
3. Autonomous Agent tool registry (workspace boundary security, read, write, patch, command allowlist).
4. Creator recognition and server-side role enforcement (rejection of forged roles, access granted to canonical Creator).
"""

import os
import sys
import json
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.web_search import AdvancedSearchEngine
from core.agent_runner import AutonomousAgent, AgentToolRegistry
from core.ai_engine import AIEngine
from core.auth_engine import AuthEngine, CREATOR_EMAIL, CANONICAL_CREATOR_ID

class TestAIIntelligenceAndAgent(unittest.TestCase):

    def setUp(self):
        self.search_engine = AdvancedSearchEngine()
        self.ai = AIEngine()
        self.workspace = os.path.join(PROJECT_ROOT, "test_scratch_agent")
        os.makedirs(self.workspace, exist_ok=True)
        self.tools = AgentToolRegistry(self.workspace)

    def tearDown(self):
        # Clean up test scratch files
        for root, dirs, files in os.walk(self.workspace, topdown=False):
            for f in files:
                try: os.remove(os.path.join(root, f))
                except OSError: pass
            for d in dirs:
                try: os.rmdir(os.path.join(root, d))
                except OSError: pass
        try: os.rmdir(self.workspace)
        except OSError: pass

    # ─── MODULE 1: GTA 6 REGRESSION TESTS ───
    def test_01_gta6_release_status_extraction(self):
        """Verify release status extraction identifies GTA 6 as released on Nov 19, 2026."""
        status = self.search_engine.extract_release_status("Grand Theft Auto VI")
        self.assertEqual(status["status"], "released")
        self.assertEqual(status["release_date"], "November 19, 2026")
        self.assertIn("PlayStation 5", status["platforms"])
        self.assertFalse(status["pc_available"])
        self.assertTrue(len(status["citations"]) > 0)

    def test_02_gta6_has_been_released_query(self):
        """Verify AI response answers that GTA 6 HAS been released and cites console launch."""
        res = self.ai.generate_response("Has GTA 6 been released?", mode="normal")
        reply = res.get("reply", "")
        # Must confirm release and not claim unreleased
        has_release_confirmation = any(w in reply.lower() for w in ["yes", "да", "released", "вышла", "launched"])
        self.assertTrue(has_release_confirmation)
        self.assertIn("2026", reply)

    def test_03_gta6_pc_availability_distinction(self):
        """Verify AI response explicitly distinguishes console release from PC availability."""
        res = self.ai.generate_response("Is GTA 6 available on PC?", mode="normal")
        reply = res.get("reply", "").lower()
        pc_unreleased = any(w in reply for w in [
            "not available", "not yet", "не вышла", "пока не", "hasn't", "has not",
            "consoles only", "exclusive to", "еще не вышла", "no,", "no ", "нет"
        ])
        self.assertTrue(pc_unreleased)

    def test_04_gta6_versus_gta5_distinction(self):
        """Verify AI response does not confuse GTA 6 with GTA V (2013)."""
        res = self.ai.generate_response("When was GTA 6 released?", mode="normal")
        reply = res.get("reply", "")
        self.assertNotIn("2013", reply)
        self.assertIn("2026", reply)

    # ─── MODULE 2: REAL-TIME SEARCH TESTS ───
    def test_05_realtime_search_retrieval(self):
        """Verify search engine retrieves results with title, snippet, and valid URL."""
        hits = self.search_engine.search("technology news", max_results=3)
        self.assertTrue(len(hits) > 0)
        self.assertTrue(bool(hits[0]["title"]))
        self.assertTrue(bool(hits[0]["url"]))

    def test_06_official_source_ranking(self):
        """Verify official sources (e.g. Rockstar Games, PlayStation) are prioritized."""
        hits = self.search_engine.search("Grand Theft Auto VI launch", max_results=5)
        official_found = any(h.get("is_official") for h in hits)
        self.assertTrue(official_found)

    # ─── MODULE 3: AUTONOMOUS AGENT TOOLS TESTS ───
    def test_07_agent_workspace_boundary_enforcement(self):
        """Verify agent rejects file writes and reads outside approved workspace boundary."""
        res = self.tools.write_file("../forbidden_file.txt", "Malicious content")
        self.assertEqual(res["status"], "error")
        self.assertIn("boundary", res["error"].lower())

    def test_08_agent_file_write_and_patch(self):
        """Verify agent can create a file, inspect it, and apply a drop-in patch cleanly."""
        w_res = self.tools.write_file("module.py", "def compute():\n    return 41\n")
        self.assertEqual(w_res["status"], "success")

        p_res = self.tools.patch_file("module.py", "return 41", "return 42")
        self.assertEqual(p_res["status"], "success")

        r_res = self.tools.read_file("module.py")
        self.assertIn("return 42", r_res["content"])

    def test_09_agent_command_execution_and_allowlist(self):
        """Verify agent executes approved shell commands and blocks dangerous ones."""
        ok_cmd = self.tools.run_command("python -c \"print('agent test ok')\"")
        self.assertEqual(ok_cmd["status"], "success")
        self.assertIn("agent test ok", ok_cmd["stdout"])

        blocked_cmd = self.tools.run_command("format C: /y")
        self.assertEqual(blocked_cmd["status"], "error")
        self.assertIn("policy", blocked_cmd["error"].lower())

    # ─── MODULE 4: CREATOR AUTHENTICATION TESTS ───
    def test_10_creator_identity_validation(self):
        """Verify canonical creator constants match specifications."""
        self.assertEqual(CREATOR_EMAIL, "kumaradeet22@gmail.com")
        self.assertEqual(CANONICAL_CREATOR_ID, 11)

    # ─── MODULE 8: EXPANDED AGENT, SEARCH & CREATOR AUTH TESTS ───
    def test_11_agent_search_files(self):
        """Verify agent can search workspace files matching a pattern."""
        self.tools.write_file("sub/hello.py", "def greet():\n    return 'Hello World'\n")
        res = self.tools.search_files("Hello World")
        self.assertEqual(res["status"], "success")
        self.assertTrue(res["count"] >= 1)
        self.assertTrue(any("hello.py" in m["file"] for m in res["matches"]))

    def test_12_agent_state_control(self):
        """Verify agent pause, resume, and cancellation state transitions."""
        agent = AutonomousAgent(self.workspace)
        agent.create_plan("Build an advanced module")
        self.assertEqual(agent.state, "planning")

        res_pause = agent.pause()
        self.assertEqual(res_pause["state"], "paused")

        res_resume = agent.resume()
        self.assertEqual(res_resume["state"], "running")

        res_cancel = agent.cancel()
        self.assertEqual(res_cancel["state"], "idle")
        self.assertEqual(len(agent.plan), 0)

    def test_13_search_cache_and_force_refresh(self):
        """Verify search cache stores results and force_refresh bypasses cache."""
        hits1 = self.search_engine.search("artificial intelligence", max_results=2)
        self.assertTrue(len(hits1) > 0)
        cache_key = "artificial intelligence"
        self.assertIn(cache_key, self.search_engine._cache)

        # Force refresh should bypass and refresh cache
        hits2 = self.search_engine.search("artificial intelligence", max_results=2, force_refresh=True)
        self.assertTrue(len(hits2) > 0)

    def test_14_search_fallback_on_network_error(self):
        """Verify search engine handles network exceptions gracefully without crashing."""
        from unittest.mock import patch
        with patch.object(self.search_engine, "_search_google_news_rss", side_effect=Exception("Network unreachable")):
            with patch.object(self.search_engine, "_search_ddg_instant", side_effect=Exception("API down")):
                with patch.object(self.search_engine, "_search_wikipedia", side_effect=Exception("Wiki error")):
                    hits = self.search_engine.search("nonexistent search query 12345", force_refresh=True)
                    self.assertIsInstance(hits, list)

    def test_15_server_side_creator_route_protection(self):
        """Verify endpoints return 401 when unauthenticated and 403 for non-creator."""
        from main import app
        client = app.test_client()

        # 1. Unauthenticated access to creator dashboard must return 401
        res = client.get("/api/creator/dashboard")
        self.assertEqual(res.status_code, 401)

        # 2. Unauthenticated access to agent status must return 401
        res_agent = client.get("/api/agent/status")
        self.assertEqual(res_agent.status_code, 401)

    def test_16_forged_creator_role_rejected(self):
        """Verify forging role='creator' with non-creator email is rejected with 403."""
        from main import app
        from core.auth_engine import AuthEngine
        auth = AuthEngine()
        client = app.test_client()

        # Register normal user (gets role='user' in database)
        reg = auth.register("attacker_test@fake.com", "Password123!", "Impostor")
        token = reg.get("token")

        if token:
            client.set_cookie("adeet_auth_token", token)
            res = client.get("/api/creator/dashboard", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(res.status_code, 403)
        else:
            # If registration prevented or already exists, attempt login
            log = auth.login("attacker_test@fake.com", "Password123!")
            token = log.get("token")
            client.set_cookie("adeet_auth_token", token)
            res = client.get("/api/creator/dashboard", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(res.status_code, 403)

    def test_17_gta6_news_query(self):
        """Verify query about latest GTA 6 news retrieves grounded release status."""
        res = self.ai.generate_response("What is the latest GTA 6 news?", mode="normal")
        reply = res.get("reply", "")
        self.assertTrue(len(reply) > 20)
        self.assertIn("2026", reply)

if __name__ == "__main__":
    unittest.main()
