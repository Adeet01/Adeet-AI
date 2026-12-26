# Adeet AI

**Adeet Kumar** — Founder & Creator of Adeet AI  
**Official Website:** https://adeet-ai-official.netlify.app/  
**GitHub Repository:** https://github.com/Adeet01/Adeet-AI  

Adeet AI is an independent AI assistant project designed to bring intelligent assistance, productivity, and useful AI capabilities across supported platforms.

---

## Core Architecture & Features

- **Independent Platform Runtimes:** Each supported platform stores its own local database, conversation history, settings, and encrypted credentials on the user's device without requiring another Adeet device or central Adeet cloud server to stay online.
- **Deterministic AI Provider Priority:** Sequential fallback across **Google Gemini (Primary) -> Groq (Fallback 1) -> OpenAI (Fallback 2)** using user-configured API keys, plus optional local **Ollama (`qwen2.5-coder:3b`)** inference on Windows.
- **Per-User Key Isolation:** API keys and OAuth tokens are isolated per authenticated user using platform-native encryption (AES-256-GCM / Windows DPAPI, Android KeyStore / EncryptedSharedPreferences, and Apple Keychain) with zero shared fallback keys.
- **Windows Desktop Capabilities:** Python + Flask + PyQt6 desktop HUD, Faster-Whisper local speech-to-text, neural voice playback + offline SAPI fallback, Adeet Dots, Computer Use virtual cursor & UIA automation, isolated code execution sandbox, and persistent universal memory.
- **Android Capabilities:** Native Java + WebView + SQLite application with Google Sign-In, per-user encrypted API key settings, 7 personality modes, voice playback, and image/document attachments.
- **Web Companion & Release Portal:** Official website, release registry, SHA-256 download verifier, and serverless API endpoints at https://adeet-ai-official.netlify.app/.

---

## Supported Platforms & Latest Verified Versions

| Platform | Hosted Public Release | Latest Local Build / Source State | Notes |
| --- | --- | --- | --- |
| **Windows (x64)** | `v2.0.1` (`Adeet-AI-Setup-v2.0.1.exe`) | `v2.1.2` Setup `.exe` & Portable `.zip` built & verified locally | `v2.1.2` GitHub Release asset upload pending |
| **Android (7.0+)** | `v2.0.2` (`Adeet-AI-Android-v2.0.2.apk`, `versionCode 3`) | Local older signed build: `v2.0.31` (`versionCode 32`); `v2.1.0` (`versionCode 33`) blocked | Android `v2.0.31` is an older locally signed pre-Stage-3A release. Android `v2.1.0` is blocked pending Stage 3A.4 independent audit, fresh build/signing, and physical-device validation. |
| **macOS (15.0+)** | Not published | Swift 6 + SwiftUI source complete (`apple/macOS`) | Requires macOS + Xcode 16+ for `.app` / `.dmg` |
| **iPhone / iOS (17.0+)** | Not published | Swift 6 + SwiftUI source complete (`apple/iOS`) | Requires macOS + Xcode + Apple signing for TestFlight / App Store |

---

## Windows Download & Installation

### 1. Official Hosted Stable Installer (`v2.0.1`)
- Download directly from the official site or GitHub Releases:
  - Website Download API: https://adeet-ai-official.netlify.app/api/releases/download/Adeet-AI-Setup-v2.0.1.exe
  - GitHub Release (`v2.0.1`): https://github.com/Adeet01/Adeet-AI/releases/tag/v2.0.1
- File size: `255,022,902` bytes (`243.2 MB`)
- SHA-256: `9e43812641e39a7290c1df9c2d879494f85bc2504fbf57ff240b5069c221db3f`

### 2. Latest Built & Verified Local Windows Packages (`v2.1.2` — Pending Release Asset Upload)
- **Setup Installer:** `Adeet-AI-Setup-v2.1.2.exe` (`285,881,631` bytes)
  - SHA-256: `6a658a23ca603f62c11ec3b6f4dd7f462286466550e3b7c7a40e81504b31fe03`
- **Portable Archive:** `Adeet-AI-Portable-v2.1.2-win64.zip` (`419,988,065` bytes)
  - SHA-256: `65dbec0d3ec56522853fe1f06f932db6509cb0237eaedbbb94a8996aa6fb7370`

### 3. Verify & Install on Windows
Verify the SHA-256 digest in PowerShell before running any installer:

```powershell
Get-FileHash -Algorithm SHA256 .\Adeet-AI-Setup-v2.0.1.exe
```

Run the Setup installer and follow the installation prompts, or extract the Portable ZIP (when `v2.1.2` assets are published) and launch `AdeetAI.exe`.

---

## Android Download & Installation

### Official Hosted Production APK (`v2.0.2`)
- Website Download API: https://adeet-ai-official.netlify.app/api/releases/download/Adeet-AI-Android-v2.0.2.apk
- GitHub Release (`v2.0.2-android`): https://github.com/Adeet01/Adeet-AI/releases/tag/v2.0.2-android
- Package ID: `com.adeet.ai` (`versionCode 3`, `minSdk 24`, `targetSdk 34`)
- File size: `2,914,108` bytes (`2.78 MB`)
- SHA-256: `57cfe56b2c0f20433bb219344b9c3fcd90c04386502a8e778744ba6574f75dd0`
- Signing Certificate SHA-256: `e5b74c3cebe935684cf17ecc04365ee084af432ff41200ad8844cadc152ab4e8`

### Local Older Signed Build (`v2.0.31`)
- Filename: `Adeet-AI-Android-v2.0.31.apk` (`versionCode 32`, `3,792,608` bytes)
- SHA-256: `ff9dfcab9915ce743f97680ab813a5dc44ab2f66822644ea6898021661b4258b`
- Status: **Android v2.0.31 is an older locally signed pre-Stage-3A release. It is not the latest verified Android release and is not the recommended current download.**

### Android `v2.1.0` Status
- Blocked pending Stage 3A.4 independent audit, fresh build/signing, and physical-device validation. Do not distribute earlier local `v2.1.0` builds.

### Installation Steps (Android)
1. Download the verified `.apk` from the official release link above and verify its SHA-256 checksum.
2. Open the `.apk` file on Android 7.0+ and allow **Install unknown apps** for your browser or file manager if prompted.
3. Google Play Store distribution is not published.

---

## Privacy & Security

- Per-user API key vaults isolate user credentials across accounts (`AES-256-GCM` on Windows, `Android KeyStore` on Android, `Keychain` on Apple).
- Optional Google OAuth integrations (Gmail, YouTube) use single-use `state` and PKCE (`S256`) and obey Google API Services User Data Policy Limited Use requirements.
- **Important Android Security Notice:** Android `v2.0.31` is an older locally signed pre-Stage-3A release. It is not the latest verified Android release and is not the recommended current download. Android `v2.1.0` (`versionCode 33`) is blocked pending Stage 3A.4 independent audit, fresh build/signing, and physical-device validation. Do not distribute un-audited `v2.1.0` builds.
- Never commit `.env`, API keys, keystores, signing certificates, or user SQLite databases.

---

## Official Links, Legal & Contact

- **Official Website:** https://adeet-ai-official.netlify.app/
- **About Adeet AI & Adeet Kumar:** https://adeet-ai-official.netlify.app/about
- **Downloads:** https://adeet-ai-official.netlify.app/download
- **Version History:** https://adeet-ai-official.netlify.app/versions
- **Changelog:** https://adeet-ai-official.netlify.app/changelog
- **Privacy Policy:** https://adeet-ai-official.netlify.app/privacy
- **Terms of Service:** https://adeet-ai-official.netlify.app/terms
- **Contact & Security Disclosures:** https://adeet-ai-official.netlify.app/contact

---

## Known Limitations

- Windows `v2.1.2` binaries (`Adeet-AI-Setup-v2.1.2.exe` and `Adeet-AI-Portable-v2.1.2-win64.zip`) are built and verified locally, but GitHub Release asset upload for tag `v2.1.2` is pending.
- Hosted Android release is `v2.0.2`. Android `v2.0.31` is an older locally signed pre-Stage-3A release (not the latest verified Android release and not recommended for current download); Android `v2.1.0` is blocked pending Stage 3A.4 independent audit, fresh build/signing, and physical-device validation.
- macOS and iPhone native SwiftUI apps compile in source/CI configuration, but signed `.dmg`, `.ipa`, TestFlight, and App Store builds require macOS hardware with Xcode and Apple Developer signing.

---

## Release History

- **`v2.1.2` (Windows — Built Dec 20, 2026; tag created, binary upload pending):** Setup `.exe` and Portable `.zip` with Adeet Dots, Computer Use virtual cursor, local Ollama `qwen2.5-coder:3b`, universal persistent memory, and per-user AES-256-GCM keys.
- **`v2.0.31` (Android — Signed Dec 17, 2026; older locally signed pre-Stage-3A build):** Not the latest verified Android release and not the recommended current download.
- **`v2.0.2` (Android — Published Dec 5, 2026; hosted on GitHub Releases):** Production-signed Android APK (`versionCode 3`) with 7-mode personality switcher and neural voice playback.
- **`v2.0.1` (Windows — Published Dec 4, 2026; hosted on GitHub Releases):** Windows x64 Setup installer with API reliability fixes, streaming neural voice, and Creator release controls.
- **`v2.0.0` (Windows & Android — Published Dec 4, 2026):** Windows x64 virtual cursor/voice upgrade and Android mobile client.
- **`v1.0.0` (Windows — Published Nov 26–27, 2026):** Initial Windows x64 production release.
