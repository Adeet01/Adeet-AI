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

sys.path.insert(0, r"C:\Users\ADEET\.gemini\antigravity\brain\5e199035-ab25-40fb-8699-13c03d3361cb\scratch")
from test_ui_live_chrome import SimpleCDP, EDGE_EXE, ANDROID_HTML_URL


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class TestPhase11CrossPlatformGlassUI(unittest.TestCase):
    def test_windows_and_android_glass_ui_and_suite_modal(self):
        if not os.path.exists(EDGE_EXE):
            self.skipTest("Microsoft Edge not found for CDP UI test")
        fport = free_port()
        cport = free_port()
        import main
        threading.Thread(target=lambda: main.app.run(host="127.0.0.1", port=fport, use_reloader=False), daemon=True).start()
        for _ in range(30):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{fport}/login", timeout=1)
                break
            except Exception:
                time.sleep(0.2)

        udir = tempfile.mkdtemp(prefix="adeet_cdp_")
        proc = subprocess.Popen(
            [EDGE_EXE, f"--remote-debugging-port={cport}", f"--user-data-dir={udir}", "--headless=new", "--disable-gpu", "--no-first-run", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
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
            self.assertIsNotNone(ws_url, "Edge CDP debug target failed to initialize")
            cdp = SimpleCDP(ws_url)
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")

            # 1. Windows desktop /login @ 1280x800
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
            cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{fport}/login"})
            time.sleep(1.2)
            win_info = json.loads(cdp.eval(
                "JSON.stringify({overflow: document.documentElement.scrollWidth > window.innerWidth, glassCss: Array.from(document.styleSheets).some(s=>(s.href||'').includes('adeet_glass.css')), title: document.title})"
            ))
            self.assertFalse(win_info["overflow"])
            self.assertTrue(win_info["glassCss"])

            # 2. Android WebView www/index.html @ 390x844 mobile
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 2, "mobile": True})
            cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": """
              window.AdeetNative = {
                isAndroidDevice: () => true,
                getBackendUrl: () => "",
                getUserProfile: () => JSON.stringify({email:"test@example.com",name:"Tester",role:"user",email_verified:true}),
                getSessionToken: () => "",
                getDeviceMetadataJson: () => JSON.stringify({device_id:"and_test",device_name:"RMX5101",platform:"Android 16"}),
                getUserChats: () => "[]", getLocalChats: () => "[]", getUserTasks: () => "[]",
                getGuidedPermissionsChecklistJson: () => JSON.stringify([{key:"microphone",title:"Microphone",explanation:"Voice",granted:true}]),
                getBrowserEngineStatus: () => JSON.stringify({enabled:true,paused:false,clearOnClose:true}),
                isFloatingOrbActive: () => false
              };
            """})
            cdp.call("Page.navigate", {"url": ANDROID_HTML_URL})
            time.sleep(1.5)
            and_info = json.loads(cdp.eval("""(function(){
              var mounted = !!(window.AdeetSuite && document.getElementById("btnOpenAdeetSuite"));
              if (mounted) window.AdeetSuite.open("android");
              var modalOpen = mounted && !document.getElementById("adeetSuiteBackdrop").classList.contains("hidden");
              var cardCount = document.querySelectorAll("#adeetSuiteBody .adeet-glass-card").length;
              return JSON.stringify({
                overflow: document.documentElement.scrollWidth > window.innerWidth,
                glassCss: Array.from(document.styleSheets).some(s=>(s.href||"").includes("adeet_glass.css")),
                mounted: mounted, modalOpen: modalOpen, cardCount: cardCount
              });
            })()"""))
            self.assertFalse(and_info["overflow"])
            self.assertTrue(and_info["glassCss"])
            self.assertTrue(and_info["mounted"])
            self.assertTrue(and_info["modalOpen"])
            self.assertGreaterEqual(and_info["cardCount"], 3)
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                pass
            shutil.rmtree(udir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
