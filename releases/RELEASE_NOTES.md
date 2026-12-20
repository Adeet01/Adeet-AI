# Adeet AI Multi-Platform Release Manifest (December 20, 2026)

## 1. Windows (`v2.1.2`) — Built & Verified Locally
- **Installer:** `Adeet-AI-Setup-v2.1.2.exe` (`285,881,631` bytes)
  - SHA-256: `6a658a23ca603f62c11ec3b6f4dd7f462286466550e3b7c7a40e81504b31fe03`
- **Portable Archive:** `Adeet-AI-Portable-v2.1.2-win64.zip` (`419,988,065` bytes)
  - SHA-256: `65dbec0d3ec56522853fe1f06f932db6509cb0237eaedbbb94a8996aa6fb7370`
- **Highlights:** Standalone Python + Flask + PyQt6 desktop runtime, Adeet Dots, Computer Use virtual cursor & UIA control, local Ollama `qwen2.5-coder:3b`, universal persistent memory, and AES-256-GCM per-user API key isolation (`Gemini -> Groq -> OpenAI`).
- **Verification:** 50/50 Windows pytest assertions passed (`tests/test_per_user_keys_windows.py`, `test_universal_memory_suite.py`, `tests/test_chat_isolation.py`, `tests/test_phase3_auth_oauth_isolation.py`, `tests/test_phase1_bar_and_phase4_cursor.py`, `tests/test_phase7_handsfree_voice.py`, `tests/test_dots_and_computer_use.py`, `tests/test_universal_app_control.py`, `tests/test_download_website_and_updates.py`).
- **Distribution Note:** Binary upload to GitHub Releases (`Adeet01/Adeet-AI`) requires authenticated GitHub Release upload (`gh` / web UI).

## 2. Android (`v2.0.31` Release Signed / `v2.1.0` Source & Debug Preview)
- **Latest Release-Signed APK:** `Adeet-AI-Android.apk` (`v2.0.31`, `versionCode 32`, `3,792,608` bytes)
  - SHA-256: `ff9dfcab9915ce743f97680ab813a5dc44ab2f66822644ea6898021661b4258b`
  - Signing Certificate SHA-256: `e5b74c3cebe935684cf17ecc04365ee084af432ff41200ad8844cadc152ab4e8`
- **v2.1.0 Build Status:** Source (`versionCode 33`) & debug preview (`Adeet-AI-Android-v2.1.0-debug-preview.apk`, `3,800,872` bytes, SHA-256 `c40c520571692ad8ed97fd19831f17252b474cf64c7b4dec8ea6ee46b64aeef9`) compiled; production release signing requires interactive keystore passphrase via `sign_and_install_v2_1_0.ps1`.
- **Google Play Store:** Not published.

## 3. macOS (`com.adeet.ai.macos`) & iPhone / iOS (`com.adeet.ai.ios`) — Native Swift 6 + SwiftUI Source Complete
- Implemented under `apple/` (`Package.swift`, `project.yml`, `Packages/`, `macOS/`, `iOS/`, `SharedSpecifications/`, `Tests/`).
- Standalone Keychain per-user key isolation (`Gemini -> Groq -> OpenAI` fallback), 7 Personality Modes, Adeet Dots, on-device memory, AVFoundation speech.
- **Blocked on Windows host:** Compiling `.app`/`.dmg`/`.ipa` and TestFlight/App Store distribution require macOS with Xcode 16+, Apple Developer signing certificates, and notarization credentials.
