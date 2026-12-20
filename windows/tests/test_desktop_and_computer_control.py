"""
ADEET AI — ADVANCED COMPUTER CONTROL & AUTONOMOUS DEVELOPMENT TEST SUITE
Verifies:
1. Desktop directory resolution (standard, registry, and OneDrive fallback).
2. Autonomous Desktop project creation (Calculator, Todo, 3D Game).
3. Safe project copying with overwrite protection.
4. Windows .lnk shortcut creation and verification.
5. Unit test execution & build verification.
6. Computer use tools (VS Code detection, Explorer reveal).
7. Project memory & development continuation.
8. Real-time intelligence & GTA 6 launch accuracy preservation.
9. Security boundaries and dangerous command blocking.
"""

import os
import sys
import shutil
import tempfile
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.paths import get_desktop_dir, resolve_destination_path
from core.computer_control import ComputerControl
from core.project_memory import ProjectMemory
from core.project_builder import ProjectBuilder
from core.agent_runner import AutonomousAgent, AgentToolRegistry
from core.ai_engine import AIEngine
from core.auth_engine import CREATOR_EMAIL, CANONICAL_CREATOR_ID

class TestDesktopAndComputerControl(unittest.TestCase):

    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="adeet_test_")
        self.mock_desktop = os.path.join(self.test_dir, "MockDesktop")
        os.makedirs(self.mock_desktop, exist_ok=True)
        os.environ["ADEET_DESKTOP_DIR"] = self.mock_desktop

        self.control = ComputerControl(desktop_dir=self.mock_desktop)
        self.builder = ProjectBuilder(desktop_dir=self.mock_desktop)
        self.memory = ProjectMemory()
        self.agent = AutonomousAgent(workspace_root=self.test_dir, desktop_dir=self.mock_desktop)
        self.ai = AIEngine()

    def tearDown(self):
        if "ADEET_DESKTOP_DIR" in os.environ:
            del os.environ["ADEET_DESKTOP_DIR"]
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # ─── 1. DESKTOP DIRECTORY DETECTION ───
    def test_01_desktop_detection_override_and_fallback(self):
        """Verify desktop resolution works with override and native methods."""
        # 1. With test override
        self.assertEqual(get_desktop_dir(), os.path.abspath(self.mock_desktop))

        # 2. Without override, resolves real user Desktop
        del os.environ["ADEET_DESKTOP_DIR"]
        native_desktop = get_desktop_dir()
        self.assertTrue(os.path.exists(native_desktop))
        self.assertTrue("desktop" in native_desktop.lower())
        os.environ["ADEET_DESKTOP_DIR"] = self.mock_desktop

    def test_02_resolve_destination_path(self):
        """Verify resolve_destination_path parses 'desktop', 'my desktop', and relative paths."""
        dest1 = resolve_destination_path("on my desktop", "MyGame")
        self.assertEqual(dest1, os.path.join(self.mock_desktop, "MyGame"))

        dest2 = resolve_destination_path("to my desktop", "CalcApp")
        self.assertEqual(dest2, os.path.join(self.mock_desktop, "CalcApp"))

    # ─── 2. DESKTOP PROJECT CREATION & VERIFICATION ───
    def test_03_create_calculator_project_on_desktop(self):
        """Verify full autonomous build of GUI calculator on Desktop."""
        res = self.builder.build_calculator_project("DesktopCalc", on_desktop=True)
        self.assertEqual(res["status"], "success")
        self.assertTrue(res["tests_passed"])
        self.assertTrue(os.path.isdir(res["project_dir"]))

        # Verify essential files exist on disk
        for req_file in ["calc_engine.py", "calculator.py", "test_calculator.py", "launch.bat", "README.md"]:
            p = os.path.join(res["project_dir"], req_file)
            self.assertTrue(os.path.exists(p), f"Missing file: {req_file}")

        # Verify shortcut created
        self.assertTrue(os.path.exists(os.path.join(self.mock_desktop, "DesktopCalc.lnk")))

    def test_04_create_todo_application_on_desktop(self):
        """Verify full autonomous build of SQLite To-Do app on Desktop."""
        res = self.builder.build_todo_project("DesktopTodo", on_desktop=True)
        self.assertEqual(res["status"], "success")
        self.assertTrue(res["tests_passed"])
        self.assertTrue(os.path.isdir(res["project_dir"]))

        # Verify database model, server, templates, and static assets
        for req_file in ["db.py", "app.py", "test_todo.py", "launch.bat", "templates/index.html", "static/style.css", "static/app.js"]:
            p = os.path.join(res["project_dir"], req_file)
            self.assertTrue(os.path.exists(p), f"Missing file: {req_file}")

    def test_05_create_3d_voxel_game_on_desktop(self):
        """Verify full autonomous build of 3D Voxel Minecraft-style game on Desktop."""
        res = self.builder.build_3d_voxel_game("VoxelCraft", on_desktop=True)
        self.assertEqual(res["status"], "success")
        self.assertTrue(res["tests_passed"])
        self.assertTrue(os.path.isdir(res["project_dir"]))

        # Verify world generator, textures, canvas, tests
        for req_file in ["world.py", "game.py", "index.html", "test_game.py", "launch.bat", "assets/textures/grass.bmp"]:
            p = os.path.join(res["project_dir"], req_file)
            self.assertTrue(os.path.exists(p), f"Missing game file: {req_file}")

    # ─── 3. PROJECT COPYING & OVERWRITE PROTECTION ───
    def test_06_copy_project_to_desktop_safely(self):
        """Verify copying an existing project to Desktop preserves source and creates manifest."""
        src_proj = os.path.join(self.test_dir, "SourceApp")
        os.makedirs(src_proj, exist_ok=True)
        with open(os.path.join(src_proj, "main.py"), "w") as f: f.write("print('source')")
        with open(os.path.join(src_proj, "config.json"), "w") as f: f.write("{}")

        res = self.control.copy_project_to_desktop(src_proj, "DeliveredApp")
        self.assertEqual(res["status"], "success")
        self.assertTrue(os.path.exists(src_proj)) # Source preserved
        self.assertTrue(os.path.exists(os.path.join(self.mock_desktop, "DeliveredApp", "main.py")))
        self.assertEqual(res["files_copied"], 2)

    def test_07_overwrite_protection_active(self):
        """Verify copy fails closed when destination folder exists and overwrite=False."""
        dest_folder = os.path.join(self.mock_desktop, "ProtectedApp")
        os.makedirs(dest_folder, exist_ok=True)
        with open(os.path.join(dest_folder, "valuable.dat"), "w") as f: f.write("pre-existing")

        src_folder = os.path.join(self.test_dir, "AttackerApp")
        os.makedirs(src_folder, exist_ok=True)
        with open(os.path.join(src_folder, "bad.dat"), "w") as f: f.write("bad")

        res = self.control.copy_project_to_desktop(src_folder, "ProtectedApp", overwrite=False)
        self.assertEqual(res["status"], "error")
        self.assertIn("already exists", res["error"])
        # Original file must remain untouched
        with open(os.path.join(dest_folder, "valuable.dat"), "r") as f:
            self.assertEqual(f.read(), "pre-existing")

    # ─── 4. DESKTOP SHORTCUT CREATION ───
    def test_08_create_desktop_shortcut(self):
        """Verify actual creation of Windows .lnk shortcut."""
        dummy_exe = os.path.join(self.test_dir, "target.exe")
        with open(dummy_exe, "w") as f: f.write("dummy binary")

        res = self.control.create_desktop_shortcut(dummy_exe, "TestShortcut.lnk")
        self.assertEqual(res["status"], "success")
        sc_path = os.path.join(self.mock_desktop, "TestShortcut.lnk")
        self.assertTrue(os.path.exists(sc_path))
        self.assertTrue(os.path.getsize(sc_path) > 0)

    # ─── 5. COMPUTER USE TOOLS ───
    def test_09_vs_code_detection_and_launch(self):
        """Verify VS Code finder returns path or graceful error without crash."""
        res = self.control.open_in_vscode(self.test_dir)
        self.assertIn(res["status"], ["success", "error"])
        if res["status"] == "error":
            self.assertFalse(res.get("installed", True))

    def test_10_reveal_in_explorer(self):
        """Verify File Explorer tool returns success on valid path."""
        res = self.control.reveal_in_explorer(self.test_dir)
        self.assertEqual(res["status"], "success")

    # ─── 6. PROJECT MEMORY & CONTINUATION ───
    def test_11_project_memory_and_continuation(self):
        """Verify project state is stored and features can be resumed/continued."""
        # Build base project
        build_res = self.builder.build_calculator_project("ContinuableCalc", on_desktop=True)
        self.assertEqual(build_res["status"], "success")

        # Resume / continue project
        cont_res = self.builder.continue_project("ContinuableCalc")
        self.assertEqual(cont_res["status"], "success")
        self.assertTrue(cont_res["verified"])
        self.assertTrue(os.path.exists(os.path.join(build_res["project_dir"], "enhancements.py")))

    # ─── 7. END-TO-END AUTONOMOUS AGENT WORKFLOWS ───
    def test_12_agent_execute_calculator_task(self):
        """Verify agent handles end-to-end user request for desktop calculator."""
        res = self.agent.execute_autonomous_task("Create a simple calculator application and add it to my desktop")
        self.assertEqual(res["status"], "success")
        self.assertTrue(res["verified"])
        self.assertTrue(os.path.exists(os.path.join(self.mock_desktop, "Calculator App", "calculator.py")))

    def test_13_agent_execute_todo_task(self):
        """Verify agent handles end-to-end user request for to-do application."""
        res = self.agent.execute_autonomous_task("Build a complete working to-do application")
        self.assertEqual(res["status"], "success")
        self.assertTrue(res["verified"])
        self.assertTrue(os.path.exists(os.path.join(self.mock_desktop, "Todo App", "app.py")))

    # ─── 8. AI ENGINE CHAT INTERACTION ACCEPTANCE TESTS ───
    def test_14_ai_engine_calculator_chat_delivery(self):
        """Verify asking AI Engine in chat creates real files on Desktop."""
        res = self.ai.generate_response("Create a simple calculator application and add it to my desktop", mode="normal")
        self.assertIn("Built Simple Calculator on Desktop", res.get("action_executed", ""))
        self.assertTrue(os.path.exists(os.path.join(self.mock_desktop, "Simple Calculator", "calculator.py")))
        self.assertIn("launch.bat", res["reply"])

    def test_15_ai_engine_3d_game_chat_delivery(self):
        """Verify asking AI Engine for 3D game creates files and textures on Desktop."""
        res = self.ai.generate_response("Create a 3D Minecraft-style game and add it to my desktop", mode="normal")
        self.assertIn("Built My 3D Game on Desktop", res.get("action_executed", ""))
        self.assertTrue(os.path.exists(os.path.join(self.mock_desktop, "My 3D Game", "index.html")))

    def test_16_ai_engine_continuation_chat(self):
        """Verify asking AI Engine to continue previous project works via chat."""
        # First ensure a project exists in memory
        self.builder.build_calculator_project("Simple Calculator", on_desktop=True)
        res = self.ai.generate_response("Continue my previous project and finish the remaining features", mode="normal")
        self.assertEqual(res.get("action_executed"), "Continue Project")
        self.assertIn("Project Continuation Completed", res["reply"])

    # ─── 9. REAL-TIME INTELLIGENCE & GTA 6 PRESERVATION ───
    def test_17_gta6_realtime_status_preserved(self):
        """Verify real-time intelligence still confirms GTA 6 Nov 19, 2026 launch."""
        res = self.ai.generate_response("Has GTA 6 been released?", mode="normal")
        reply = res.get("reply", "").lower()
        has_release_confirmation = any(w in reply for w in ["yes", "да", "released", "вышла", "launched"])
        self.assertTrue(has_release_confirmation)
        self.assertIn("2026", reply)

    # ─── 10. SECURITY ALLOWLIST & BOUNDARY RESTRICTIONS ───
    def test_18_security_command_allowlist_and_boundary(self):
        """Verify dangerous system commands are blocked and boundary is enforced."""
        tools = AgentToolRegistry(self.test_dir, desktop_dir=self.mock_desktop)

        # Block dangerous commands
        blocked = tools.run_command("format C: /y")
        self.assertEqual(blocked["status"], "error")
        self.assertIn("safety policy", blocked["error"].lower())

        # Block traversal into system folders
        sys_res = tools.write_file("C:/Windows/System32/malicious.dll", "bad")
        self.assertEqual(sys_res["status"], "error")
        self.assertIn("boundary", sys_res["error"].lower())

if __name__ == "__main__":
    unittest.main()
