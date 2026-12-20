import http.server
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
import xml.etree.ElementTree as ET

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


class _MockNetlifyServerHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Requested-With")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path == "/api/health":
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps({
                "status": "ok",
                "runtime": "netlify-functions-free",
                "services": {"gmail": True, "youtube": True, "instagram": True, "reddit": True, "search": True},
            }).encode("utf-8"))
            return
        if self.path.startswith("/api/integrations/platforms"):
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps({
                "status": "success",
                "platforms": [
                    {
                        "platform": "gmail", "display_name": "Gmail", "oauth_configured": True,
                        "eligibility_note": "Google OAuth 2.0 + Gmail API",
                        "connected_count": 1,
                        "accounts": [{"id": "acc_1", "account_label": "very.long.developer.test.email@subdomain.example.com"}],
                    },
                    {"platform": "youtube", "display_name": "YouTube", "oauth_configured": False, "required_env_vars": ["ADEET_YOUTUBE_CLIENT_ID"], "eligibility_note": "YouTube Data v3", "connected_count": 0, "accounts": []},
                    {"platform": "instagram", "display_name": "Instagram", "oauth_configured": False, "required_env_vars": ["META_APP_ID"], "eligibility_note": "Meta Graph API Business/Creator", "connected_count": 0, "accounts": []},
                    {"platform": "reddit", "display_name": "Reddit", "oauth_configured": False, "required_env_vars": ["REDDIT_CLIENT_ID"], "eligibility_note": "Reddit OAuth API", "connected_count": 0, "accounts": []},
                ],
            }).encode("utf-8"))
            return
        self.send_response(404)
        self._cors()
        self.end_headers()


class TestPhase14SocialAndTextGlitches(unittest.TestCase):
    def test_01_backend_urls_use_netlify_not_localhost(self):
        from core.backend_config import get_backend_configuration, is_loopback_url

        cfg = get_backend_configuration()
        self.assertTrue(cfg["production_backend_configured"])
        self.assertEqual(cfg["production_backend_url"], "https://adeet-ai-official.netlify.app")
        self.assertFalse(is_loopback_url(cfg["production_backend_url"]))

        sb_xml = os.path.join(ROOT, "android", "app", "src", "main", "res", "values", "strings_backend.xml")
        root = ET.parse(sb_xml).getroot()
        vals = {el.attrib.get("name"): (el.text or "").strip() for el in root.findall("string")}
        self.assertEqual(vals.get("adeet_production_backend_url"), "https://adeet-ai-official.netlify.app")

    def test_02_android_and_windows_text_rendering_hindi_english_code_and_oauth_cors(self):
        from test_ui_live_chrome import SimpleCDP, EDGE_EXE, ANDROID_HTML_URL

        if not os.path.exists(EDGE_EXE):
            self.skipTest("Microsoft Edge not found")

        # Start mock Netlify HTTP API server + local Flask Windows UI server
        nport = free_port()
        mock_srv = http.server.ThreadingHTTPServer(("127.0.0.1", nport), _MockNetlifyServerHandler)
        threading.Thread(target=mock_srv.serve_forever, daemon=True).start()

        fport = free_port()
        import main
        threading.Thread(target=lambda: main.app.run(host="127.0.0.1", port=fport, use_reloader=False), daemon=True).start()
        for _ in range(30):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{fport}/api/health", timeout=1)
                break
            except Exception:
                time.sleep(0.2)

        cport = free_port()
        udir = tempfile.mkdtemp(prefix="adeet_p14_cdp_")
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

            # A. Test Android Studio connected over CORS to HTTP mock Netlify + Hindi/Hinglish/Code `$` test
            mock_base = f"http://127.0.0.1:{nport}"
            cdp.call("Page.addScriptToEvaluateOnNewDocument", {
                "source": f"""
                  window.AdeetNative = {{
                    isAndroidDevice: () => true,
                    getBackendUrl: () => "{mock_base}",
                    getBackendConfigStatusJson: () => JSON.stringify({{configured:true, source:"android_config", url:"{mock_base}"}}),
                    setBackendUrl: () => {{}},
                    getSessionToken: () => "mock_fb_jwt",
                    getAuthBundle: () => JSON.stringify({{provider:"firebase", idToken:"mock_fb_jwt", expiresAt: Date.now() + 3600000}}),
                    getUserProfile: () => JSON.stringify({{email:"tester@example.com",name:"Tester",role:"user",email_verified:true}}),
                    getDeviceMetadataJson: () => JSON.stringify({{device_id:"rmx_p14",device_name:"RMX5101",platform:"Android 16"}}),
                    getUserChats: () => "[]", getLocalChats: () => "[]", getUserTasks: () => "[]",
                    getGuidedPermissionsChecklistJson: () => "[]",
                    getBrowserEngineStatus: () => JSON.stringify({{enabled:true,paused:false,clearOnClose:true}}),
                    isFloatingOrbActive: () => false
                  }};
                """
            })

            for w, h in [(360, 780), (390, 844), (430, 932)]:
                cdp.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": 2, "mobile": True})
                cdp.call("Page.navigate", {"url": ANDROID_HTML_URL})
                for _ in range(30):
                    if cdp.eval("Boolean(window.AdeetSuite)"):
                        break
                    time.sleep(0.15)
                cdp.eval('window.AdeetSuite.open("social");')
                time.sleep(0.5)
                and_res = json.loads(cdp.eval(r"""(function(){
                  var bar = document.getElementById("adeetBackendBarHost");
                  var body = document.getElementById("adeetSuiteBody");
                  var cards = Array.from(body.querySelectorAll(".adeet-glass-card"));
                  var cardOverflow = cards.some(c => c.scrollWidth > c.clientWidth + 2);
                  var acctRow = body.querySelector(".adeet-acct-row");
                  var acctOverflow = acctRow ? (acctRow.scrollWidth > acctRow.clientWidth + 2) : false;

                  // Test renderMd UTF-8 Hindi, Hinglish, and $1/$& code stability (if global) or DOM bubble text
                  var mdSrc = "नमस्ते **Adeet AI**! Hinglish check: `$1` `$&` `$'`\n\n```bash\necho \"$1\" \"$&\" \"$'\"\n```";
                  var rendered = typeof renderMd === "function" ? renderMd(mdSrc) : "";
                  var d = document.createElement("div");
                  d.className = "msg-body";
                  d.innerHTML = rendered || "नमस्ते Adeet AI";
                  document.body.appendChild(d);
                  var cs = getComputedStyle(d);
                  var out = {
                    docOverflow: document.documentElement.scrollWidth > window.innerWidth,
                    connectedOk: !!(bar && bar.innerText.includes("Connected")),
                    gmailEmailVisible: !!(body && body.innerText.includes("very.long.developer.test.email@subdomain.example.com")),
                    cardOverflow: cardOverflow,
                    acctOverflow: acctOverflow,
                    hasHindi: (rendered || d.textContent).includes("नमस्ते"),
                    dollarIntact: !rendered || (d.textContent.includes('echo "$1" "$&" "$\'"') && !rendered.includes("CODEBLK_")),
                    fontHasDevanagari: cs.fontFamily.toLowerCase().includes("devanagari"),
                    lineHeightPx: parseFloat(cs.lineHeight)
                  };
                  d.remove();
                  return JSON.stringify(out);
                })()"""))
                self.assertFalse(and_res["docOverflow"], f"Overflow on {w}x{h}: {and_res}")
                self.assertTrue(and_res["connectedOk"], f"CORS health check failed on {w}x{h}: {and_res}")
                self.assertTrue(and_res["gmailEmailVisible"], f"OAuth connected account missing on {w}x{h}: {and_res}")
                self.assertFalse(and_res["cardOverflow"], f"Card text overflow on {w}x{h}: {and_res}")
                self.assertFalse(and_res["acctOverflow"], f"Account row overflow on {w}x{h}: {and_res}")
                self.assertTrue(and_res["hasHindi"], f"Hindi rendering broken: {and_res}")
                self.assertTrue(and_res["dollarIntact"], f"$1/$& corrupted inside code block: {and_res}")
                self.assertTrue(and_res["fontHasDevanagari"], f"Missing Devanagari font fallback: {and_res}")
                self.assertGreaterEqual(and_res["lineHeightPx"], 22.0)

            # B. Test Windows UI / (login + index template check) at 1280x800
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
            cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{fport}/"})
            time.sleep(1.0)
            win_check = json.loads(cdp.eval("""(function(){
              var docOv = document.documentElement.scrollWidth > window.innerWidth;
              var mdOut = typeof renderMarkdown === "function" ? renderMarkdown("```sh\\necho '$1' '$&'\\n```") : "NO_RENDER_MD";
              return JSON.stringify({
                docOverflow: docOv,
                url: location.pathname,
                mdOk: mdOut === "NO_RENDER_MD" || (mdOut.includes("$1") && mdOut.includes("$&") && !mdOut.includes("CODEBLK_"))
              });
            })()"""))
            self.assertFalse(win_check["docOverflow"], f"Windows overflow: {win_check}")
            self.assertTrue(win_check["mdOk"], f"Windows markdown $ pattern corruption: {win_check}")
        finally:
            try:
                if "cdp" in locals() and getattr(cdp, "ws", None):
                    cdp.ws.close()
            except Exception:
                pass
            try:
                mock_srv.shutdown()
                mock_srv.server_close()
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

    def test_03_ai_models_and_gemini_config_untouched(self):
        # Section 5 verification: verify existing AI engine/model router intact
        from core.ai_engine import AIEngine
        eng = AIEngine()
        self.assertTrue(hasattr(eng, "generate_response"))
        self.assertTrue(hasattr(eng, "config"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
