# Adeet AI — iPhone / iOS Phase 2 QA Report (`com.adeet.ai.ios`)

- **Repository / Commit**: `Adeet01/Adeet-AI` @ `2d0c70a`
- **Workflow / Run**: [Apple iOS Unsigned CI #6 (`50650088315`)](https://github.com/Adeet01/Adeet-AI/actions/runs/50650088315) — **Success** (`7m 54s`)
- **Jobs**:
  - `Build & Test iOS Simulator + Unsigned Archive`: **Success** (`7m 43s`)
  - `Verify Downloaded iOS Artifact Checksums`: **Success** (`5s`)

## 1. Verified Build & Artifact Checksums
- **Bundle ID**: `com.adeet.ai.ios` (`AdeetAIiOS`, Debug Simulator `.app` + unsigned Release `generic/platform=iOS` `.xcarchive`)
- **Actions Artifact Bundle**: `adeet-ai-ios-unsigned-dev` (`1.89 MB`, digest `sha256:a77665299ea96ef4ed3be4413efa3f1cee1cd060cbc463c7810575e3a7975480`)
- **Contained Files (verified via `actions/download-artifact@v4`, `shasum -a 256 -c`, `plutil -lint`, and `ditto -x -k`)**:
  - `AdeetAI-iOS-unsigned-dev.xcarchive.zip`: `1,529,217` bytes · SHA-256 `f9c67cafdbaf1b78d4e9297ec3a2d7eaef9f5ab424c16329a773337a07940c7e`
  - `AdeetAI-iOS-Simulator-dev.zip`: `433,909` bytes · SHA-256 `b95dcd41ff2197cfdbb6ebf2deb2be87876e3112925de45d5371cbee1f1de11b`

## 2. Automated Test Results (iOS Simulator ONLY — No Physical iPhone Tested)
- **Simulator XCUITest (`AdeetAIiOSUITests.testSimulatorNavigationOfflineClockAndSettings`)**: **PASSED (`32.495s`, `** TEST SUCCEEDED **`)**.
  - Verified live Simulator boot of `com.adeet.ai.ios`, text input + Send + offline `UTC:` clock reply, software keyboard dismissal (`@FocusState`), tab navigation across `Chat`, `Dots` (selecting `Code Mode`), and `Settings` (`ios-active-account`, `ios-save-gemini-btn`, `ios-voice-perm-btn`).
- **Swift Package Tests on iOS Simulator (`xcodebuild test`)**:
  - `voiceLifecycleAndPermissions()` — passed (`11.312s`)
  - `missingKeysNeverFallbackToOwner()` — passed (`0.439s`)
  - `platformSpecificCodePaths()` (verified `DesktopControlError.unsupportedOnPlatform` on iOS + `com.adeet.ai.ios.apikeys`) — passed (`0.431s`)
  - `chatStreamingAndFailover()` — passed (`0.431s`)
  - `geminiNativeSSEStreaming()` — passed (`0.415s`)
  - `localMemoryAcrossUsers()` — passed (`0.414s`)
  - `keyVaultIsolationAndMasking()` — passed (`0.046s`)
  - `sequentialProviderFallbackAndHistory()` — passed (`0.046s`)
  - `keychainIntegrationTest()` — passed (`0.044s`)
  - `explicitProviderPreferenceOrdering()` — passed (`0.044s`)
  - All compiled `AdeetAppleCoreTests` targets succeeded on iOS Simulator.

## 3. Remaining Bugs, Gaps & Unexecuted Checks
1. **No Physical iPhone Device Testing**: Zero physical iOS hardware tests were performed.
2. **Unsigned Archive Cannot Produce `.ipa` / TestFlight**: Built with `CODE_SIGNING_ALLOWED=NO`; cannot install on physical iPhones or submit to App Store Connect without an Apple Developer Program team & provisioning profile.
3. **Hardware Audio / Mic & Real Cloud Calls Not Executed**: `AVAudioSession`, `AVSpeechSynthesizer`, microphone permissions (`MockVoicePermissions`), and provider HTTP transport (`MockHTTPTransport`) were tested programmatically/via Simulator without physical microphone/speaker capture or live paid API keys.
4. **CI Keyboard/Tab UX Fix Applied During QA**: Simulator XCUITest uncovered an iOS 18 `AXScrollToVisible` failure when tapping the tab bar while the keyboard remained focused after Send; fixed by adding `@FocusState` dismissal in [AdeetiOSApp.swift](file:///C:/Users/ADEET/.gemini/antigravity/scratch/jarvis-ai-assistant/apple/iOS/AdeetiOSApp.swift).
5. **CI Node.js 20 Deprecation Warning**: Present on `actions/checkout@v4`, `actions/upload-artifact@v4`, and `actions/download-artifact@v4`.

## 4. Next Release Requirements
1. Apple Developer Program enrollment, App ID `com.adeet.ai.ios`, Apple Distribution certificate, App Store provisioning profile, and App Store Connect API key stored in encrypted GitHub Secrets.
2. Export signed `.ipa` via `xcodebuild -exportArchive` and upload to TestFlight.
3. Physical iPhone smoke testing (live `Gemini -> Groq -> OpenAI`, hardware microphone & speech recognition permission prompts, background/lockscreen audio, cold app relaunch persistence) before App Store submission and live website updates.
