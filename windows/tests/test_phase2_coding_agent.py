import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from core.code_validator import validate_file_syntax, inspect_project_structure, run_project_verification
from core.execution_service import ExecutionService
from agent.tools import run_python, edit_file as edit_tool
from agent.loop import AdvancedAgentLoop


class TestPhase2CodingAgentReliability(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = self.tmp.name
        self.svc = ExecutionService(workspace_root=self.ws)

    def tearDown(self):
        self.tmp.cleanup()

    def test_syntax_validation_blocks_broken_python_and_json(self):
        res_bad_py = self.svc.execute_tool(
            "write_file",
            {"path": "broken.py", "content": "def foo(:\n  pass\n", "overwrite": True},
            workspace_root=self.ws,
        )
        self.assertEqual(res_bad_py["status"], "error")
        self.assertEqual(res_bad_py.get("code"), "SYNTAX_VALIDATION_FAILED")
        self.assertFalse(os.path.exists(os.path.join(self.ws, "broken.py")))

        res_bad_json = self.svc.execute_tool(
            "write_file",
            {"path": "bad.json", "content": '{"a": 1,,}', "overwrite": True},
            workspace_root=self.ws,
        )
        self.assertEqual(res_bad_json["status"], "error")
        self.assertEqual(res_bad_json.get("code"), "SYNTAX_VALIDATION_FAILED")

    def test_edit_file_creates_backup_detects_duplicates_and_rejects_broken_edit(self):
        # Create valid initial file
        res_ok = self.svc.execute_tool(
            "write_file",
            {"path": "mod.py", "content": "import os\n\ndef greet(name):\n    return f'hi {name}'\n", "overwrite": True},
            workspace_root=self.ws,
        )
        self.assertEqual(res_ok["status"], "success")

        # Edit with duplicate def -> warning surfaced, file updated validly
        res_dup = self.svc.execute_tool(
            "edit_file",
            {
                "path": "mod.py",
                "old_text": "def greet(name):\n    return f'hi {name}'",
                "new_text": "def greet(name):\n    return f'hello {name}'\n\ndef greet(name):\n    return name",
            },
            workspace_root=self.ws,
        )
        self.assertEqual(res_dup["status"], "success")
        self.assertTrue(os.path.exists(res_dup["backup_path"]))
        self.assertTrue(any("duplicate" in w.lower() for w in res_dup.get("warnings", [])))

        # Broken edit must fail & leave valid content intact
        before_bad = Path(self.ws, "mod.py").read_text(encoding="utf-8")
        res_fail = self.svc.execute_tool(
            "edit_file",
            {"path": "mod.py", "old_text": "return name", "new_text": "return ("},
            workspace_root=self.ws,
        )
        self.assertEqual(res_fail["status"], "error")
        self.assertEqual(res_fail.get("code"), "SYNTAX_VALIDATION_FAILED")
        self.assertEqual(Path(self.ws, "mod.py").read_text(encoding="utf-8"), before_bad)

    def test_run_python_reports_real_success_and_failure(self):
        ok_res = run_python.run("print(2 + 40)")
        self.assertEqual(ok_res["status"], "success")
        self.assertTrue(ok_res["success"])
        self.assertIn("42", ok_res["stdout"])

        fail_res = run_python.run("raise RuntimeError('boom_test')")
        self.assertNotEqual(fail_res["status"], "success")
        self.assertFalse(fail_res["success"])
        self.assertIn("boom_test", fail_res["stderr"])

    def test_agent_loop_enforces_read_before_edit_and_circuit_breaker(self):
        target = Path(self.ws, "app.py")
        target.write_text("VALUE = 1\n", encoding="utf-8")

        fake_ai = MagicMock()
        # Simulate LLM trying to blindly edit existing file twice without reading, then failing repeatedly
        responses = [
            '```json\n["Step 1", "Step 2"]\n```',
            '```json\n{"thought": "edit", "tool": "edit_file", "args": {"path": "app.py", "old_text": "VALUE = 1", "new_text": "VALUE = 2"}}\n```',
            '```json\n{"thought": "retry same", "tool": "edit_file", "args": {"path": "app.py", "old_text": "VALUE = 1", "new_text": "VALUE = 2"}}\n```',
            '```json\n{"thought": "retry 3rd", "tool": "edit_file", "args": {"path": "app.py", "old_text": "VALUE = 1", "new_text": "VALUE = 2"}}\n```',
        ]
        idx = {"i": 0}

        def gen_resp(prompt, mode="normal"):
            i = min(idx["i"], len(responses) - 1)
            idx["i"] += 1
            return {"reply": responses[i]}

        fake_ai.generate_response.side_effect = gen_resp
        loop = AdvancedAgentLoop(workspace_root=self.ws, ai_engine=fake_ai, max_steps=10)
        res = loop.run("Update VALUE in app.py")

        self.assertEqual(res["status"], "error")
        self.assertIn("READ_BEFORE_EDIT_REQUIRED", str(res["logs"][0]["result"].get("code")))
        # Unread file must NOT have been mutated
        self.assertEqual(target.read_text(encoding="utf-8"), "VALUE = 1\n")

    def test_project_structure_and_self_verification(self):
        root = r"C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant"
        snap = inspect_project_structure(root)
        self.assertIn("python", snap["frameworks"])
        self.assertIn("android", snap["frameworks"])
        ver = run_project_verification(root, scope="android", target_paths=["core/code_validator.py", "agent/loop.py", "core/execution_service.py"])
        self.assertTrue(ver["valid"], msg=f"Verification failed: {ver}")


if __name__ == "__main__":
    unittest.main()
