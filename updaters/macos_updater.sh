#!/usr/bin/env bash
# ==============================================================================
# ADEET AI — MACOS UPDATE INTEGRATION SCRIPT
# Checks update endpoint, validates Apple Silicon / Intel architecture,
# verifies SHA-256 integrity, and mounts signed DMG.
# ==============================================================================

set -euo pipefail

UPDATE_SERVER="${ADEET_UPDATE_SERVER:-https://adeetai.netlify.app}"
CURRENT_VERSION="${1:-1.0.0}"

# Architecture detection (arm64 vs x86_64)
ARCH=$(uname -m)
if [ "$ARCH" = "arm64" ]; then
    MAC_ARCH="arm64"
else
    MAC_ARCH="x64"
fi

echo "[Adeet AI] Checking for macOS updates (${MAC_ARCH}) on ${UPDATE_SERVER}..."

RESPONSE=$(curl -fsSL "${UPDATE_SERVER}/api/updates/latest?platform=macos&arch=${MAC_ARCH}&version=${CURRENT_VERSION}" || echo "")

if [ -z "$RESPONSE" ]; then
    echo "[Adeet AI] Unable to contact update server or server returned empty response."
    exit 0
fi

AVAILABLE=$(echo "$RESPONSE" | grep -o '"available":[^,]*' | cut -d':' -f2 | tr -d ' "')

if [ "$AVAILABLE" != "true" ]; then
    echo "[Adeet AI] Application is up to date (Version ${CURRENT_VERSION})."
    exit 0
fi

LATEST_VER=$(echo "$RESPONSE" | grep -o '"latest_version":"[^"]*' | cut -d'"' -f4)
DOWNLOAD_URL=$(echo "$RESPONSE" | grep -o '"download_url":"[^"]*' | cut -d'"' -f4)
EXPECTED_SHA256=$(echo "$RESPONSE" | grep -o '"sha256":"[^"]*' | cut -d'"' -f4)

echo "[Adeet AI] Update available: v${LATEST_VER}"
read -p "Do you want to download and install this update? (y/N) " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "Update aborted by user."
    exit 0
fi

TMP_DIR=$(mktemp -d)
TARGET_DMG="${TMP_DIR}/Adeet-AI-v${LATEST_VER}-macos-${MAC_ARCH}.dmg"

echo "[Adeet AI] Downloading installer..."
if [[ "$DOWNLOAD_URL" == /* ]]; then
    FULL_URL="${UPDATE_SERVER}${DOWNLOAD_URL}"
else
    FULL_URL="${DOWNLOAD_URL}"
fi

curl -fSL "$FULL_URL" -o "$TARGET_DMG"

echo "[Adeet AI] Verifying SHA-256 hash..."
COMPUTED_SHA256=$(shasum -a 256 "$TARGET_DMG" | awk '{print $1}')

if [ "$COMPUTED_SHA256" != "$EXPECTED_SHA256" ]; then
    echo "ERROR: SHA-256 mismatch! Expected $EXPECTED_SHA256, got $COMPUTED_SHA256"
    rm -rf "$TMP_DIR"
    exit 1
fi

echo "[Adeet AI] Integrity verified. Mounting DMG..."
hdiutil attach "$TARGET_DMG" -nobrowse -mountpoint "/Volumes/AdeetAI-Update"

echo "[Adeet AI] Installing to /Applications..."
cp -R "/Volumes/AdeetAI-Update/Adeet AI.app" /Applications/

hdiutil detach "/Volumes/AdeetAI-Update"
rm -rf "$TMP_DIR"

echo "[Adeet AI] Update to v${LATEST_VER} installed successfully. Please restart the app."
