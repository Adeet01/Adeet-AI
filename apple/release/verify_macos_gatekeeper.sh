#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <path-to-AdeetAI.app> [path-to-AdeetAI.dmg]"
  exit 1
fi

APP_PATH="$1"
DMG_PATH="${2:-}"

echo "==> Verifying macOS code signature (deep + strict)"
codesign --verify --deep --strict --verbose=2 "$APP_PATH"
codesign -dvv "$APP_PATH"

echo "==> Verifying Hardened Runtime flag"
codesign -d --entitlements :- "$APP_PATH" || true
codesign -dv "$APP_PATH" 2>&1 | grep -qi "flags=.*runtime"

echo "==> Verifying Gatekeeper execution policy (spctl)"
spctl --assess --type execute -vv "$APP_PATH"

if [ -n "$DMG_PATH" ] && [ -f "$DMG_PATH" ]; then
  echo "==> Verifying DMG signature, notarization staple, and Gatekeeper open policy"
  codesign --verify --verbose=2 "$DMG_PATH"
  xcrun stapler validate "$DMG_PATH"
  spctl --assess --type open --context context:primary-signature -vv "$DMG_PATH"
fi

echo "==> Gatekeeper and Developer ID checks passed."
