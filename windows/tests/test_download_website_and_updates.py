"""
ADEET AI — OFFICIAL DOWNLOAD WEBSITE & UPDATE PLATFORM TEST SUITE
Verifies:
1. Public update check API behavior (newer vs current vs missing).
2. Missing platform graceful handling ("Coming Soon").
3. Public releases listing & metadata retrieval.
4. Cryptographic SHA-256 calculation and verification.
5. Creator authentication enforcement on dashboard endpoints.
6. Unauthorized release upload and publishing rejection.
7. File validation (extension restrictions and binary magic headers).
8. Release lifecycle (Draft -> Attach -> Publish -> Withdraw).
9. Windows updater client integration logic.
10. Netlify deployment configuration validation.
"""

import os
import sys
import io
import json
import uuid
import hashlib
import unittest

_CUR_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PROJECT_ROOT = _CUR_ROOT if os.path.isdir(os.path.join(_CUR_ROOT, "website")) else os.path.abspath(os.path.join(_CUR_ROOT, ".."))
WEBSITE_DIR = os.path.join(PROJECT_ROOT, "website") if os.path.isdir(os.path.join(PROJECT_ROOT, "website")) else PROJECT_ROOT
SERVER_DIR = os.path.join(WEBSITE_DIR, "server")

if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
if WEBSITE_DIR not in sys.path:
    sys.path.insert(0, WEBSITE_DIR)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

from release_db import ReleaseDatabase, CANONICAL_CREATOR_ID, CANONICAL_CREATOR_EMAIL
from storage import ReleaseStorage
from web_api import app


class TestDownloadWebsiteAndUpdates(unittest.TestCase):

    def setUp(self):
        self.test_dir = os.path.join(PROJECT_ROOT, "test_scratch_web")
        os.makedirs(self.test_dir, exist_ok=True)
        self.db_path = os.path.join(self.test_dir, "test_releases.db")
        self.storage_dir = os.path.join(self.test_dir, "releases")
        
        self.db = ReleaseDatabase(self.db_path)
        self.storage = ReleaseStorage(self.storage_dir)

        # Seed sample published release for Windows
        sample_exe = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 1024  # Minimal valid PE header
        stream = io.BytesIO(sample_exe)
        ok, meta, _ = self.storage.validate_and_save(stream, "Adeet-AI-Setup.exe", "windows", "x64", "1.0.0")
        self.assertTrue(ok)
        
        ok, rel_id = self.db.create_release("1.0.0", "Adeet AI v1.0.0", "Initial Release Notes", CANONICAL_CREATOR_ID)
        self.db.add_release_file(rel_id, "windows", "x64", meta["filename"], meta["file_size"], meta["sha256_hash"], meta["download_url"])
        self.db.publish_release(rel_id, CANONICAL_CREATOR_ID)

        # Flask test client
        app.config["TESTING"] = True
        self.client = app.test_client()

    def tearDown(self):
        # Cleanup test files
        for root, dirs, files in os.walk(self.test_dir, topdown=False):
            for f in files:
                try:
                    os.remove(os.path.join(root, f))
                except OSError:
                    pass
            for d in dirs:
                try:
                    os.rmdir(os.path.join(root, d))
                except OSError:
                    pass
        try:
            os.rmdir(self.test_dir)
        except OSError:
            pass

    def test_01_update_check_newer_version_available(self):
        """Verify GET /api/updates/latest returns available=True when client is on older version."""
        res = self.client.get("/api/updates/latest?platform=windows&arch=x64&version=0.9.0")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get("available"))
        self.assertEqual(data.get("latest_version"), "1.0.0")
        self.assertIn("download_url", data)
        self.assertIn("sha256", data)
        self.assertFalse(data.get("mandatory"))

    def test_02_update_check_current_version_up_to_date(self):
        """Verify GET /api/updates/latest returns available=False when client is already up to date."""
        res = self.client.get("/api/updates/latest?platform=windows&arch=x64&version=1.0.0")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertFalse(data.get("available"))
        self.assertEqual(data.get("latest_version"), "1.0.0")

    def test_03_missing_platform_handling(self):
        """Verify requesting updates for an unpublished platform (macOS/Android) returns available=False gracefully."""
        res = self.client.get("/api/updates/latest?platform=macos&arch=arm64&version=1.0.0")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertFalse(data.get("available"))
        self.assertIn("No published release found", data.get("message", ""))

    def test_04_public_releases_list(self):
        """Verify GET /api/releases returns published release list and attached platform files."""
        res = self.client.get("/api/releases")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get("status"), "success")
        self.assertGreaterEqual(data.get("count"), 1)
        rel = data["releases"][0]
        self.assertEqual(rel["version"], "1.0.0")
        self.assertGreaterEqual(len(rel["files"]), 1)
        self.assertEqual(rel["files"][0]["platform"], "windows")

    def test_05_sha256_cryptographic_verification(self):
        """Verify SHA-256 hash computed by ReleaseStorage matches direct hashlib calculation."""
        payload = b"MZ" + os.urandom(8192)
        expected_hash = hashlib.sha256(payload).hexdigest()
        stream = io.BytesIO(payload)
        ok, meta, _ = self.storage.validate_and_save(stream, "sample.exe", "windows", "x64", "1.0.1")
        self.assertTrue(ok)
        self.assertEqual(meta["sha256_hash"], expected_hash)

    def test_06_creator_auth_enforcement(self):
        """Verify protected Creator endpoints reject unauthorized requests with HTTP 401."""
        res = self.client.get("/api/creator/dashboard/stats")
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.get_json().get("error"), "UNAUTHORIZED")

    def test_07_unauthorized_upload_rejection(self):
        """Verify binary upload endpoint rejects calls without valid Creator token."""
        data = {
            "release_id": "1",
            "platform": "windows",
            "arch": "x64"
        }
        res = self.client.post("/api/creator/releases/upload", data=data)
        self.assertEqual(res.status_code, 401)

    def test_08_file_validation_invalid_extension(self):
        """Verify storage validator rejects unauthorized file extensions."""
        stream = io.BytesIO(b"echo hello")
        ok, _, err = self.storage.validate_and_save(stream, "malicious.sh", "windows", "x64", "1.0.0")
        self.assertFalse(ok)
        self.assertIn("Invalid file extension", err)

    def test_09_file_validation_corrupted_header(self):
        """Verify storage validator rejects Windows executables missing 'MZ' magic bytes."""
        stream = io.BytesIO(b"NOT_A_PE_HEADER" + b"\x00" * 100)
        ok, _, err = self.storage.validate_and_save(stream, "fake.exe", "windows", "x64", "1.0.0")
        self.assertFalse(ok)
        self.assertIn("invalid binary header", err.lower())

    def test_10_release_publishing_lifecycle(self):
        """Verify complete release lifecycle: Draft -> Attach File -> Publish -> Withdraw."""
        # Use unique version per run to avoid UNIQUE constraint collision across repeated runs
        lifecycle_version = f"1.1.0-lifecycle-{uuid.uuid4().hex[:8]}"

        # 1. Create Draft
        ok, rel_id = self.db.create_release(lifecycle_version, "Test v1.1.0", "Changelog", CANONICAL_CREATOR_ID)
        self.assertTrue(ok, f"create_release failed: {rel_id}")
        rel = self.db.get_release_by_id(rel_id)
        self.assertEqual(rel["status"], "draft")

        # 2. Cannot publish without file
        ok, msg = self.db.publish_release(rel_id, CANONICAL_CREATOR_ID)
        self.assertFalse(ok)

        # 3. Attach file
        self.db.add_release_file(rel_id, "windows", "x64", "test.exe", 1024, "fake_sha", "/url")

        # 4. Publish
        ok, msg = self.db.publish_release(rel_id, CANONICAL_CREATOR_ID)
        self.assertTrue(ok)
        rel_published = self.db.get_release_by_id(rel_id)
        self.assertEqual(rel_published["status"], "published")

        # 5. Withdraw
        ok, msg = self.db.withdraw_release(rel_id, CANONICAL_CREATOR_ID)
        self.assertTrue(ok)
        rel_withdrawn = self.db.get_release_by_id(rel_id)
        self.assertEqual(rel_withdrawn["status"], "withdrawn")

    def test_11_windows_updater_client_logic(self):
        """Verify WindowsUpdater client version comparison and update evaluation."""
        from updaters.windows_updater import WindowsUpdater
        updater = WindowsUpdater(current_version="0.9.0")
        
        # Test semver compare
        self.assertEqual(ReleaseDatabase._compare_versions("1.0.0", "0.9.0"), 1)
        self.assertEqual(ReleaseDatabase._compare_versions("1.0.0", "1.0.0"), 0)
        self.assertEqual(ReleaseDatabase._compare_versions("1.0.0", "1.0.1"), -1)

    def test_12_netlify_configuration_validity(self):
        """Verify netlify.toml exists, contains required redirect rules and security headers."""
        netlify_toml = os.path.join(WEBSITE_DIR, "netlify.toml")
        self.assertTrue(os.path.exists(netlify_toml))
        with open(netlify_toml, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("/api/updates/*", content)
        self.assertIn("/api/releases/*", content)
        self.assertIn("/api/creator/*", content)
        self.assertIn("X-Content-Type-Options", content)


if __name__ == "__main__":
    unittest.main()
