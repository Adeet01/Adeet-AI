"""
Phase B Regression Suite: Android Secret Storage, Manifest & Network Security Config.
Tests:
1. SecretVaultHelper JVM unit suite (fail-closed encryption, legacy migration, cross-user isolation).
2. Java compilation check of Android WebAppInterface + SecretVaultHelper against android-34.jar (when SDK installed).
3. AndroidManifest.xml backup disabled & cleartext disabled.
4. network_security_config.xml denies global cleartext & restricts loopback HTTP strictly to localhost / 127.0.0.1.
5. WebAppInterface.java & index.html remove unscoped getCloudApiKey/setCloudApiKey exposure.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ANDROID_DIR = REPO_ROOT / "android"
APP_MAIN = ANDROID_DIR / "app" / "src" / "main"
JAVA_DIR = APP_MAIN / "java" / "com" / "adeet" / "ai"
TEST_JAVA_DIR = ANDROID_DIR / "app" / "src" / "test" / "java" / "com" / "adeet" / "ai"
JAVAC_EXE = Path(r"C:\Program Files\Microsoft\jdk-17.0.21.102-hotspot\bin\javac.exe")
JAVA_EXE = Path(r"C:\Program Files\Microsoft\jdk-17.0.21.102-hotspot\bin\java.exe")
ANDROID_JAR = Path(r"C:\Android\platforms\android-34\android.jar")


class TestAndroidSecretStorageSecurity(unittest.TestCase):
    def test_01_manifest_disables_backup_and_global_cleartext(self):
        manifest_path = APP_MAIN / "AndroidManifest.xml"
        tree = ET.parse(manifest_path)
        root = tree.getroot()
        app_el = root.find("application")
        self.assertIsNotNone(app_el)
        ns = "{http://schemas.android.com/apk/res/android}"
        self.assertEqual(app_el.attrib.get(ns + "allowBackup"), "false")
        self.assertEqual(app_el.attrib.get(ns + "usesCleartextTraffic"), "false")
        self.assertEqual(app_el.attrib.get(ns + "networkSecurityConfig"), "@xml/network_security_config")

    def test_02_network_security_config_scopes_cleartext_to_loopback_only(self):
        cfg_path = APP_MAIN / "res" / "xml" / "network_security_config.xml"
        tree = ET.parse(cfg_path)
        root = tree.getroot()
        base = root.find("base-config")
        self.assertIsNotNone(base)
        self.assertEqual(base.attrib.get("cleartextTrafficPermitted"), "false")
        trust_srcs = [c.attrib.get("src") for c in base.findall("./trust-anchors/certificates")]
        self.assertEqual(trust_srcs, ["system"])

        domain_cfgs = root.findall("domain-config")
        self.assertEqual(len(domain_cfgs), 1)
        self.assertEqual(domain_cfgs[0].attrib.get("cleartextTrafficPermitted"), "true")
        domains = {d.text.strip() for d in domain_cfgs[0].findall("domain") if d.text}
        self.assertEqual(domains, {"localhost", "127.0.0.1"})

    def test_03_bridge_removes_plaintext_fallback_and_unscoped_methods(self):
        java_src = (JAVA_DIR / "WebAppInterface.java").read_text(encoding="utf-8")
        self.assertNotIn("getCloudApiKey(", java_src)
        self.assertNotIn("setCloudApiKey(", java_src)
        self.assertNotIn("clearCloudApiKey(", java_src)
        self.assertIn("encryptSecretOrThrow", java_src)
        self.assertIn("getLastSecretStorageError", java_src)
        self.assertNotIn("} catch (Exception e) {\n            return plain;", java_src)

        html_src = (APP_MAIN / "assets" / "www" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("window.AdeetNative.getCloudApiKey", html_src)
        self.assertNotIn("window.AdeetNative.setCloudApiKey", html_src)
        self.assertNotIn("window.AdeetNative.clearCloudApiKey", html_src)
        self.assertIn("getLastSecretStorageError", html_src)

    def test_04_jvm_secret_vault_security_suite(self):
        javac = str(JAVAC_EXE) if JAVAC_EXE.exists() else shutil.which("javac")
        java = str(JAVA_EXE) if JAVA_EXE.exists() else shutil.which("java")
        if not javac or not java:
            self.skipTest("JDK javac/java not found")

        with tempfile.TemporaryDirectory() as tmp:
            res_compile = subprocess.run(
                [
                    javac,
                    "-d",
                    tmp,
                    str(JAVA_DIR / "SecretVaultHelper.java"),
                    str(TEST_JAVA_DIR / "SecretVaultSecurityTest.java"),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_compile.returncode, 0, res_compile.stderr or res_compile.stdout)

            res_run = subprocess.run(
                [java, "-cp", tmp, "com.adeet.ai.SecretVaultSecurityTest"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_run.returncode, 0, res_run.stderr or res_run.stdout)
            self.assertIn("PASS: All 4 Android SecretVaultSecurityTest cases passed.", res_run.stdout)

    def test_05_android_sources_compile_against_sdk(self):
        javac = str(JAVAC_EXE) if JAVAC_EXE.exists() else shutil.which("javac")
        aapt2 = Path(r"C:\Android\build-tools\34.0.0\aapt2.exe")
        if not javac or not ANDROID_JAR.exists() or not aapt2.exists():
            self.skipTest("JDK or Android SDK build-tools/android.jar unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            compiled_res = tmp_path / "compiled_res.zip"
            gen_src = tmp_path / "gen"
            classes_dir = tmp_path / "classes"
            gen_src.mkdir()
            classes_dir.mkdir()

            r1 = subprocess.run(
                [str(aapt2), "compile", "--dir", str(APP_MAIN / "res"), "-o", str(compiled_res)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(r1.returncode, 0, r1.stderr or r1.stdout)

            r2 = subprocess.run(
                [
                    str(aapt2), "link",
                    "-I", str(ANDROID_JAR),
                    "--manifest", str(APP_MAIN / "AndroidManifest.xml"),
                    "-o", str(tmp_path / "linked.apk"),
                    "-A", str(APP_MAIN / "assets"),
                    "--java", str(gen_src),
                    "--auto-add-overlay",
                    str(compiled_res),
                ],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(r2.returncode, 0, r2.stderr or r2.stdout)

            r_java = gen_src / "com" / "adeet" / "ai" / "R.java"
            java_files = [str(r_java)] + sorted(str(p) for p in JAVA_DIR.glob("*.java"))
            res_compile = subprocess.run(
                [
                    javac,
                    "-encoding", "UTF-8",
                    "-source", "1.8",
                    "-target", "1.8",
                    "-bootclasspath", str(ANDROID_JAR),
                    "-d", str(classes_dir),
                    *java_files,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_compile.returncode, 0, res_compile.stderr or res_compile.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
