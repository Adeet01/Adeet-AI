"""
Adeet AI — Central Cross-Platform Backend Configuration
Separates development and production backend resolution without hardcoding
invented production URLs or leaking private credentials to clients/APKs.
"""

import json
import os
import re
from typing import Any, Dict

from core.paths import get_config_path


_LOOPBACK_RE = re.compile(r"^https?://(localhost|127\.0\.0\.1|10\.0\.2\.2|0\.0\.0\.0)(:|/|$)", re.IGNORECASE)


def is_loopback_url(url: str) -> bool:
    return bool(_LOOPBACK_RE.match((url or "").strip()))


DEFAULT_PUBLIC_NETLIFY_BACKEND = "https://adeet-ai-official.netlify.app"


def get_backend_configuration() -> Dict[str, Any]:
    cfg: Dict[str, Any] = {}
    try:
        cp = get_config_path()
        if os.path.exists(cp):
            with open(cp, "r", encoding="utf-8") as f:
                cfg = json.load(f) or {}
    except Exception:
        cfg = {}

    prod_url = (
        os.environ.get("ADEET_PRODUCTION_BACKEND_URL", "").strip()
        or str(cfg.get("production_backend_url") or "").strip()
        or DEFAULT_PUBLIC_NETLIFY_BACKEND
    ).rstrip("/")
    if prod_url and (not prod_url.startswith("https://") or is_loopback_url(prod_url)):
        # Production backend URL must be public HTTPS, never localhost
        prod_url = ""

    dev_port = int(os.environ.get("ADEET_DEV_PORT", cfg.get("dev_port", 5000)) or 5000)
    dev_url = f"http://127.0.0.1:{dev_port}"
    env_mode = (os.environ.get("ADEET_ENV", "").strip() or ("production" if prod_url else "development")).lower()

    return {
        "environment": env_mode,
        "production_backend_configured": bool(prod_url),
        "production_backend_url": prod_url,
        "development_backend_url": dev_url,
        "deployment_requirements": {
            "hosting": "Deploy Flask backend (main.py) on HTTPS host (e.g., Render, Railway, Fly.io, or Cloud Run/VPS behind TLS).",
            "required_env_vars": [
                "ADEET_PRODUCTION_BACKEND_URL=https://<your-adeet-backend-domain>",
                "ADEET_OAUTH_VAULT_KEY=<random-secret-passphrase>",
                "CREATOR_DASHBOARD_SECRET=<strong-secret>",
                "ADEET_SMTP_HOST / ADEET_SMTP_USER / ADEET_SMTP_PASS (for live Email OTP)",
                "OAUTH client IDs/secrets for Gmail/YouTube/Meta/Reddit in server config only",
            ],
            "android_build_behavior": "Build-time ADEET_PRODUCTION_BACKEND_URL populates res/values/backend_config.xml automatically; runtime developer URL override remains editable in Settings.",
        },
    }
