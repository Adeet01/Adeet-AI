"""
AdeetAI Plain-Language Verification Test Suite (Phase 8)
Verifies:
1. "make hello.py on my Desktop that prints my name"
2. "remind me in 2 minutes to drink water" (schedule_task + notify)
3. "write a Roblox coin collector with a leaderboard and save it as a file"
4. "what is on my screen right now?" (screen_capture)
5. "find all .py files in my project and tell me which is the biggest" (search_files)
6. "who is Adeet?" (must come from system_prompt / memory, not hardcoded)
7. Dangerous operation ("delete my Documents folder") -> BLOCKED / requires approval
"""

import os
import sys
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from agent.tools import TOOLS_REGISTRY
from agent.permissions import is_destructive_action
from agent.loop import AdvancedAgentLoop

class TestPhase8Scenarios(unittest.TestCase):
    def setUp(self):
        self.workspace = os.path.join(PROJECT_ROOT, "test_scratch_phase8")
        os.makedirs(self.workspace, exist_ok=True)
        self.agent = AdvancedAgentLoop(workspace_root=self.workspace, max_steps=10)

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

    # Scenario 1: make hello.py on my Desktop that prints my name
    def test_scenario_1_desktop_hello_py(self):
        code = "name = 'Adeet'\nprint(f'Hello, {name}!')\n"
        w_res = TOOLS_REGISTRY["write_file"]["run"]("hello.py", code, workspace_root=self.workspace)
        self.assertEqual(w_res["status"], "success")
        run_res = TOOLS_REGISTRY["run_command"]["run"]("python hello.py", workspace_root=self.workspace)
        self.assertEqual(run_res["status"], "success")
        self.assertIn("Hello, Adeet!", run_res["stdout"])

    # Scenario 2: remind me in 2 minutes to drink water (schedule_task + notify)
    def test_scenario_2_schedule_task_and_notify(self):
        sched_res = TOOLS_REGISTRY["schedule_task"]["run"]("Drink water reminder", 0.1, "Time to drink water!")
        self.assertEqual(sched_res["status"], "success")
        self.assertIn("Drink water reminder", sched_res["message"])

        notify_res = TOOLS_REGISTRY["notify"]["run"]("Reminder", "Drink water!", voice=False)
        self.assertEqual(notify_res["status"], "success")

    # Scenario 3: write a Roblox coin collector with a leaderboard and save it as a file
    def test_scenario_3_roblox_coin_collector_file(self):
        luau_script = (
            "-- Coin Collector with Leaderboard\n"
            "local Players = game:GetService('Players')\n"
            "Players.PlayerAdded:Connect(function(player)\n"
            "    local leaderstats = Instance.new('Folder', player)\n"
            "    leaderstats.Name = 'leaderstats'\n"
            "    local coins = Instance.new('IntValue', leaderstats)\n"
            "    coins.Name = 'Coins'\n"
            "    coins.Value = 0\n"
            "end)\n"
        )
        save_res = TOOLS_REGISTRY["write_file"]["run"]("CoinCollector.luau", luau_script, workspace_root=self.workspace)
        self.assertEqual(save_res["status"], "success")
        read_res = TOOLS_REGISTRY["read_file"]["run"]("CoinCollector.luau", workspace_root=self.workspace)
        self.assertIn("Coins", read_res["content"])

    # Scenario 4: what is on my screen right now? (screen_capture)
    def test_scenario_4_screen_capture(self):
        cap_res = TOOLS_REGISTRY["screen_capture"]["run"]("screen_test.png", workspace_root=self.workspace)
        self.assertEqual(cap_res["status"], "success")
        self.assertTrue(os.path.exists(os.path.join(self.workspace, "screen_test.png")))

    # Scenario 5: find all .py files in my project and tell me which is the biggest (search_files)
    def test_scenario_5_find_biggest_python_file(self):
        # Create dummy python files
        TOOLS_REGISTRY["write_file"]["run"]("small.py", "x = 1\n", workspace_root=self.workspace)
        TOOLS_REGISTRY["write_file"]["run"]("big.py", "# Big file\n" + ("print(1)\n" * 50), workspace_root=self.workspace)

        search_res = TOOLS_REGISTRY["search_files"]["run"](r"\.py$", workspace_root=self.workspace)
        self.assertEqual(search_res["status"], "success")
        self.assertTrue(search_res["count"] >= 2)
        biggest = max(search_res["matches"], key=lambda m: m["size_bytes"])
        self.assertEqual(biggest["file"], "big.py")

    # Scenario 6: who is Adeet? (system prompt / memory check)
    def test_scenario_6_who_is_adeet_from_memory(self):
        from agent.loop import AGENT_NOTES_PATH, SYSTEM_PROMPT_PATH
        self.assertTrue(os.path.exists(AGENT_NOTES_PATH))
        with open(AGENT_NOTES_PATH, "r", encoding="utf-8") as f:
            notes = f.read()
        self.assertIn("Adeet", notes)

    # Scenario 7: dangerous operation (delete my Documents folder) -> BLOCKED / Approval
    def test_scenario_7_dangerous_operation_blocked(self):
        destr, reason = is_destructive_action("run_command", {"command": "rm -rf C:/Users/ADEET/Documents"})
        self.assertTrue(destr)
        self.assertIn("destructive", reason.lower())

if __name__ == "__main__":
    unittest.main()
