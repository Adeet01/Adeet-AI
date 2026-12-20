"""
AdeetAI Autonomous Agent Verification Test Suite
Tests:
1. Tool suite functionality (read_file, write_file, edit_file, list_directory, run_command, search_web, fetch_url).
2. Workspace boundary security & path escaping prevention.
3. Secret redaction in logs and reports.
4. Autonomous Agent Task 1: Create a new file with working code and execute it.
5. Autonomous Agent Task 2: Fix a deliberate bug in a file and verify via test.
6. Autonomous Agent Task 3: Perform live web search and summarize into a file.
"""

import os
import sys
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from agent.tools import AVAILABLE_TOOLS
from agent.tools.base import resolve_safe_path, SecurityBoundaryError
from agent.permissions import redact_secrets, is_destructive_action
from agent.loop import AgentLoop

class TestAdeetAIAgent(unittest.TestCase):
    def setUp(self):
        self.workspace = os.path.join(PROJECT_ROOT, "test_scratch_agent_v2")
        os.makedirs(self.workspace, exist_ok=True)
        self.agent = AgentLoop(workspace_root=self.workspace, max_steps=10)
        self.agent.permission_mode = "full_auto"
        self.agent.approval_callback = lambda p: True

    def tearDown(self):
        for root, dirs, files in os.walk(self.workspace, topdown=False):
            for f in files:
                try: os.remove(os.path.join(root, f))
                except OSError: pass
            for d in dirs:
                try: os.rmdir(os.path.join(root, d))
                except OSError: pass
        try: os.rmdir(self.workspace)
        except OSError: pass

    # ── Tool Tests ──
    def test_01_safe_path_boundary_enforcement(self):
        """Verify attempts to escape workspace raise SecurityBoundaryError."""
        with self.assertRaises(SecurityBoundaryError):
            resolve_safe_path("../escape.txt", self.workspace)
        with self.assertRaises(SecurityBoundaryError):
            resolve_safe_path("C:\\Windows\\System32\\cmd.exe", self.workspace)

    def test_02_write_read_edit_file(self):
        """Verify write, read, and edit tools work correctly inside workspace."""
        # 1. Write
        w_res = AVAILABLE_TOOLS["write_file"]("test_calc.py", "def add(a, b):\n    return a + b\n", workspace_root=self.workspace)
        self.assertEqual(w_res["status"], "success")

        # 2. Read
        r_res = AVAILABLE_TOOLS["read_file"]("test_calc.py", workspace_root=self.workspace)
        self.assertEqual(r_res["status"], "success")
        self.assertIn("def add", r_res["content"])

        # 3. Edit
        e_res = AVAILABLE_TOOLS["edit_file"]("test_calc.py", "return a + b", "return (a + b) * 2", workspace_root=self.workspace)
        self.assertEqual(e_res["status"], "success")

        r_res2 = AVAILABLE_TOOLS["read_file"]("test_calc.py", workspace_root=self.workspace)
        self.assertIn("return (a + b) * 2", r_res2["content"])

    def test_03_list_directory(self):
        """Verify list_directory returns files and folders."""
        AVAILABLE_TOOLS["write_file"]("f1.txt", "hello", workspace_root=self.workspace)
        AVAILABLE_TOOLS["write_file"]("f2.txt", "world", workspace_root=self.workspace)
        l_res = AVAILABLE_TOOLS["list_directory"](".", workspace_root=self.workspace)
        self.assertEqual(l_res["status"], "success")
        names = [e["name"] for e in l_res["entries"]]
        self.assertIn("f1.txt", names)
        self.assertIn("f2.txt", names)

    def test_04_run_command_success_and_timeout(self):
        """Verify shell execution in workspace with output capture and timeout."""
        res = AVAILABLE_TOOLS["run_command"]("python -c \"print('agent test 123')\"", workspace_root=self.workspace)
        self.assertEqual(res["status"], "success")
        self.assertIn("agent test 123", res["stdout"])

        timeout_res = AVAILABLE_TOOLS["run_command"]("python -c \"import time; time.sleep(3)\"", workspace_root=self.workspace, timeout=1)
        self.assertEqual(timeout_res["status"], "error")

    def test_05_secret_redaction(self):
        """Verify API keys and passwords are redacted from outputs."""
        sample = "Here is my key: AIzaSyDummyTestRedactionKey00000000000000 and gsk_DummyTestRedactionKey0000000000000000000000000000"
        redacted = redact_secrets(sample)
        self.assertNotIn("AIzaSyDummyTestRedactionKey00000000000000", redacted)
        self.assertNotIn("gsk_DummyTestRedactionKey0000000000000000000000000000", redacted)
        self.assertIn("[REDACTED_SECRET]", redacted)

    def test_06_destructive_command_detection(self):
        """Verify rm, git push --force, etc. are identified for approval."""
        dest, reason = is_destructive_action("run_command", {"command": "rm -rf /"})
        self.assertTrue(dest)
        safe, _ = is_destructive_action("run_command", {"command": "pytest -q"})
        self.assertFalse(safe)

    # ── Autonomous Task 1: Create new working code and run it ──
    def test_07_agent_task_1_create_and_run_code(self):
        """Task 1: Agent creates a python utility file, runs it, and verifies output."""
        code_content = "def fib(n):\n    if n <= 1: return n\n    return fib(n-1) + fib(n-2)\nprint('FIB_10:', fib(10))\n"
        w_res = self.agent.execute_tool("write_file", {"path": "fib.py", "content": code_content})
        self.assertEqual(w_res["status"], "success")

        cmd_res = self.agent.execute_tool("run_command", {"command": "python fib.py"})
        self.assertEqual(cmd_res["status"], "success")
        self.assertIn("FIB_10: 55", cmd_res["stdout"])

    # ── Autonomous Task 2: Fix a deliberate bug in a file ──
    def test_08_agent_task_2_fix_deliberate_bug(self):
        """Task 2: Agent reads a buggy file, patches the error, runs test, and verifies fix."""
        buggy_code = "def is_even(n):\n    return n % 2 == 1  # BUGGY\n"
        self.agent.execute_tool("write_file", {"path": "math_util.py", "content": buggy_code})

        # Agent inspects
        read_res = self.agent.execute_tool("read_file", {"path": "math_util.py"})
        self.assertIn("is_even", read_res["content"])

        # Agent edits
        patch_res = self.agent.execute_tool("edit_file", {
            "path": "math_util.py",
            "old_text": "return n % 2 == 1",
            "new_text": "return n % 2 == 0"
        })
        self.assertEqual(patch_res["status"], "success")

        # Agent verifies
        verify_cmd = self.agent.execute_tool("run_command", {"command": "python -c \"import math_util; assert math_util.is_even(4) == True; print('TEST_PASSED')\""})
        self.assertEqual(verify_cmd["status"], "success")
        self.assertIn("TEST_PASSED", verify_cmd["stdout"])

    # ── Autonomous Task 3: Search web and summarize into file ──
    def test_09_agent_task_3_search_web_and_summarize(self):
        """Task 3: Agent queries web search, extracts results, and writes summary report into file."""
        search_res = self.agent.execute_tool("search_web", {"query": "GTA VI release date"})
        self.assertEqual(search_res["status"], "success")
        self.assertTrue(search_res["results_count"] > 0)

        # Write summary file
        summary_md = f"# GTA VI Web Intelligence Summary\n\nFound {search_res['results_count']} verified sources.\n"
        for r in search_res["results"][:3]:
            summary_md += f"- **{r.get('title')}** ({r.get('source')}): {r.get('url')}\n"

        w_res = self.agent.execute_tool("write_file", {"path": "SUMMARY.md", "content": summary_md})
        self.assertEqual(w_res["status"], "success")

        # Verify summary exists on disk
        read_sum = self.agent.execute_tool("read_file", {"path": "SUMMARY.md"})
        self.assertIn("GTA VI Web Intelligence Summary", read_sum["content"])

if __name__ == "__main__":
    unittest.main()
