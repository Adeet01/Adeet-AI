"""
ADEET AI — SECURE RELEASE STORAGE & INTEGRITY VALIDATOR
Validates binary headers, calculates cryptographic SHA-256 hashes in streams,
enforces platform file extension rules, and manages local/cloud object storage.
"""

import os
import hashlib
from typing import Tuple, Dict, Any, Optional

STORAGE_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "releases")
MAX_UPLOAD_BYTES = 500 * 1024 * 1024  # 500 MB limit

PLATFORM_FILE_RULES = {
    "windows": {
        "extensions": [".exe", ".msi"],
        "expected_magic": b"MZ",  # PE executable header
        "content_type": "application/vnd.microsoft.portable-executable"
    },
    "macos": {
        "extensions": [".dmg", ".pkg"],
        "expected_magic": None,
        "content_type": "application/x-apple-diskimage"
    },
    "android": {
        "extensions": [".apk"],
        "expected_magic": b"PK",  # ZIP header (APK is a zip)
        "content_type": "application/vnd.android.package-archive"
    }
}


class ReleaseStorage:
    def __init__(self, storage_dir: str = STORAGE_ROOT):
        self.storage_dir = storage_dir
        os.makedirs(self.storage_dir, exist_ok=True)

    def validate_and_save(self, file_stream, filename: str, platform: str, arch: str, version: str) -> Tuple[bool, Dict[str, Any], str]:
        """
        Validates uploaded release binary:
        1. Checks file extension against platform rules.
        2. Streams file to calculate SHA-256 and byte length.
        3. Enforces MAX_UPLOAD_BYTES limit.
        4. Validates binary magic header.
        5. Saves to secure structured storage path.
        """
        platform = platform.lower().strip()
        arch = arch.lower().strip()

        if platform not in PLATFORM_FILE_RULES:
            return False, {}, f"Unsupported platform: {platform}. Allowed: {list(PLATFORM_FILE_RULES.keys())}"

        rules = PLATFORM_FILE_RULES[platform]
        ext = os.path.splitext(filename)[1].lower()
        if ext not in rules["extensions"]:
            return False, {}, f"Invalid file extension '{ext}' for {platform}. Allowed: {rules['extensions']}"

        # Clean sanitized filename
        safe_filename = f"Adeet-AI-v{version}-{platform}-{arch}{ext}"
        target_path = os.path.join(self.storage_dir, safe_filename)

        sha256 = hashlib.sha256()
        total_bytes = 0
        header_bytes = b""

        try:
            with open(target_path, "wb") as out_f:
                while True:
                    chunk = file_stream.read(65536)
                    if not chunk:
                        break
                    if total_bytes == 0:
                        header_bytes = chunk[:4]
                    total_bytes += len(chunk)
                    if total_bytes > MAX_UPLOAD_BYTES:
                        out_f.close()
                        os.remove(target_path)
                        return False, {}, f"File exceeds maximum allowed upload size ({MAX_UPLOAD_BYTES // (1024*1024)} MB)."
                    sha256.update(chunk)
                    out_f.write(chunk)
        except Exception as e:
            if os.path.exists(target_path):
                os.remove(target_path)
            return False, {}, f"Storage write error: {str(e)}"

        if total_bytes == 0:
            if os.path.exists(target_path):
                os.remove(target_path)
            return False, {}, "Empty file uploaded."

        # Magic bytes validation
        expected_magic = rules.get("expected_magic")
        if expected_magic and not header_bytes.startswith(expected_magic):
            os.remove(target_path)
            return False, {}, f"Corrupted or invalid binary header for platform {platform}."

        final_hash = sha256.hexdigest()
        download_url = f"/api/releases/download/{safe_filename}"

        metadata = {
            "filename": safe_filename,
            "original_filename": filename,
            "file_size": total_bytes,
            "sha256_hash": final_hash,
            "download_url": download_url,
            "platform": platform,
            "arch": arch,
            "storage_path": target_path,
            "storage_provider": "local"
        }
        return True, metadata, ""

    def get_file_path(self, filename: str) -> Optional[str]:
        safe_name = os.path.basename(filename)
        path = os.path.join(self.storage_dir, safe_name)
        if os.path.exists(path) and os.path.isfile(path):
            return path
        return None
