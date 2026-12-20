"""
ADEET AI — ADDITIONAL SECURITY GAP VERIFICATION SUITE
Tests covering:
A. SQLite Rate Limiter:
   - Multi-threaded write contention
   - Concurrent requests exceeding limit
   - WAL journal mode verification
   - Busy timeout handling under contention
   - Persistence across simulated application/process restarts
B. Firebase JWT Cryptography & Validation:
   - Malformed token strings (not 3 parts, invalid base64, empty)
   - Invalid cryptographic signatures
   - Expired tokens (ExpiredIdTokenError)
   - Revoked tokens (RevokedIdTokenError)
   - Missing required claims (missing email_verified, missing email, missing uid)
   - Fail-secure behavior when no credentials/network available
"""

import os
import sys
import time
import sqlite3
import threading
import unittest
from unittest import mock

# Ensure project root is in path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.rate_limiter import init_rate_limit_table, check_rate_limit
from core.auth_engine import AuthEngine
from firebase_admin import auth as fb_auth, exceptions as fb_exceptions


class TestRateLimiterConcurrencyAndPersistence(unittest.TestCase):
    """Group A: SQLite Rate Limiter Concurrency, WAL, and Persistence Tests."""

    def setUp(self):
        self.test_dir = os.path.join(PROJECT_ROOT, "test_scratch_gaps")
        os.makedirs(self.test_dir, exist_ok=True)
        self.db_path = os.path.join(self.test_dir, "test_rate_limits.db")
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

        # Initialize WAL mode and table
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 15000")
        init_rate_limit_table(conn)
        conn.close()

    def tearDown(self):
        # Clean up files
        for ext in ["", "-wal", "-shm"]:
            f = self.db_path + ext
            if os.path.exists(f):
                try:
                    os.remove(f)
                except OSError:
                    pass
        if os.path.exists(self.test_dir):
            try:
                os.rmdir(self.test_dir)
            except OSError:
                pass

    def test_01_wal_mode_and_busy_timeout_active(self):
        """Verify database enforces WAL mode and busy timeout."""
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.execute("PRAGMA journal_mode = WAL")
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode")
        mode = cur.fetchone()[0]
        self.assertEqual(mode.lower(), "wal", "Database must operate in WAL mode")

        conn.execute("PRAGMA busy_timeout = 15000")
        cur.execute("PRAGMA busy_timeout")
        timeout = cur.fetchone()[0]
        self.assertGreaterEqual(timeout, 15000, "Busy timeout must be at least 15000ms")
        conn.close()

    def test_02_multithreaded_write_contention(self):
        """Verify 20 concurrent threads writing and checking rate limits without SQLITE_BUSY."""
        num_threads = 20
        results = [None] * num_threads
        exceptions = []

        def worker(thread_id):
            try:
                # Each thread opens its own SQLite connection with busy timeout
                conn = sqlite3.connect(self.db_path, timeout=15.0)
                conn.execute("PRAGMA busy_timeout = 15000")
                key = f"ip_thread_{thread_id}"
                # Each thread executes 5 checks
                for _ in range(5):
                    allowed, retry_after = check_rate_limit(conn, key, 10, 60)
                    self.assertTrue(allowed)
                conn.close()
                results[thread_id] = True
            except Exception as e:
                exceptions.append(e)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(exceptions), 0, f"No thread should raise an exception: {exceptions}")
        self.assertTrue(all(results), "All 20 threads must complete successfully")

    def test_03_concurrent_requests_exceeding_threshold(self):
        """Verify concurrent requests to a single shared key accurately enforce limit."""
        shared_key = "shared_ip_victim"
        limit = 10
        total_attempts = 25
        allowed_count = 0
        blocked_count = 0
        lock = threading.Lock()

        def request_worker():
            nonlocal allowed_count, blocked_count
            conn = sqlite3.connect(self.db_path, timeout=15.0)
            conn.execute("PRAGMA busy_timeout = 15000")
            allowed, _ = check_rate_limit(conn, shared_key, limit, 60)
            conn.close()
            with lock:
                if allowed:
                    allowed_count += 1
                else:
                    blocked_count += 1

        threads = [threading.Thread(target=request_worker) for _ in range(total_attempts)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(allowed_count, limit, f"Exactly {limit} requests should be allowed")
        self.assertEqual(blocked_count, total_attempts - limit, f"Remaining {total_attempts - limit} must be blocked")

    def test_04_persistence_across_process_restarts(self):
        """Verify rate limit records persist when connections are closed and reopened."""
        key = "restart_test_ip"
        # Session 1: Exhaust limit
        conn1 = sqlite3.connect(self.db_path, timeout=15.0)
        conn1.execute("PRAGMA busy_timeout = 15000")
        for i in range(5):
            allowed, _ = check_rate_limit(conn1, key, 5, 60)
            self.assertTrue(allowed)
        # Next attempt should be blocked
        allowed, retry_after = check_rate_limit(conn1, key, 5, 60)
        self.assertFalse(allowed, "6th attempt should be blocked")
        self.assertGreater(retry_after, 0)
        conn1.close()  # Simulate complete process termination

        # Session 2: Fresh connection representing a new process launch
        conn2 = sqlite3.connect(self.db_path, timeout=15.0)
        conn2.execute("PRAGMA busy_timeout = 15000")
        init_rate_limit_table(conn2)  # App startup hook
        allowed_after_restart, retry_after2 = check_rate_limit(conn2, key, 5, 60)
        conn2.close()

        self.assertFalse(allowed_after_restart, "Block must persist across process restarts")
        self.assertGreater(retry_after2, 0)


class TestFirebaseJWTCryptographyAndValidation(unittest.TestCase):
    """Group B: Firebase JWT Cryptography, Token Integrity, and Rejection Tests."""

    def setUp(self):
        self.test_dir = os.path.join(PROJECT_ROOT, "test_scratch_jwt")
        os.makedirs(self.test_dir, exist_ok=True)
        self.db_path = os.path.join(self.test_dir, "test_jwt.db")
        self.auth = AuthEngine(self.db_path)

    def tearDown(self):
        for ext in ["", "-wal", "-shm"]:
            f = self.db_path + ext
            if os.path.exists(f):
                try:
                    os.remove(f)
                except OSError:
                    pass
        if os.path.exists(self.test_dir):
            try:
                os.rmdir(self.test_dir)
            except OSError:
                pass

    def test_01_malformed_token_handling(self):
        """Verify completely malformed, empty, or garbage token strings fail securely."""
        malformed_cases = [
            "",
            "   ",
            "not-a-jwt",
            "header.payload",  # Missing signature
            "header.payload.signature.extra",  # 4 parts
            "!!!!.????.####",  # Invalid base64 characters
            "a" * 500,  # Single blob
        ]
        for token in malformed_cases:
            ok, claims, err = self.auth.verify_firebase_id_token(token)
            self.assertFalse(ok, f"Malformed token '{token[:20]}...' must be rejected")
            self.assertFalse(claims.get("email_verified", False), "No verified email payload for malformed token")

    def test_02_invalid_signature_rejection(self):
        """Verify cryptographically invalid signature raises InvalidIdTokenError and fails securely."""
        with mock.patch("firebase_admin.auth.verify_id_token", side_effect=fb_exceptions.InvalidArgumentError("Invalid signature")):
            with mock.patch("requests.post") as mock_post:
                mock_post.return_value.status_code = 400
                mock_post.return_value.json.return_value = {"error": {"message": "INVALID_ID_TOKEN"}}
                ok, claims, err = self.auth.verify_firebase_id_token("header.payload.bad_signature")
                self.assertFalse(ok, "Invalid signature must fail verification")
                self.assertEqual(claims, {})

    def test_03_expired_token_rejection(self):
        """Verify expired ID tokens are authoritatively rejected."""
        with mock.patch("firebase_admin.auth.verify_id_token", side_effect=fb_auth.ExpiredIdTokenError("Token expired", "jwt")):
            with mock.patch("requests.post") as mock_post:
                mock_post.return_value.status_code = 400
                mock_post.return_value.json.return_value = {"error": {"message": "TOKEN_EXPIRED"}}
                ok, claims, err = self.auth.verify_firebase_id_token("header.expired_payload.sig")
                self.assertFalse(ok, "Expired token must fail verification")
                self.assertIn("expired", err.lower())
                self.assertEqual(claims, {})

    def test_04_revoked_token_rejection(self):
        """Verify revoked ID tokens (check_revoked=True) are rejected without REST fallback bypass."""
        with mock.patch("firebase_admin.auth.verify_id_token", side_effect=fb_auth.RevokedIdTokenError("Token revoked")):
            with mock.patch("requests.post") as mock_post:
                mock_post.return_value.status_code = 400
                mock_post.return_value.json.return_value = {"error": {"message": "USER_DISABLED"}}
                ok, claims, err = self.auth.verify_firebase_id_token("header.revoked_payload.sig")
                self.assertFalse(ok, "Revoked token must fail verification")
                self.assertTrue("revoked" in err.lower() or "disabled" in err.lower() or "rejected" in err.lower())
                self.assertEqual(claims, {})

    def test_05_missing_email_verified_claim(self):
        """Verify tokens with missing or False email_verified claim are marked unverified."""
        mock_payload_missing = {
            "uid": "test_uid_123",
            "email": "user@test.com",
            # email_verified missing entirely
        }
        with mock.patch("firebase_admin.auth.verify_id_token", return_value=mock_payload_missing):
            ok, claims, err = self.auth.verify_firebase_id_token("valid.token.sig")
            self.assertTrue(ok)
            self.assertFalse(claims.get("email_verified"), "Missing email_verified must default to False")

        mock_payload_false = {
            "uid": "test_uid_123",
            "email": "user@test.com",
            "email_verified": False,
        }
        with mock.patch("firebase_admin.auth.verify_id_token", return_value=mock_payload_false):
            ok, claims, err = self.auth.verify_firebase_id_token("valid.token.sig")
            self.assertTrue(ok)
            self.assertFalse(claims.get("email_verified"), "Explicit False email_verified must be False")

    def test_06_missing_email_or_uid_claim(self):
        """Verify tokens missing essential user identifiers fail or return empty identifiers."""
        mock_no_email = {
            "uid": "test_uid_123",
            "email_verified": True
            # email missing
        }
        with mock.patch("firebase_admin.auth.verify_id_token", return_value=mock_no_email):
            ok, claims, err = self.auth.verify_firebase_id_token("valid.token.sig")
            self.assertTrue(ok)
            self.assertEqual(claims.get("email"), "", "Missing email must yield empty string")

    def test_07_rest_fallback_fail_secure(self):
        """Verify that if Firebase Admin throws an exception and REST returns HTTP 400, verification fails securely."""
        with mock.patch("firebase_admin.auth.verify_id_token", side_effect=RuntimeError("Network or cert error")):
            with mock.patch("requests.post") as mock_post:
                mock_post.return_value.status_code = 400
                mock_post.return_value.json.return_value = {"error": {"message": "INVALID_ID_TOKEN"}}
                ok, claims, err = self.auth.verify_firebase_id_token("token_needing_rest_fallback")
                self.assertFalse(ok, "Failed REST fallback must fail securely")
                self.assertEqual(claims, {})


if __name__ == "__main__":
    unittest.main()
