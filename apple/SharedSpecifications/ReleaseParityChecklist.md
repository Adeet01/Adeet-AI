# Adeet AI — Multi-Platform Feature & Architecture Parity Checklist

| Capability | Windows (`v2.1.2`) | Android (`v2.0.31` / `v2.1.0` source) | macOS (`SwiftUI 1.0` source) | iPhone / iOS (`SwiftUI 1.0` source) |
| --- | --- | --- | --- | --- |
| Standalone Runtime (No central Adeet server) | Python + Flask + PyQt6 | Android Kotlin + WebView | Native Swift 6 + SwiftUI | Native Swift 6 + SwiftUI |
| Provider Order (`Gemini -> Groq -> OpenAI`) | Implemented & tested | Implemented & tested | Implemented in `ProviderOrchestrator` | Implemented in `ProviderOrchestrator` |
| Per-User Encrypted Key Isolation | AES-256-GCM vault | EncryptedSharedPrefs + Firebase UID | Keychain scoped by `userId` | Keychain scoped by `userId` |
| Zero Owner Fallback Key Guarantee | Enforced (`USER_API_KEY_REQUIRED`) | Enforced | Enforced (`AdeetProviderError`) | Enforced (`AdeetProviderError`) |
| Universal Cross-Provider Local Memory | SQLite + ChromaDB (`adeet_memory.db`) | On-device persistence | Application Support JSON/SQLite store | Application Support JSON/SQLite store |
| 7 Personality Modes | Implemented | Implemented | Implemented (`PersonalityMode`) | Implemented (`PersonalityMode`) |
| Voice Input / Output | Faster-Whisper + Edge/SAPI | SpeechRecognizer + Android TTS | `SFSpeechRecognizer` + `AVSpeechSynthesizer` | `SFSpeechRecognizer` + `AVSpeechSynthesizer` |
| Desktop / OS Automation | Virtual Cursor + UIA + Floating Bar | Accessibility + Floating Overlay | Accessibility / `NSWorkspace` (opt-in) | App Intents / Sandboxed actions |
| Build & Release Binary Status | Setup `.exe` + Portable `.zip` built & hashed | `v2.0.31` signed; `v2.1.0` awaits release pass | Source ready; Xcode/Mac needed for `.dmg` | Source ready; Xcode/Mac needed for `.ipa` |
