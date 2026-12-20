# Adeet AI — Apple Real-Device Smoke Test & Distribution Guide

> **Prerequisites (Not Yet Present)**: Apple Developer Program enrollment (annual membership, no billing configured), Developer ID / Distribution certificates, Provisioning Profiles, AppIcon asset catalog (`1024x1024` + macOS `.icns`), and physical Mac / iPhone hardware.

---

## 1. Real-Mac Smoke-Test Checklist (`com.adeet.ai.macos`)
1. Download the **Developer ID signed & notarized** `AdeetAI-macOS-signed.dmg` from a future release.
2. Run Gatekeeper verification locally before opening:
   ```bash
   ./apple/release/verify_macos_gatekeeper.sh /Volumes/Adeet\ AI/AdeetAI.app AdeetAI-macOS-signed.dmg
   ```
3. Drag `AdeetAI.app` to `/Applications` and launch without right-click Gatekeeper bypass.
4. Confirm main `NavigationSplitView` window opens, `MenuBarExtra` ("Adeet AI") renders Quick Bar, and Settings (`Cmd+,`) opens cleanly.
5. Verify **Per-User Keychain Isolation** (`com.adeet.ai.macos.apikeys`):
   - Save a real Gemini key -> mask renders as `AIza...xxxx` -> quit app (`Cmd+Q`) -> relaunch -> confirm key remains configured without prompting for plaintext re-entry.
   - Switch account ID in Settings -> confirm separate Keychain bucket & empty chat history -> switch back -> verify previous history & preferences (`selectedMode`, `providerPreference`, `voiceOutputEnabled`) restored.
6. Verify **Live Provider Fallback**: Send prompt with Gemini key valid -> verify reply -> temporarily test Groq fallback order -> confirm `Served by Groq`.
7. Verify **Hardware Mic & Speech**: Click `Check Permissions` -> confirm macOS Microphone & Speech Recognition system prompts trigger cleanly (`NSMicrophoneUsageDescription`, `NSSpeechRecognitionUsageDescription`). Test `AVSpeechSynthesizer` playback & `Stop Voice`.
8. Verify **Desktop Control Opt-In**: Leave `Desktop Control` OFF -> verify automation refuses; toggle ON -> test explicit launch prompt & `NSAppleEventsUsageDescription`.

---

## 2. Real-iPhone TestFlight Smoke-Test Checklist (`com.adeet.ai.ios`)
*(Requires signed `.ipa` uploaded to TestFlight via `.github/workflows/apple-ios-testflight-release.yml`; cannot be performed on iOS Simulator.)*
1. Install build from TestFlight on physical iPhone (`iOS 17.0+`).
2. Verify app launch, `Chat` / `Dots` / `Settings` tabs, Dynamic Type / VoiceOver accessibility labels, and Portrait/Landscape orientation.
3. Verify offline clock (`"What time is it?"`) works in Airplane Mode and remote prompts return explicit offline error without fabricating AI output.
4. Save real Gemini/Groq/OpenAI keys in Settings -> force-quit iPhone app -> relaunch -> verify Keychain (`com.adeet.ai.ios.apikeys`) and conversation persistence survive restart.
5. Verify hardware `AVAudioSession` playback through iPhone speaker & Bluetooth headset, plus hardware Microphone & Speech Recognition prompt flow.
6. Confirm zero dependency on Windows PC or macOS host being powered on.
