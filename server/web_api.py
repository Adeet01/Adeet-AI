"""
ADEET AI â€” OFFICIAL WEBSITE & UPDATE PLATFORM API SERVER
Exposes public download & update endpoints alongside protected Creator release publishing operations.
"""

import os
import sys
import json
import time
from typing import Optional, Dict, Any, Tuple
from flask import Flask, Blueprint, request, jsonify, send_file, render_template, redirect

# Ensure current directory is in path
SERVER_DIR = os.path.dirname(os.path.abspath(__file__))
WEBSITE_DIR = os.path.abspath(os.path.join(SERVER_DIR, ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

from release_db import ReleaseDatabase, CANONICAL_CREATOR_EMAIL, CANONICAL_CREATOR_ID
from storage import ReleaseStorage

app = Flask(__name__, static_folder=WEBSITE_DIR, static_url_path="")
api = Blueprint("api", __name__, url_prefix="/api")

db = ReleaseDatabase()
storage = ReleaseStorage()

# Rate limiting dictionary in-memory fallback
_rate_limits = {}

def rate_limit(key: str, limit: int = 30, window: int = 60) -> bool:
    now = time.time()
    records = _rate_limits.setdefault(key, [])
    # Prune old
    _rate_limits[key] = [t for t in records if t > now - window]
    if len(_rate_limits[key]) >= limit:
        return False
    _rate_limits[key].append(now)
    return True


def authenticate_creator() -> tuple[bool, int, Optional[str]]:
    """
    Validates that request originates from Canonical Creator.
    Enforces server-side verification:
    - Missing/unauthenticated token -> HTTP 401 UNAUTHORIZED
    - Authenticated ordinary user (Firebase ID token or Adeet session) -> HTTP 403 FORBIDDEN
    - Never trusts client-supplied role/is_creator/email claims.
    """
    auth_header = request.headers.get("Authorization", "")
    token = ""
    if auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1].strip()
    elif request.cookies.get("adeet_creator_token"):
        token = request.cookies.get("adeet_creator_token")
    elif request.headers.get("X-Creator-Token"):
        token = request.headers.get("X-Creator-Token")

    if not token:
        return False, 401, "Missing Creator authentication token."

    # 1. Check Adeet session token first so ordinary logged-in users get explicit 403
    try:
        from core.auth_engine import AuthEngine
        engine = AuthEngine()
        sess_user = engine.validate_session(token, refresh=False)
        if sess_user:
            if (
                sess_user.get("email") == CANONICAL_CREATOR_EMAIL
                and sess_user.get("role") == "creator"
                and bool(sess_user.get("is_creator"))
            ):
                return True, 200, None
            engine.log_auth_event(
                "release_publish_forbidden",
                sess_user.get("email"),
                "forbidden",
                details="Ordinary user attempted Creator release operation",
            )
            return False, 403, "Forbidden: Only the verified Creator (Adeet) can publish or modify releases."

        # 2. Check Firebase ID token: valid Creator -> allow; valid ordinary Firebase user -> HTTP 403
        valid, claims, _ = engine.verify_firebase_id_token(token)
        if valid:
            if claims.get("email") == CANONICAL_CREATOR_EMAIL and claims.get("email_verified"):
                return True, 200, None
            return False, 403, "Forbidden: Ordinary user accounts cannot publish or modify Adeet AI releases."
    except Exception:
        pass

    # 3. Primary configured CREATOR_DASHBOARD_SECRET check
    configured_secret = os.environ.get("CREATOR_DASHBOARD_SECRET", "").strip()
    if not configured_secret or len(configured_secret) < 16:
        return False, 500, "SERVER_MISCONFIGURED: CREATOR_DASHBOARD_SECRET is not configured or too short (minimum 16 characters required)."

    if token == configured_secret:
        return True, 200, None

    return False, 401, "Invalid or expired Creator credentials."


# --- PUBLIC UPDATE & DOWNLOAD ENDPOINTS ---

@api.route("/updates/latest", methods=["GET"])
def check_updates():
    """
    Automatic update check endpoint.
    Query params: platform (windows/macos/android), arch (x64/arm64), version (e.g. 1.0.0)
    """
    client_ip = request.remote_addr or "127.0.0.1"
    if not rate_limit(f"update_check_{client_ip}", limit=60, window=60):
        return jsonify({"error": "RATE_LIMIT_EXCEEDED", "message": "Too many update requests."}), 429

    platform = request.args.get("platform", "windows").lower()
    arch = request.args.get("arch", "x64").lower()
    version = request.args.get("version", "0.0.0").strip()

    result = db.get_latest_update(platform, arch, version)
    db.record_update_check(version, platform, arch, client_ip, result.get("available", False))
    return jsonify(result), 200


@api.route("/updates/history", methods=["GET"])
def update_history():
    platform = request.args.get("platform")
    releases = db.list_published_releases(platform)
    return jsonify({"status": "success", "releases": releases}), 200


@api.route("/releases", methods=["GET"])
def get_releases():
    platform = request.args.get("platform")
    releases = db.list_published_releases(platform)
    return jsonify({"status": "success", "count": len(releases), "releases": releases}), 200


@api.route("/releases/<int:release_id>", methods=["GET"])
def get_release(release_id: int):
    rel = db.get_release_by_id(release_id)
    if not rel:
        return jsonify({"error": "NOT_FOUND", "message": "Release not found."}), 404
    return jsonify({"status": "success", "release": rel}), 200


@api.route("/releases/download/<filename>", methods=["GET"])
def download_release_file(filename: str):
    """Streams release binary directly to the user and increments download telemetry."""
    file_path = storage.get_file_path(filename)
    if not file_path:
        return jsonify({"error": "NOT_FOUND", "message": "The requested installer file is not available."}), 404

    client_ip = request.remote_addr or "127.0.0.1"
    ua = request.headers.get("User-Agent", "")

    # Identify platform from filename
    lower_fn = filename.lower()
    platform = "windows" if ".exe" in lower_fn or ".msi" in lower_fn else "macos" if ".dmg" in lower_fn or ".pkg" in lower_fn else "android" if ".apk" in lower_fn else "other"
    arch = "arm64" if "arm64" in lower_fn else "x64"

    # Log download event
    db.record_download(file_id=1, platform=platform, arch=arch, ip=client_ip, user_agent=ua)

    return send_file(
        file_path,
        as_attachment=True,
        download_name=os.path.basename(file_path)
    )


def _auth_creator_response(status_code: int, err: Optional[str]):
    if status_code == 500:
        err_code = "SERVER_MISCONFIGURED"
    elif status_code == 403:
        err_code = "FORBIDDEN"
    else:
        err_code = "UNAUTHORIZED"
    return jsonify({"error": err_code, "message": err}), status_code


# --- PROTECTED CREATOR / OWNER DASHBOARD ENDPOINTS ---

@api.route("/creator/dashboard/stats", methods=["GET"])
def creator_stats():
    ok, code, err = authenticate_creator()
    if not ok:
        return _auth_creator_response(code, err)
    stats = db.get_dashboard_stats()
    return jsonify({"status": "success", "stats": stats}), 200


@api.route("/creator/releases", methods=["POST"])
def creator_create_draft():
    ok, code, err = authenticate_creator()
    if not ok:
        return _auth_creator_response(code, err)

    data = request.json or {}
    version = data.get("version", "").strip()
    title = data.get("title", "").strip()
    notes = data.get("release_notes", "").strip()
    is_mandatory = bool(data.get("is_mandatory", False))
    min_version = data.get("min_supported_version", "1.0.0").strip()

    if not version or not title:
        return jsonify({"error": "VALIDATION_ERROR", "message": "Version and title are required."}), 400

    success, res = db.create_release(version, title, notes, CANONICAL_CREATOR_ID, is_mandatory, min_version)
    if not success:
        return jsonify({"error": "CREATION_FAILED", "message": res}), 400

    return jsonify({"status": "success", "release_id": res, "message": "Draft release created."}), 201


@api.route("/creator/releases/upload", methods=["POST"])
def creator_upload_binary():
    ok, code, err = authenticate_creator()
    if not ok:
        return _auth_creator_response(code, err)

    if "file" not in request.files:
        return jsonify({"error": "MISSING_FILE", "message": "No file stream provided in upload."}), 400

    uploaded_file = request.files["file"]
    release_id = request.form.get("release_id")
    platform = request.form.get("platform", "windows").lower()
    arch = request.form.get("arch", "x64").lower()
    version = request.form.get("version", "1.0.0")

    if not release_id:
        return jsonify({"error": "MISSING_RELEASE_ID", "message": "Target release_id is required."}), 400

    valid, meta, error_msg = storage.validate_and_save(
        uploaded_file.stream,
        uploaded_file.filename,
        platform,
        arch,
        version
    )
    if not valid:
        return jsonify({"error": "UPLOAD_VALIDATION_FAILED", "message": error_msg}), 400

    # Attach file to release in database
    added, file_res = db.add_release_file(
        release_id=int(release_id),
        platform=platform,
        arch=arch,
        filename=meta["filename"],
        file_size=meta["file_size"],
        sha256_hash=meta["sha256_hash"],
        download_url=meta["download_url"],
        storage_provider=meta["storage_provider"]
    )
    if not added:
        return jsonify({"error": "DB_ATTACH_FAILED", "message": file_res}), 500

    return jsonify({
        "status": "success",
        "file_id": file_res,
        "metadata": meta,
        "message": "Application binary validated, hashed, and attached successfully."
    }), 200


@api.route("/creator/releases/<int:release_id>/publish", methods=["POST"])
def creator_publish(release_id: int):
    ok, code, err = authenticate_creator()
    if not ok:
        return _auth_creator_response(code, err)

    success, msg = db.publish_release(release_id, CANONICAL_CREATOR_ID)
    if not success:
        return jsonify({"error": "PUBLISH_FAILED", "message": msg}), 400

    return jsonify({"status": "success", "message": msg}), 200


@api.route("/creator/releases/<int:release_id>/withdraw", methods=["POST"])
def creator_withdraw(release_id: int):
    ok, code, err = authenticate_creator()
    if not ok:
        return _auth_creator_response(code, err)

    success, msg = db.withdraw_release(release_id, CANONICAL_CREATOR_ID)
    if not success:
        return jsonify({"error": "WITHDRAW_FAILED", "message": msg}), 400

    return jsonify({"status": "success", "message": msg}), 200


# Register Blueprint
app.register_blueprint(api)

# Static file routing for web pages
@app.route("/")
def index_page():
    return send_file(os.path.join(WEBSITE_DIR, "index.html"))

@app.route("/<page>")
def serve_page(page: str):
    if not page.endswith(".html"):
        page_html = f"{page}.html"
    else:
        page_html = page
    target = os.path.join(WEBSITE_DIR, page_html)
    if os.path.exists(target):
        return send_file(target)
    return send_file(os.path.join(WEBSITE_DIR, "index.html"))


if __name__ == "__main__":
    port = int(os.environ.get("WEBSITE_PORT", 8080))
    print(f"[*] Adeet AI Download & Update Platform running at http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)


