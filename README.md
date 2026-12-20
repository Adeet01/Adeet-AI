# Adeet AI — Standalone Cross-Platform AI Assistant

Adeet AI is an independent, privacy-first personal AI assistant engineered to operate standalone on **Windows**, **Android**, **macOS**, and **iPhone (iOS)** without requiring a central Adeet cloud server or another Adeet device to be online.

## Core Architecture Guarantees
- **Standalone Runtimes:** Each platform runs natively with its own local storage, memory, and settings.
- **Provider Priority:** Deterministic sequential fallback across **Google Gemini (Primary) -> Groq (Fallback 1) -> OpenAI (Fallback 2)**, plus local Ollama (`qwen2.5-coder:3b`) on Windows.
- **Per-User Key Isolation:** API keys are stored per authenticated user using platform-native encryption (AES-256-GCM / EncryptedSharedPreferences / Apple Keychain) with zero shared owner fallback keys.

## Repository Layout
- `windows/` — Existing Python + Flask + PyQt6 desktop application (`v2.1.2` Setup & Portable builds)
- `android/` — Existing native Android Kotlin/Java + WebView application (`v2.0.31` release signed; `v2.1.0` source ready)
- `apple/` — Native Swift 6 + SwiftUI modular packages & apps (`com.adeet.ai.macos` & `com.adeet.ai.ios`)
- Root web files (`index.html`, `download.html`, `netlify.toml`, `netlify/`) — Official Adeet AI website (`https://adeet-ai-official.netlify.app/`)
- `releases/` — Verified release notes & SHA-256 checksums (`SHA256SUMS.txt`)
- `documentation/` — Multi-platform architecture specifications and parity checklists

## Platform Status
| Platform | Latest Version / State | Notes |
| --- | --- | --- |
| Windows | `v2.1.2` Built & Verified (50/50 pytest pass) | Setup `.exe` & Portable `.zip` SHA-256 in `releases/SHA256SUMS.txt` |
| Android | `v2.0.31` Release Signed / `v2.1.0` Source Ready | Production cert verified; Play Store not yet published |
| macOS | Swift 6 + SwiftUI Source Complete (`1.0.0`) | Requires macOS + Xcode 16+ for `.app` / `.dmg` build |
| iPhone | Swift 6 + SwiftUI Source Complete (`1.0.0`) | Requires macOS + Xcode + Apple signing for TestFlight / App Store |
