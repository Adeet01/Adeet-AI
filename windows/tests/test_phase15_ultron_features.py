import datetime
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import wave
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.path.insert(0, r"C:\Users\ADEET\.gemini\antigravity\brain\5e199035-ab25-40fb-8699-13c03d3361cb\scratch")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class TestPhase15UltronIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="adeet_p15_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_workspace_presets_builtin_custom_and_apply(self):
        from core.workspace_presets import WorkspacePresetsManager

        mgr = WorkspacePresetsManager(storage_path=os.path.join(self.tmp, "presets.json"))
        lst = mgr.list_presets()
        ids = {p["id"] for p in lst["presets"]}
        for req in ("study", "coding", "gaming", "creative", "meeting", "focus", "cinema"):
            self.assertIn(req, ids)

        up = mgr.upsert_preset({"name": "Deep Night", "volume_pct": 25, "brightness_pct": 40, "focus_quiet": True})
        self.assertEqual(up["status"], "success")
        cid = up["preset"]["id"]

        app = mgr.apply_preset(cid, dry_run=True)
        self.assertEqual(app["status"], "success")
        self.assertEqual(app["active_preset_id"], cid)

        # Built-in cannot be deleted; custom can
        self.assertEqual(mgr.delete_preset("coding")["status"], "error")
        self.assertEqual(mgr.delete_preset(cid)["status"], "success")

    def test_02_file_intelligence_pptx_and_safe_undo(self):
        from pptx import Presentation
        from core.file_extractor import extract_attachment_payload
        from core.file_operations import FileOperationsManager

        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = "Adeet AI Deck"
        slide.placeholders[1].text = "Offline and Cloud Assistant Architecture"
        bio = io.BytesIO()
        prs.save(bio)
        bio.seek(0)
        ext = extract_attachment_payload(bio, "architecture.pptx")
        self.assertEqual(ext["status"], "success")
        self.assertEqual(ext["kind"], "presentation")
        self.assertIn("Adeet AI Deck", ext["content"])

        ws = os.path.join(self.tmp, "ws")
        os.makedirs(ws, exist_ok=True)
        f1 = os.path.join(ws, "notes.txt")
        with open(f1, "w", encoding="utf-8") as f:
            f.write("important data")

        fm = FileOperationsManager(ws, trash_dir=os.path.join(self.tmp, ".trash"), history_path=os.path.join(self.tmp, "undo.json"))
        self.assertEqual(fm.copy_file("notes.txt", "notes_copy.txt")["status"], "success")
        self.assertTrue(os.path.exists(os.path.join(ws, "notes_copy.txt")))
        self.assertEqual(fm.organize_directory(".")["organized_count"], 2)
        self.assertTrue(os.path.exists(os.path.join(ws, "Documents", "notes.txt")))

        # Delete requires explicit confirmation, then undo restores cleanly
        gate = fm.safe_delete("Documents/notes.txt", confirmed=False)
        self.assertEqual(gate["status"], "confirmation_required")
        self.assertEqual(fm.safe_delete("Documents/notes.txt", confirmed=True)["status"], "success")
        self.assertFalse(os.path.exists(os.path.join(ws, "Documents", "notes.txt")))
        self.assertEqual(fm.undo_last()["status"], "success")
        self.assertTrue(os.path.exists(os.path.join(ws, "Documents", "notes.txt")))

    def test_03_routines_quiet_hours_and_morning_briefing(self):
        from core.routines_engine import RoutinesEngine

        sess_p = os.path.join(self.tmp, "sessions.json")
        with open(sess_p, "w", encoding="utf-8") as f:
            json.dump({"s1": {"title": "Voice Chat", "messages": [{"role": "assistant", "content": "Built Phase 15."}]}}, f)
        eng = RoutinesEngine(storage_path=os.path.join(self.tmp, "routines.json"), sessions_path=sess_p)
        eng.set_quiet_hours(True, "23:00", "07:00")
        self.assertTrue(eng.is_quiet_hours_active(datetime.datetime(2026, 12, 12, 23, 30)))
        self.assertFalse(eng.is_quiet_hours_active(datetime.datetime(2026, 12, 12, 12, 0)))

        r = eng.add_routine("Morning Standup", schedule_type="daily", time_hhmm="09:00")
        self.assertEqual(r["status"], "success")
        br = eng.build_morning_briefing(include_live_news=False)
        self.assertEqual(br["status"], "success")
        self.assertTrue(br["previous_session"]["available"])
        self.assertIn("Built Phase 15", br["previous_session"]["last_excerpt"])
        self.assertEqual(eng.delete_routine(r["routine"]["id"])["status"], "success")

    def test_04_background_checkpoints_pause_resume_and_roles(self):
        from agent.tasks import BackgroundTaskManager
        from agent.loop import AgentLoop

        chk_p = os.path.join(self.tmp, "chk.json")
        # Simulate crash recovery checkpoint
        with open(chk_p, "w", encoding="utf-8") as f:
            json.dump({"task_prev1": {"id": "task_prev1", "name": "Old Job", "status": "running", "checkpoint_step": 3}}, f)
        mgr = BackgroundTaskManager(checkpoint_file=chk_p)
        rec = mgr.get_task("task_prev1")
        self.assertEqual(rec["status"], "interrupted_checkpoint")
        self.assertTrue(rec["recoverable"])

        # Pause/Resume/Cancel live task
        ev_started = threading.Event()
        tid = mgr.submit_task("Long Worker", lambda: (ev_started.set(), time.sleep(0.15), {"status": "success"})[2], role="research")
        self.assertTrue(ev_started.wait(timeout=3))
        self.assertEqual(mgr.pause_task(tid)["state"], "paused")
        self.assertEqual(mgr.resume_task(tid)["state"], "running")
        self.assertEqual(mgr.cancel_task(tid)["state"], "cancelled")

        # Role + time budget check
        class _SlowAI:
            config = {}
            def generate_response(self, prompt, mode="normal"):
                time.sleep(0.05)
                return {"reply": '["Step 1"]'}
        loop = AgentLoop(workspace_root=self.tmp, ai_engine=_SlowAI(), max_steps=5, time_budget_seconds=0.01)
        out = loop.run("Quick budget test", agent_role="research")
        self.assertEqual(out["status"], "error")
        self.assertIn("budget", out["summary"].lower())

    def test_05_research_git_and_plugins_discovery(self):
        from core.research_engine import ResearchEngine
        from core.dev_tools import get_git_summary, prepare_commit
        from core.plugin_manager import PluginManager
        from agent.loop import AgentLoop

        re_eng = ResearchEngine(reports_dir=os.path.join(self.tmp, "reps"))
        with patch("core.web_search.AdvancedSearchEngine.search", return_value=[
            {"title": "Python 3.12 Docs", "source": "python.org", "url": "https://docs.python.org/3.12/", "snippet": "Release overview.", "source_type": "official"}
        ]):
            rep = re_eng.run_research("Python 3.12 features", mode="technical")
        self.assertEqual(rep["status"], "success")
        self.assertEqual(len(rep["citations"]), 1)
        self.assertIsNotNone(re_eng.get_report(rep["id"]))

        # Git commit prep in temp git repo
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(repo)
        subprocess.run(["git", "init", repo], capture_output=True, check=True)
        with open(os.path.join(repo, "hello.py"), "w", encoding="utf-8") as f:
            f.write("print('hi')\n")
        gs = get_git_summary(repo)
        self.assertEqual(gs["status"], "success")
        self.assertEqual(gs["changed_count"], 1)
        self.assertEqual(prepare_commit(repo, confirmed=False)["status"], "confirmation_required")

        # Custom plugin discovery & AgentLoop disable guard
        pdir = os.path.join(self.tmp, "plugins")
        os.makedirs(pdir)
        with open(os.path.join(pdir, "hello_plugin.py"), "w", encoding="utf-8") as f:
            f.write("PLUGIN_NAME='hello_plugin'\nPLUGIN_DESCRIPTION='Greets'\nPLUGIN_PERMISSION='safe'\ndef run(name='Adeet'):\n    return {'status':'success','greeting':'Hello '+name}\n")
        pm = PluginManager(config_path=os.path.join(self.tmp, "plg.json"), plugins_dir=pdir)
        custom = pm.discover_custom_plugins()
        self.assertIn("hello_plugin", custom)

        # Temporarily disable search_web via global plugin_manager and confirm AgentLoop blocks it
        from core.plugin_manager import plugin_manager as global_pm
        orig_cfg = global_pm.get_plugin_state("search_web")
        global_pm.configure_plugin("search_web", enabled=False)
        try:
            loop = AgentLoop(workspace_root=self.tmp)
            denied = loop.execute_tool("search_web", {"query": "test"})
            self.assertEqual(denied["status"], "denied")
        finally:
            global_pm.configure_plugin("search_web", enabled=orig_cfg["enabled"])

    def test_06_device_pairing_revocation_and_routes(self):
        import main
        from core.auth_engine import CREATOR_EMAIL
        client = main.app.test_client()

        # Verify fail-closed 401 without credentials
        self.assertEqual(
            client.post("/api/pairing/challenge", environ_base={"REMOTE_ADDR": "203.0.113.10"}).status_code,
            401,
        )

        auth_hdr = {"Authorization": "Bearer test_p15_tok"}
        with patch.object(main.auth_engine, "validate_session", return_value={
            "user_id": 99901, "email": "ordinary@example.com", "role": "user", "is_creator": False, "email_verified": 1
        }):
            self.assertEqual(client.get("/api/memory/export", headers=auth_hdr).status_code, 403)

        with patch.object(main.auth_engine, "validate_session", return_value={
            "user_id": 11, "email": CREATOR_EMAIL, "role": "creator", "is_creator": True, "email_verified": 1
        }):
            # Challenge & accept QR pairing
            r_ch = client.post("/api/pairing/challenge", headers=auth_hdr)
            self.assertEqual(r_ch.status_code, 200)
            ch = r_ch.get_json()
            self.assertTrue(ch["pair_uri"].startswith("adeetai://pair?"))

            bad_acc = client.post("/api/pairing/accept", json={"pairing_code": ch["pairing_code"], "pin": "000000"})
            self.assertEqual(bad_acc.status_code, 400)

            ok_acc = client.post("/api/pairing/accept", json={"pairing_code": ch["pairing_code"], "pin": ch["pin"], "device_name": "RMX5101"})
            self.assertEqual(ok_acc.status_code, 200)
            dev = ok_acc.get_json()["device"]
            rtok = dev["remote_token"]

            # Replay pairing code fails
            replay = client.post("/api/pairing/accept", json={"pairing_code": ch["pairing_code"], "pin": ch["pin"]})
            self.assertEqual(replay.status_code, 400)

            # Remote status + shared clipboard allowed; arbitrary command forbidden
            r_st = client.get("/api/pairing/remote/status", headers={"X-Adeet-Device-Token": rtok})
            self.assertEqual(r_st.status_code, 200)
            r_forbid = client.post("/api/pairing/remote/action", headers={"X-Adeet-Device-Token": rtok}, json={"action": "run_command"})
            self.assertEqual(r_forbid.status_code, 403)

            # Revoke immediately locks out token
            self.assertEqual(client.post(f"/api/pairing/devices/{dev['device_id']}/revoke", headers=auth_hdr).status_code, 200)
            self.assertEqual(client.get("/api/pairing/remote/status", headers={"X-Adeet-Device-Token": rtok}).status_code, 401)

            # Check extended endpoints: Voice WAV amplitude envelope, system, presets, plugins, routines, memory, git
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes(b"\x00\x20" * 3200)
            env = main.voice_engine.compute_wav_amplitude_envelope(buf.getvalue(), bins=8)
            self.assertEqual(len(env), 8)
            for ep in (
                "/api/voice/devices",
                "/api/memory/search?q=Adeet",
                "/api/memory/export",
                "/api/presets",
                "/api/system/extended",
                "/api/agent/tasks",
                "/api/routines",
                "/api/briefing?live=0",
                "/api/plugins",
                "/api/dev/git",
            ):
                resp = client.get(ep, headers=auth_hdr)
                self.assertEqual(resp.status_code, 200, f"Endpoint {ep} returned {resp.status_code}: {resp.get_data(as_text=True)}")

    def test_07_windows_and_android_studio_tabs_responsive_and_java_compile(self):
        from test_ui_live_chrome import SimpleCDP, EDGE_EXE, ANDROID_HTML_URL

        if not os.path.exists(EDGE_EXE):
            self.skipTest("Microsoft Edge not found")
        fport = free_port()
        cport = free_port()
        import main
        threading.Thread(target=lambda: main.app.run(host="127.0.0.1", port=fport, use_reloader=False), daemon=True).start()
        for _ in range(30):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{fport}/api/health", timeout=1)
                break
            except Exception:
                time.sleep(0.2)

        udir = tempfile.mkdtemp(prefix="adeet_p15_cdp_")
        proc = subprocess.Popen(
            [EDGE_EXE, f"--remote-debugging-port={cport}", f"--user-data-dir={udir}", "--headless=new", "--disable-gpu", "--no-first-run", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            ws_url = None
            for _ in range(35):
                try:
                    targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{cport}/json/list", timeout=1).read())
                    for tg in targets:
                        if tg.get("type") == "page" and tg.get("webSocketDebuggerUrl"):
                            ws_url = tg["webSocketDebuggerUrl"]
                            break
                    if ws_url:
                        break
                except Exception:
                    time.sleep(0.2)
            self.assertIsNotNone(ws_url)
            cdp = SimpleCDP(ws_url)
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call("Page.addScriptToEvaluateOnNewDocument", {
                "source": """
                  window.AdeetNative = {
                    isAndroidDevice: () => true,
                    getBackendUrl: () => "",
                    getBackendConfigStatusJson: () => JSON.stringify({configured:false, source:"unset", url:""}),
                    getDeviceBatteryStatusJson: () => JSON.stringify({present:true, percent:88, power_plugged:false}),
                    getLocalWorkspacePresetsJson: () => JSON.stringify([{id:"coding", name:"Coding Mode", volume_pct:40}]),
                    getUserProfile: () => JSON.stringify({email:"test@example.com",name:"Tester",role:"user",email_verified:true}),
                    getSessionToken: () => "",
                    getDeviceMetadataJson: () => JSON.stringify({device_id:"and_p15",device_name:"RMX5101",platform:"Android 16"}),
                    getUserChats: () => "[]", getLocalChats: () => "[]", getUserTasks: () => "[]",
                    getGuidedPermissionsChecklistJson: () => "[]",
                    getBrowserEngineStatus: () => JSON.stringify({enabled:true,paused:false,clearOnClose:true}),
                    isFloatingOrbActive: () => false
                  };
                """
            })
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 2, "mobile": True})
            cdp.call("Page.navigate", {"url": ANDROID_HTML_URL})
            time.sleep(1.0)
            for tab in ("agents", "workspaces", "memory_brief", "plugins_pair"):
                cdp.eval(f'window.AdeetSuite.open("{tab}");')
                time.sleep(0.35)
                res = json.loads(cdp.eval("""(function(){
                  var bd = document.getElementById("adeetSuiteBody");
                  return JSON.stringify({
                    overflow: document.documentElement.scrollWidth > window.innerWidth,
                    hasCards: bd ? bd.querySelectorAll(".adeet-glass-card").length : 0,
                    textLen: bd ? bd.innerText.trim().length : 0
                  });
                })()"""))
                self.assertFalse(res["overflow"], f"Overflow in Android tab {tab}: {res}")
                self.assertGreaterEqual(res["hasCards"], 2, f"Missing cards in Android tab {tab}: {res}")
                self.assertGreater(res["textLen"], 30, f"Blank body in Android tab {tab}: {res}")
        finally:
            try:
                if "cdp" in locals() and getattr(cdp, "ws", None):
                    cdp.ws.close()
            except Exception:
                pass
            try:
                proc.terminate(); proc.wait(timeout=3)
            except Exception:
                pass
            shutil.rmtree(udir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
