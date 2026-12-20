#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> Running Swift Package tests (AdeetAppleCore)"
swift test

if command -v xcodegen >/dev/null 2>&1; then
  echo "==> Generating AdeetAIApple.xcodeproj via XcodeGen"
  xcodegen generate --spec project.yml
else
  echo "ERROR: xcodegen not installed (brew install xcodegen)"
  exit 1
fi

echo "==> Building macOS release archive (unsigned unless TEAM_ID provided)"
xcodebuild \
  -project AdeetAIApple.xcodeproj \
  -scheme AdeetAIMac \
  -configuration Release \
  -destination 'platform=macOS' \
  clean build CODE_SIGNING_ALLOWED=NO

echo "==> Building iOS Simulator / generic iOS release build"
xcodebuild \
  -project AdeetAIApple.xcodeproj \
  -scheme AdeetAIiOS \
  -configuration Release \
  -destination 'generic/platform=iOS' \
  clean build CODE_SIGNING_ALLOWED=NO

echo "==> Apple build & test verification finished."
