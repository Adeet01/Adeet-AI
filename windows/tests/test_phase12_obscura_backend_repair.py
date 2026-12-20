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


class TestPhase12ObscuraBackendRepair(unittest.TestCase):
    def test_01_backend_config_health_and_tool_registry(self):
        from core.backend_config import get_backend_configuration, is_loopback_url

        cfg = get_backend_configuration()
        self.assertFalse(is_loopback_url(cfg["production_backend_url"]) if cfg["production_backend_url"] else False)
        self.assertIn("http://127.0.0.1", cfg["development_backend_url"])

        import main
        client = main.app.test_client()

        r_health = client.get("/api/health")
        self.assertEqual(r_health.status_code, 200)
        hd = r_health.get_json()
        self.assertEqual(hd["status"], "ok")
        self.assertEqual(hd["database"], "ok")
        self.assertTrue(hd["obscura"]["installed"])
        self.assertFalse(hd["obscura"]["stealth_enabled"])
        self.assertTrue(hd["services"]["obscura_browser"])

        # Unauthenticated remote caller (non-local remote_addr simulated via Bearer missing & remote env)
        r_unauth = client.get("/api/tools/registry", environ_base={"REMOTE_ADDR": "203.0.113.10"})
        self.assertEqual(r_unauth.status_code, 401)

        r_brow_unauth = client.post(
            "/api/agent/browser/run",
            json={"action": "discover"},
            environ_base={"REMOTE_ADDR": "203.0.113.10"},
        )
        self.assertEqual(r_brow_unauth.status_code, 401)

        # Verify Bearer-authenticated caller gets 200 and orchestrated tool registry containing obscura_browser
        with patch.object(main.auth_engine, "validate_session", return_value={
            "user_id": 999001, "email": "verified_test@example.com", "role": "user", "email_verified": 1
        }):
            r_reg = client.get("/api/tools/registry", headers={"Authorization": "Bearer test_tok_123"})
            self.assertEqual(r_reg.status_code, 200)
            reg = r_reg.get_json()
            names = [t["name"] for t in reg["tools"]]
            self.assertIn("obscura_browser", names)
            self.assertIn("search_web", names)
            ob_meta = [t for t in reg["tools"] if t["name"] == "obscura_browser"][0]
            self.assertEqual(ob_meta["provider"], "obscura-mcp")
            self.assertTrue(ob_meta["available"])

            r_disc = client.post(
                "/api/agent/browser/run",
                json={"action": "discover", "close_after": True},
                headers={"Authorization": "Bearer test_tok_123"},
                environ_base={"REMOTE_ADDR": "203.0.113.10"},
            )
            self.assertEqual(r_disc.status_code, 200)
            dd = r_disc.get_json()
            self.assertEqual(dd["owner_key"], "user_999001")
            self.assertGreaterEqual(dd["tool_count"], 20)

    def test_02_live_obscura_mcp_navigation_click_and_isolation(self):
        from core.obscura_mcp import obscura_session_manager

        sess_a = obscura_session_manager.get_or_create_session("phase12_user_a")
        sess_b = obscura_session_manager.get_or_create_session("phase12_user_b")
        try:
            self.assertIsNot(sess_a, sess_b)
            self.assertNotEqual(sess_a.proc.pid, sess_b.proc.pid)

            hc_a = sess_a.health_check()
            self.assertTrue(hc_a["healthy"])
            self.assertGreaterEqual(hc_a["tool_count"], 20)
            for req_tool in (
                "browser_navigate",
                "browser_snapshot",
                "browser_interactive_elements",
                "browser_click",
                "browser_fill",
                "browser_scroll",
                "browser_console_messages",
                "browser_network_requests",
            ):
                self.assertIn(req_tool, sess_a.discovered_tools)

            nav = sess_a.call_tool("browser_navigate", {"url": "https://example.com", "waitUntil": "domcontentloaded"})
            self.assertEqual(nav["status"], "success", msg=f"Navigate failed: {nav}")

            snap1 = sess_a.call_tool("browser_snapshot", {"max_chars": 4000})
            self.assertEqual(snap1["status"], "success")
            self.assertGreater(snap1["snapshot_generation"], 0)
            self.assertIn("Example Domain", snap1["text"])

            elems = sess_a.call_tool("browser_interactive_elements", {})
            self.assertEqual(elems["status"], "success")

            # Click the link on example.com ("Learn more" or "More information...")
            clk = sess_a.call_tool("browser_click", {"selector": "a"})
            self.assertEqual(clk["status"], "success", msg=f"Click failed: {clk}")

            snap2 = sess_a.call_tool("browser_snapshot", {"max_chars": 4000})
            self.assertGreater(snap2["snapshot_generation"], snap1["snapshot_generation"])

            diag = sess_a.inspect_diagnostics()
            self.assertIsInstance(diag.get("console"), str)
            self.assertIsInstance(diag.get("network"), str)

            # Verify Session B works independently and survives closing Session A
            obscura_session_manager.close_session("phase12_user_a")
            nav_b = sess_b.call_tool("browser_navigate", {"url": "https://example.org", "waitUntil": "domcontentloaded"})
            self.assertEqual(nav_b["status"], "success")
            snap_b = sess_b.call_tool("browser_snapshot", {"max_chars": 2000})
            self.assertIn("Example Domain", snap_b["text"])
        finally:
            obscura_session_manager.close_session("phase12_user_a")
            obscura_session_manager.close_session("phase12_user_b")

    def test_03_live_youtube_shorts_and_comment_confirmation_gate(self):
        from core.obscura_mcp import run_structured_browser_workflow

        # Genuine public YouTube navigation + Shorts vs Watch distinction
        res_yt = run_structured_browser_workflow(
            task="Open YouTube and search for python programming shorts",
            owner_key="phase12_yt_test",
            close_after=True,
        )
        self.assertIn(
            res_yt.get("status"),
            ("success", "partial", "paused_security_gate"),
            msg=f"Unexpected YT workflow error: {res_yt}",
        )
        self.assertTrue(len(res_yt.get("trace", [])) >= 2)
        if res_yt.get("status") == "success":
            self.assertIn("/shorts/", res_yt.get("url", ""))
            self.assertTrue(res_yt.get("is_short"))

        # Comment workflow MUST stop for confirmation and never auto-post
        res_comment = run_structured_browser_workflow(
            task="Open https://example.com and write a nice comment on it",
            owner_key="phase12_comment_test",
            close_after=True,
        )
        self.assertEqual(res_comment.get("status"), "confirmation_required")
        self.assertTrue(res_comment.get("requires_confirmation"))
        self.assertTrue(bool(res_comment.get("comment_draft")))

    def test_04_search_web_honest_failure_reporting(self):
        from core.web_search import AdvancedSearchEngine
        from agent.tools.search_web import run as search_run

        with patch.object(AdvancedSearchEngine, "_search_ddg_html", side_effect=RuntimeError("Simulated DNS failure")), \
             patch.object(AdvancedSearchEngine, "_search_google_news_rss", side_effect=RuntimeError("Simulated RSS failure")), \
             patch.object(AdvancedSearchEngine, "_search_ddg_instant", side_effect=RuntimeError("Simulated API failure")), \
             patch.object(AdvancedSearchEngine, "_search_wikipedia", side_effect=RuntimeError("Simulated Wiki failure")):
            res = search_run("latest nvidia driver release")
            self.assertEqual(res["status"], "error")
            self.assertTrue(len(res.get("provider_errors", [])) >= 1)

            eng = AdvancedSearchEngine()
            ctx = eng.format_realtime_context("latest nvidia driver release")
            self.assertIn("LIVE WEB SEARCH UNAVAILABLE", ctx)

    def test_05_android_studio_ui_responsive_and_nonblocking_status(self):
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

        udir = tempfile.mkdtemp(prefix="adeet_p12_cdp_")
        proc = subprocess.Popen(
            [EDGE_EXE, f"--remote-debugging-port={cport}", f"--user-data-dir={udir}", "--headless=new", "--disable-gpu", "--no-first-run", "about:blank"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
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
                    setBackendUrl: () => {},
                    getUserProfile: () => JSON.stringify({email:"test@example.com",name:"Tester",role:"user",email_verified:true}),
                    getSessionToken: () => "",
                    getDeviceMetadataJson: () => JSON.stringify({device_id:"and_test",device_name:"RMX5101",platform:"Android 16"}),
                    getUserChats: () => "[]", getLocalChats: () => "[]", getUserTasks: () => "[]",
                    getGuidedPermissionsChecklistJson: () => JSON.stringify([{key:"microphone",title:"Microphone",explanation:"Voice",granted:true}]),
                    getBrowserEngineStatus: () => JSON.stringify({enabled:true,paused:false,clearOnClose:true}),
                    isFloatingOrbActive: () => false
                  };
                """
            })

            for w, h in [(360, 780), (390, 844), (430, 932), (768, 1024)]:
                cdp.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": 2, "mobile": w < 700})
                cdp.call("Page.navigate", {"url": ANDROID_HTML_URL})
                time.sleep(1.2)
                cdp.eval("""(function(){
                  window.AdeetSuite.open("video");
                })()""")
                time.sleep(0.35)
                info = json.loads(cdp.eval("""(function(){
                  var bar = document.getElementById("adeetBackendBarHost");
                  var tabs = document.getElementById("adeetSuiteTabs");
                  var videoTab = tabs ? tabs.querySelector('[data-tab="video"]') : null;
                  if (videoTab && videoTab.scrollIntoView) videoTab.scrollIntoView({inline: "center"});
                  var vr = videoTab ? videoTab.getBoundingClientRect() : null;
                  var body = document.getElementById("adeetSuiteBody");
                  var closeBtn = document.getElementById("btnCloseAdeetSuite");
                  var retryBtn = document.getElementById("btnBackendRetry");
                  return JSON.stringify({
                    docOverflow: document.documentElement.scrollWidth > window.innerWidth,
                    barText: bar ? bar.innerText : "",
                    barHasRetry: !!(retryBtn && retryBtn.getBoundingClientRect().width > 10),
                    tabsScrollable: tabs ? (tabs.scrollWidth >= tabs.clientWidth) : false,
                    videoTabVisible: !!(vr && vr.width > 30 && vr.height > 20),
                    videoBodyRendered: !!(body && body.innerText.includes("Video")),
                    closeVisible: !!(closeBtn && closeBtn.getBoundingClientRect().width > 10)
                  });
                })()"""))
                self.assertFalse(info["docOverflow"], msg=f"Document horizontal overflow at {w}x{h}: {info}")
                self.assertTrue(info["barHasRetry"], msg=f"Missing backend Retry button at {w}x{h}: {info}")
                self.assertTrue(info["tabsScrollable"], msg=f"Tabs not scrollable at {w}x{h}: {info}")
                self.assertTrue(info["videoTabVisible"], msg=f"Video tab clipped/zero-width at {w}x{h}: {info}")
                self.assertTrue(info["videoBodyRendered"], msg=f"Video tab blocked instead of independent load at {w}x{h}: {info}")
                self.assertTrue(info["closeVisible"], msg=f"Close button not reachable at {w}x{h}: {info}")
        finally:
            try:
                if "cdp" in locals() and getattr(cdp, "ws", None):
                    cdp.ws.close()
            except Exception:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=1)
                except Exception:
                    pass
            shutil.rmtree(udir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
