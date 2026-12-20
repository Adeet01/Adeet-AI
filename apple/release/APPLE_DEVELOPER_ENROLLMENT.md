# Apple Developer Enrollment & Signing Requirements

> **Status**: Not enrolled. No purchases, enrollments, or billing modifications have been performed.

## 1. Enrollment Prerequisites
- Active Apple ID with two-factor authentication enabled.
- Apple Developer Program annual membership (`$99 USD/year` billed via Apple; Individual or Organization with D-U-N-S number).

## 2. Identifiers, Capabilities & Assets Required Before First Signed Build
| Item | macOS (`com.adeet.ai.macos`) | iPhone / iOS (`com.adeet.ai.ios`) |
| :--- | :--- | :--- |
| App ID | `com.adeet.ai.macos` | `com.adeet.ai.ios` |
| Minimum OS | `macOS 15.0` | `iOS 17.0` (`TARGETED_DEVICE_FAMILY=1`) |
| Entitlements | `AdeetMacDeveloperID.entitlements` (or `AdeetMac.entitlements` for MAS) | `AdeetiOS.entitlements` (`keychain-access-groups`) |
| AppIcon Assets | `.icns` / `AppIcon.appiconset` (missing; required for MAS) | `1024x1024` + iPhone sizes `AppIcon.appiconset` (required for App Store Connect) |
| Certificates | `Developer ID Application` (direct DMG) or `Mac App Distribution` + `Mac Installer Distribution` | `Apple Distribution` |
| Profiles | Developer ID / Mac App Store provisioning profile | iOS App Store provisioning profile (`IOS_APPSTORE_PROFILE_BASE64`) |
| Notarization / Upload | App Store Connect API Key (`.p8`) for `xcrun notarytool` | App Store Connect API Key (`.p8`) for `xcodebuild -exportArchive` |

## 3. Enabling the Gated GitHub Actions Signing Workflows
Both [apple-macos-signed-release.yml](../../.github/workflows/apple-macos-signed-release.yml) and [apple-ios-testflight-release.yml](../../.github/workflows/apple-ios-testflight-release.yml) remain **disabled** until:
1. Encrypted repository secrets are added in GitHub Settings -> Secrets and variables -> Actions.
2. Repository variable `APPLE_SIGNING_ENABLED` is explicitly set to `true`.
3. Missing `AppIcon.appiconset` artwork is added to `apple/macOS` and `apple/iOS`.
