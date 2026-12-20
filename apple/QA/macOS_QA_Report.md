# Adeet AI — macOS Phase 2 QA Report (`com.adeet.ai.macos`)

- **Repository / Commit**: `Adeet01/Adeet-AI` @ `2d0c70a`
- **Workflow / Run**: [Apple macOS Unsigned CI #6 (`50650088254`)](https://github.com/Adeet01/Adeet-AI/actions/runs/50650088254) — **Success** (`2m 8s`)
- **Jobs**:
  - `Build & Test macOS (Unsigned Dev)`: **Success** (`1m 50s`)
  - `Verify Downloaded macOS Artifact Checksums`: **Success** (`12s`)

## 1. Verified Build & Artifact Checksums
- **Bundle ID**: `com.adeet.ai.macos` (`AdeetAIMac`, Release, unsigned `CODE_SIGNING_ALLOWED=NO`)
- **Actions Artifact Bundle**: `adeet-ai-macos-unsigned-dev` (`896 KB`, digest `sha256:b95be9c5a7337754320d2aab0e156a3c48d32bc21d45db33448da0b066862b79`)
- **Contained Files (verified via `actions/download-artifact@v4`, `shasum -a 256 -c`, and `hdiutil verify`)**:
  - `AdeetAI-macOS-unsigned-dev.dmg`: `618,387` bytes · SHA-256 `3af31c40640108b478ffa413528e99e86ebcfddad4ed6b8d413f1bb03c8fdb62`
  - `AdeetAI-macOS-unsigned-dev.zip`: `311,905` bytes · SHA-256 `e2aba37754e6d4dcf7141f0b8b3204ef2fb588cc244a01888f3bd8893c36e2ef`

## 2. Automated Test Results (`macos-15` host `swift test`)
`Test Suite 'All tests' passed at 2026-12-20 16:26:24.119.`
- `voiceLifecycleAndPermissions()` — passed (`0.290s`)
- `keychainIntegrationTest()` (`com.adeet.ai.macos.apikeys`) — passed (`0.086s`)
- `missingKeysNeverFallbackToOwner()` — passed (`0.018s`)
- `chatStreamingAndFailover()` — passed (`0.016s`)
- `geminiNativeSSEStreaming()` — passed (`0.016s`)
- `localMemoryAcrossUsers()` — passed (`0.015s`)
- `sequentialProviderFallbackAndHistory()` — passed (`0.015s`)
- `keyVaultIsolationAndMasking()` — passed (`0.015s`)
- `explicitProviderPreferenceOrdering()` — passed (`0.009s`)
- Production mock audit (`mock-audit`): **Zero mock helpers or fabricated AI replies in production Apple targets**.
- Additional tests compiled and executed in `AdeetAppleCoreTests.swift` (`authenticationAndPerUserIsolation`, `appRestartPersistenceAndOfflineHandling`, `platformSpecificCodePaths`) included in `All tests` pass.

## 3. Remaining Bugs, Gaps & Unexecuted Checks
1. **Unsigned / Un-notarized**: Blocked by macOS Gatekeeper by default outside developer override.
2. **No macOS GUI XCUITest**: `AdeetMacApp` (`MacContentView`, `MacFloatingBarView`, `MacSettingsView`) compiled cleanly in Release mode, but SwiftUI window clicks were not automated on macOS CI.
3. **Simulated Network & Mic Mocks in Unit Tests**: Provider HTTP transport (`MockHTTPTransport`) and voice permission transitions (`MockVoicePermissions`) were tested cleanly; live network inference against Gemini/Groq/OpenAI with real keys and physical microphone audio hardware were not executed on CI.
4. **Desktop Control External Launch**: `MacDesktopController` opt-in & error paths tested; launching third-party `.app` bundles via `NSWorkspace` was not run against external apps.
5. **CI Node.js 20 Deprecation Warning**: `actions/checkout@v4`, `actions/upload-artifact@v4`, and `actions/download-artifact@v4` triggered Node.js 20 deprecation warnings on GitHub runners.

## 4. Next Release Requirements
1. Apple Developer ID Application + Mac App Distribution certificates and notarization (`xcrun notarytool`) in GitHub Secrets.
2. Real-Mac smoke test of Keychain persistence across restarts, `MenuBarExtra` Quick Bar, microphone capture, and live `Gemini -> Groq -> OpenAI` API calls.
3. Upgrade GitHub Actions `@v4` actions when Node 24-native majors are rolled out, and publish signed `.dmg` before updating `adeet-ai-official.netlify.app`.
