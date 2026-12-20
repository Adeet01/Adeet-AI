# Adeet AI — Apple Release Configuration Audit

| Property | macOS (`AdeetAIMac`) | iOS (`AdeetAIiOS`) | Audit Status |
| :--- | :--- | :--- | :--- |
| Bundle ID | `com.adeet.ai.macos` | `com.adeet.ai.ios` | Consistent across `project.yml`, `Info.plist`, `ExportOptions`, and `AdeetPlatformIdentity` |
| Deployment Target | macOS `15.0` | iOS `17.0` | Matches `Package.swift`, `project.yml`, and `LSMinimumSystemVersion` |
| Targeted Device Family | Mac (`platform: macOS`) | `TARGETED_DEVICE_FAMILY: "1"` (iPhone) | Prevents iPad-orientation validation errors on iPhone-focused release |
| App Icon Asset Catalog | `apple/macOS/Assets.xcassets/AppIcon.appiconset` (10 PNGs incl. `1024x1024`) | `apple/iOS/Assets.xcassets/AppIcon.appiconset` (9 opaque RGB PNGs incl. `1024x1024`) | Validated by `validate_assets.py` + `ASSETCATALOG_COMPILER_APPICON_NAME: AppIcon` |
| Export Compliance | `ITSAppUsesNonExemptEncryption = false` | `ITSAppUsesNonExemptEncryption = false` | Standard TLS & Apple Keychain only |
| Capabilities / Usage Strings | Microphone, Speech, AppleEvents | Microphone, Speech | Present in `Info.plist` |
| Entitlements (Developer ID) | `AdeetMacDeveloperID.entitlements` (`network.client`, `device.audio-input`, `automation.apple-events`) | — | Wired in `apple-macos-signed-release.yml` (`ENABLE_HARDENED_RUNTIME=YES`) |
| Entitlements (App Store) | `AdeetMac.entitlements` (Sandboxed) | `AdeetiOS.entitlements` (`keychain-access-groups`) | Wired in `apple-ios-testflight-release.yml` |
| Export Templates | `ExportOptions-macOS-DeveloperID.plist`, `ExportOptions-macOS-AppStore.plist` | `ExportOptions-iOS-AppStore.plist` | Parameterized via `${APPLE_TEAM_ID}` / profile env vars (zero invented IDs) |

## macOS App Sandbox vs. Developer ID Desktop Control Matrix

| Desktop Control Capability | Mac App Store (`AdeetMac.entitlements`, Sandboxed) | Developer ID (`AdeetMacDeveloperID.entitlements`, Unsandboxed) |
| :--- | :--- | :--- |
| Inspect `/Applications/*.app` & arbitrary external apps | **Unavailable** (blocked by App Sandbox container) | **Supported** (with explicit user approval + `MacDesktopController`) |
| Launch external Mac applications via `NSWorkspace` | **Blocked** unless user explicitly opens via file picker | **Supported** once user toggles Desktop Control & approves |
| Cross-app Apple Events (`com.apple.security.automation.apple-events`) | **Unavailable** (no temporary-exception entitlements shipped) | **Supported** (requires macOS Automation consent prompt) |
| Microphone, Speech Recognition, Keychain, Local Memory | **Supported** | **Supported** |

## Remaining Missing / External Requirements Before Signed Release
1. Active Apple Developer Program membership (`$99 USD/year`).
2. Registered App IDs & Provisioning Profiles in Apple Developer Portal (`com.adeet.ai.macos`, `com.adeet.ai.ios`).
3. Signing certificates (`Developer ID Application`, `Mac App Distribution`, `Apple Distribution`) and App Store Connect API Key (`.p8`) stored as encrypted GitHub Secrets.
4. Separate Mac App Store archive workflow if shipping via Mac App Store `.pkg` in addition to Developer ID notarized `.dmg`.
5. Physical Mac & physical iPhone verification per [REAL_DEVICE_SMOKE_TESTS.md](./REAL_DEVICE_SMOKE_TESTS.md).
6. Repository variable `APPLE_SIGNING_ENABLED=true` (currently unset/disabled by design).
