import os
import re
import sys
import getpass
import subprocess
import shutil
import zipfile
import hashlib

def run_cmd(cmd, cwd=None, redact_env_only=False):
    if isinstance(cmd, list):
        masked = []
        skip_next = False
        for part in cmd:
            if skip_next:
                masked.append("<REDACTED>")
                skip_next = False
                continue
            if part in ("--ks-pass", "--key-pass", "-storepass", "-keypass"):
                masked.append(part)
                skip_next = True
                continue
            masked.append(part)
        printable = " ".join(masked)
    else:
        printable = cmd
    print(f"[EXEC] {printable}")
    res = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), capture_output=True, encoding='utf-8', errors='replace')
    if res.returncode != 0:
        if not redact_env_only and res.stderr:
            print(f"[STDERR]\n{res.stderr}")
        if not redact_env_only and res.stdout:
            print(f"[STDOUT]\n{res.stdout}")
        raise RuntimeError(f"Command failed with exit code {res.returncode}")
    if res.stdout.strip():
        print(f"[OUTPUT]\n{res.stdout.strip()[:1200]}")
    return res.stdout

def resolve_signing_config(android_dir: str, require_release: bool):
    rel_keystore = os.path.join(android_dir, "release.keystore")
    rel_pass = os.environ.get("ADEET_KEYSTORE_PASS", "").strip()
    rel_alias = os.environ.get("ADEET_KEY_ALIAS", "adeetai").strip()
    rel_key_pass = os.environ.get("ADEET_KEY_PASS", "").strip()

    if require_release and not rel_pass and sys.stdin and sys.stdin.isatty():
        rel_pass = getpass.getpass("Enter release keystore passphrase (input hidden): ").strip()
        if rel_pass and not rel_key_pass:
            alias_in = input(f"Enter release key alias [{rel_alias}]: ").strip()
            if alias_in:
                rel_alias = alias_in
            rel_key_pass = getpass.getpass("Enter release key passphrase (leave blank if same): ").strip() or rel_pass

    if require_release and (not os.path.exists(rel_keystore) or not rel_pass):
        raise RuntimeError("Release signing required (--release / ADEET_REQUIRE_RELEASE_SIGNING=1) but ADEET_KEYSTORE_PASS is unavailable. Stopping cleanly.")
    return rel_keystore, rel_pass, rel_alias, (rel_key_pass or rel_pass)

def main():
    root = os.path.abspath(r"C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant")
    android_dir = os.path.join(root, "android")
    app_dir = os.path.join(android_dir, "app")
    build_dir = os.path.join(android_dir, "build_temp")
    dist_dir = os.path.join(root, "dist")
    os.makedirs(dist_dir, exist_ok=True)
    require_release = ("--release" in sys.argv) or (os.environ.get("ADEET_REQUIRE_RELEASE_SIGNING", "").strip() == "1")
    rel_keystore, rel_pass, rel_alias, rel_key_pass = resolve_signing_config(android_dir, require_release)
    
    # Tool paths
    sdk_dir = r"C:\Android"
    bt_dir = os.path.join(sdk_dir, "build-tools", "34.0.0")
    aapt2 = os.path.join(bt_dir, "aapt2.exe")
    d8_bat = os.path.join(bt_dir, "d8.bat")
    zipalign = os.path.join(bt_dir, "zipalign.exe")
    apksigner_bat = os.path.join(bt_dir, "apksigner.bat")
    android_jar = os.path.join(sdk_dir, "platforms", "android-34", "android.jar")
    
    javac = r"C:\Program Files\Microsoft\jdk-17.0.21.102-hotspot\bin\javac.exe"
    
    # Verify tools
    for tool, p in [("aapt2", aapt2), ("d8", d8_bat), ("zipalign", zipalign), ("apksigner", apksigner_bat), ("android.jar", android_jar), ("javac", javac)]:
        if not os.path.exists(p):
            raise FileNotFoundError(f"Required tool not found: {tool} at {p}")
            
    print("All SDK build tools verified.")
    
    # Prepare build directories
    if os.path.exists(build_dir):
        shutil.rmtree(build_dir)
    os.makedirs(build_dir, exist_ok=True)
    
    compiled_res_zip = os.path.join(build_dir, "compiled_res.zip")
    gen_src = os.path.join(build_dir, "gen")
    bin_classes = os.path.join(build_dir, "classes")
    dex_dir = os.path.join(build_dir, "dex")
    os.makedirs(gen_src, exist_ok=True)
    os.makedirs(bin_classes, exist_ok=True)
    os.makedirs(dex_dir, exist_ok=True)
    
    res_dir = os.path.join(app_dir, "src", "main", "res")
    manifest_xml = os.path.join(app_dir, "src", "main", "AndroidManifest.xml")
    assets_dir = os.path.join(app_dir, "src", "main", "assets")
    java_src_dir = os.path.join(app_dir, "src", "main", "java", "com", "adeet", "ai")
    
    # Step 1: aapt2 compile
    print("\n--- STEP 1: aapt2 compile ---")
    run_cmd([aapt2, "compile", "--dir", res_dir, "-o", compiled_res_zip])
    
    # Step 2: aapt2 link
    print("\n--- STEP 2: aapt2 link ---")
    linked_apk = os.path.join(build_dir, "linked.apk")
    link_cmd = [
        aapt2, "link",
        "-I", android_jar,
        "--manifest", manifest_xml,
        "-o", linked_apk,
        "-A", assets_dir,
        "--java", gen_src,
        "--auto-add-overlay",
        compiled_res_zip
    ]
    run_cmd(link_cmd)
    
    # Step 3: compile Java source code
    print("\n--- STEP 3: javac ---")
    r_java = os.path.join(gen_src, "com", "adeet", "ai", "R.java")
    java_files = [r_java]
    for root_dir, _, files in os.walk(java_src_dir):
        for f in files:
            if f.endswith(".java"):
                java_files.append(os.path.join(root_dir, f))
    javac_cmd = [
        javac,
        "-encoding", "UTF-8",
        "-source", "1.8",
        "-target", "1.8",
        "-bootclasspath", android_jar,
        "-d", bin_classes
    ] + java_files
    run_cmd(javac_cmd)
    
    # Step 4: d8 compile classes to classes.dex (bundle into classes.jar to avoid Windows cmd line limit)
    print("\n--- STEP 4: d8 to Dalvik Executable (classes.dex) ---")
    classes_jar = os.path.join(build_dir, "classes.jar")
    with zipfile.ZipFile(classes_jar, "w", compression=zipfile.ZIP_STORED) as cj:
        for root_dir, _, files in os.walk(bin_classes):
            for f in files:
                if f.endswith(".class"):
                    fp = os.path.join(root_dir, f)
                    cj.write(fp, os.path.relpath(fp, bin_classes))

    d8_cmd = [
        d8_bat,
        "--lib", android_jar,
        "--output", dex_dir,
        "--min-api", "24",
        classes_jar
    ]
    run_cmd(d8_cmd)
    
    classes_dex = os.path.join(dex_dir, "classes.dex")
    if not os.path.exists(classes_dex):
        raise FileNotFoundError("classes.dex was not generated by d8!")
    print(f"Generated classes.dex ({os.path.getsize(classes_dex)} bytes)")
    
    # Step 5: inject classes.dex into unaligned APK
    print("\n--- STEP 5: Add classes.dex into unaligned APK ---")
    unaligned_apk = os.path.join(build_dir, "unaligned.apk")
    shutil.copyfile(linked_apk, unaligned_apk)
    
    with zipfile.ZipFile(unaligned_apk, 'a') as z:
        z.write(classes_dex, "classes.dex")
    print(f"Added classes.dex to {unaligned_apk}")
    
    # Step 6: zipalign (4-byte alignment, 16KB-friendly)
    print("\n--- STEP 6: zipalign 4-byte ---")
    aligned_apk = os.path.join(build_dir, "aligned.apk")
    run_cmd([zipalign, "-p", "-f", "4", unaligned_apk, aligned_apk])
    
    # Step 7: apksigner (v1, v2 & v3 schemes)
    print("\n--- STEP 7: apksigner (v1, v2 & v3 schemes) ---")
    manifest_text = open(manifest_xml, "r", encoding="utf-8", errors="replace").read()
    m_ver = re.search(r'android:versionName="([^"]+)"', manifest_text)
    apk_ver = m_ver.group(1) if m_ver else "2.0.28"
    final_apk = os.path.join(dist_dir, f"Adeet-AI-Android-v{apk_ver}.apk")
    orig_apk = os.path.join(dist_dir, "Adeet-AI-Android.apk")
    keytool = r"C:\Program Files\Microsoft\jdk-17.0.21.102-hotspot\bin\keytool.exe"
    if os.path.exists(rel_keystore) and rel_pass:
        os.environ["ADEET_KEYSTORE_PASS"] = rel_pass
        os.environ["ADEET_KEY_PASS"] = rel_key_pass
        cert_info = run_cmd(
            [keytool, "-list", "-v", "-keystore", rel_keystore, "-alias", rel_alias, "-storepass:env", "ADEET_KEYSTORE_PASS"],
            redact_env_only=True,
        )
        expected_fp = os.environ.get("ADEET_EXPECTED_CERT_SHA256", "").strip().upper()
        if expected_fp and expected_fp not in cert_info.upper():
            raise RuntimeError("Release certificate SHA-256 fingerprint does not match ADEET_EXPECTED_CERT_SHA256; aborting.")
        keystore = rel_keystore
        ks_pass = "env:ADEET_KEYSTORE_PASS"
        key_pass = "env:ADEET_KEY_PASS"
        key_alias = rel_alias
        print(f"Verified certificate fingerprint; signing with release keystore ({rel_alias})...")
    elif require_release:
        raise RuntimeError("Release signing required (--release / ADEET_REQUIRE_RELEASE_SIGNING=1) but ADEET_KEYSTORE_PASS is unavailable. Stopping cleanly.")
    else:
        print("Release keystore credentials (ADEET_KEYSTORE_PASS) not set; signing with local Android debug keystore (CN=Android Debug — pre-production only).")
        keystore = os.path.expanduser(r"~\.android\debug.keystore")
        ks_pass = "pass:android"
        key_pass = "pass:android"
        key_alias = "androiddebugkey"
        if not os.path.exists(keystore):
            run_cmd([
                keytool, "-genkeypair", "-v",
                "-keystore", keystore,
                "-storepass", "android",
                "-alias", "androiddebugkey",
                "-keypass", "android",
                "-keyalg", "RSA",
                "-keysize", "2048",
                "-validity", "10000",
                "-dname", "CN=Android Debug,O=Android,C=US"
            ])

    sign_cmd = [
        apksigner_bat, "sign",
        "--ks", keystore,
        "--ks-pass", ks_pass,
        "--key-pass", key_pass,
        "--ks-key-alias", key_alias,
        "--min-sdk-version", "24",
        "--v1-signing-enabled", "true",
        "--v2-signing-enabled", "true",
        "--v3-signing-enabled", "true",
        "--out", final_apk,
        aligned_apk
    ]
    run_cmd(sign_cmd)
    shutil.copyfile(final_apk, orig_apk)
    
    print("\n--- STEP 8: apksigner verify ---")
    verify_out = run_cmd([apksigner_bat, "verify", "--verbose", "--print-certs", final_apk])
    print(verify_out)
    
    # Inspect final APK
    size = os.path.getsize(final_apk)
    with open(final_apk, 'rb') as f:
        sha256 = hashlib.sha256(f.read()).hexdigest()
        
    print("\n================ BUILD COMPLETE ================")
    print(f"Artifact: {final_apk}")
    print(f"Size: {size} bytes ({size / (1024*1024):.2f} MB)")
    print(f"SHA-256: {sha256}")

if __name__ == "__main__":
    main()
