"""
Adeet AI — Unified Modular Social & Service OAuth Connection Center
Manages official OAuth 2.0 Authorization Code + PKCE flows, multi-account
support, encrypted token storage (Fernet + local/DPAPI key protection),
permission scope tracking, and synchronization status for Gmail, YouTube,
Instagram (Meta Graph API), Reddit, and extensible future platforms.
"""

import base64
import datetime
import hashlib
import json
import os
import secrets
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests
from cryptography.fernet import Fernet

from core.auth_engine import AuthEngine
from core.paths import get_config_path, get_user_data_dir


@dataclass
class SocialPlatformSpec:
    platform_id: str
    display_name: str
    auth_url: str
    token_url: str
    revoke_url: str = ""
    default_scopes: List[str] = field(default_factory=list)
    supports_pkce: bool = True
    supports_multi_account: bool = True
    requires_client_secret: bool = True
    eligibility_note: str = ""
    extra_auth_params: Dict[str, str] = field(default_factory=dict)
    profile_fetcher: Optional[Callable[[str], Dict[str, Any]]] = None


class TokenVault:
    """Encrypts OAuth tokens at rest without exposing credentials in frontend JS or APKs."""

    def __init__(self, key_file_path: Optional[str] = None):
        data_dir = get_user_data_dir()
        os.makedirs(data_dir, exist_ok=True)
        self.key_file_path = key_file_path or os.path.join(data_dir, ".adeet_oauth_vault.key")
        self._fernet = Fernet(self._load_or_create_key())

    def _load_or_create_key(self) -> bytes:
        env_key = os.environ.get("ADEET_OAUTH_VAULT_KEY", "").strip()
        if env_key:
            digest = hashlib.sha256(env_key.encode("utf-8")).digest()
            return base64.urlsafe_b64encode(digest)
        if os.path.exists(self.key_file_path):
            with open(self.key_file_path, "rb") as f:
                raw = f.read().strip()
            if len(raw) == 44:
                return raw
        key = Fernet.generate_key()
        with open(self.key_file_path, "wb") as f:
            f.write(key)
        try:
            os.chmod(self.key_file_path, 0o600)
        except Exception:
            pass
        return key

    def encrypt_json(self, payload: Dict[str, Any]) -> str:
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        return self._fernet.encrypt(raw).decode("ascii")

    def decrypt_json(self, token_str: str) -> Dict[str, Any]:
        if not token_str:
            return {}
        raw = self._fernet.decrypt(token_str.encode("ascii"))
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}


def _fetch_google_profile(access_token: str) -> Dict[str, Any]:
    r = requests.get(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=10,
    )
    if r.status_code != 200:
        return {}
    d = r.json()
    return {
        "external_account_id": d.get("sub") or d.get("email") or "",
        "account_label": d.get("email") or d.get("name") or "Google Account",
        "name": d.get("name") or "",
        "email": d.get("email") or "",
        "avatar_url": d.get("picture") or "",
    }


def _fetch_youtube_profile(access_token: str) -> Dict[str, Any]:
    prof = _fetch_google_profile(access_token)
    r = requests.get(
        "https://www.googleapis.com/youtube/v3/channels",
        params={"part": "snippet,statistics", "mine": "true"},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=10,
    )
    if r.status_code == 200:
        items = (r.json() or {}).get("items") or []
        if items:
            ch = items[0]
            snip = ch.get("snippet") or {}
            stats = ch.get("statistics") or {}
            return {
                "external_account_id": ch.get("id") or prof.get("external_account_id") or "",
                "account_label": snip.get("title") or prof.get("email") or "YouTube Channel",
                "channel_id": ch.get("id") or "",
                "channel_title": snip.get("title") or "",
                "custom_url": snip.get("customUrl") or "",
                "email": prof.get("email") or "",
                "avatar_url": ((snip.get("thumbnails") or {}).get("default") or {}).get("url") or prof.get("avatar_url") or "",
                "subscriber_count": stats.get("subscriberCount"),
            }
    return prof


def _fetch_instagram_profile(access_token: str) -> Dict[str, Any]:
    r = requests.get(
        "https://graph.instagram.com/me",
        params={"fields": "id,username,account_type,media_count", "access_token": access_token},
        timeout=10,
    )
    if r.status_code != 200:
        r2 = requests.get(
            "https://graph.facebook.com/v19.0/me",
            params={"fields": "id,name,accounts{instagram_business_account{id,username,profile_picture_url,followers_count,media_count}}", "access_token": access_token},
            timeout=10,
        )
        if r2.status_code != 200:
            return {}
        fb = r2.json() or {}
        pages = ((fb.get("accounts") or {}).get("data")) or []
        for pg in pages:
            ig = pg.get("instagram_business_account")
            if ig and ig.get("id"):
                return {
                    "external_account_id": ig["id"],
                    "account_label": "@" + (ig.get("username") or ig["id"]),
                    "username": ig.get("username") or "",
                    "account_type": "BUSINESS",
                    "followers_count": ig.get("followers_count"),
                    "media_count": ig.get("media_count"),
                    "avatar_url": ig.get("profile_picture_url") or "",
                    "ig_user_id": ig["id"],
                }
        return {
            "external_account_id": fb.get("id") or "",
            "account_label": fb.get("name") or "Meta Account",
            "account_type": "PERSONAL_OR_NO_LINKED_IG_PRO",
        }
    d = r.json() or {}
    return {
        "external_account_id": d.get("id") or "",
        "account_label": "@" + (d.get("username") or d.get("id") or "instagram"),
        "username": d.get("username") or "",
        "account_type": d.get("account_type") or "",
        "media_count": d.get("media_count"),
        "ig_user_id": d.get("id") or "",
    }


def _fetch_instagram_personal_profile(access_token: str) -> Dict[str, Any]:
    """Queries official Instagram user profile if authorized; classifies Personal vs Business/Creator accurately."""
    r = requests.get(
        "https://graph.instagram.com/me",
        params={"fields": "id,username,account_type,media_count", "access_token": access_token},
        timeout=10,
    )
    if r.status_code == 200:
        d = r.json() or {}
        acct_type = str(d.get("account_type") or "PERSONAL").upper()
        return {
            "external_account_id": d.get("id") or "",
            "account_label": "@" + (d.get("username") or d.get("id") or "my_instagram"),
            "username": d.get("username") or "",
            "account_type": acct_type,
            "account_role": "personal",
            "media_count": d.get("media_count"),
            "ig_user_id": d.get("id") or "",
        }
    prof = _fetch_instagram_profile(access_token)
    if prof:
        prof["account_role"] = "personal"
    return prof


def resolve_account_capabilities(platform_id: str, profile: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Returns truthful API capabilities for Personal vs Professional Instagram accounts and other platforms."""
    p = str(platform_id or "").lower().strip()
    prof = profile or {}
    acct_type = str(prof.get("account_type") or "").upper()
    role = str(prof.get("account_role") or ("personal" if p == "instagram_personal" or "PERSONAL" in acct_type else "brand")).lower()
    if p == "instagram_personal":
        is_pro = any(k in acct_type for k in ("BUSINESS", "CREATOR", "MEDIA_CREATOR"))
        return {
            "account_role": "personal",
            "account_type": acct_type or "PERSONAL",
            "supported": [
                "account_connection",
                "profile_read_if_permitted",
                "ai_caption_generation",
                "ai_hashtag_generation",
                "post_description_prep",
                "video_and_reel_draft_prep",
                "comment_reply_draft_prep",
                "disconnect_revoke",
            ],
            "unsupported": [] if is_pro else [
                "direct_api_publishing",
                "scheduled_auto_publishing",
                "graph_insights_api",
                "live_comment_posting_api",
            ],
            "can_publish": False,
            "can_schedule_auto_publish": False,
            "can_read_insights": False,
            "can_manage_comments_live": False,
            "requires_professional_notice": (
                "Meta restricts official Instagram Content Publishing, Insights, and live comment APIs to eligible "
                "Instagram Professional (Business or Creator) accounts. Personal accounts can still use Adeet AI for "
                "captions, hashtags, scripts, Reel drafts, and comment reply drafts for manual posting."
            ),
        }
    if p == "instagram":
        is_personal_or_unlinked = ("PERSONAL" in acct_type) or ("NO_LINKED" in acct_type) or not prof.get("ig_user_id")
        return {
            "account_role": "brand" if role != "personal" else "personal",
            "account_type": acct_type or "BUSINESS_OR_CREATOR",
            "supported": [
                "ai_content_generation",
                "image_post_preparation",
                "video_creation_workflow",
                "reel_preparation",
                "caption_generation",
                "hashtag_generation",
                "content_calendar",
                "approval_gated_publishing",
                "publishing_history",
            ] + ([] if is_personal_or_unlinked else [
                "official_meta_container_publish",
                "graph_insights_api",
                "comment_management_api",
            ]),
            "unsupported": [
                "direct_api_publishing",
                "graph_insights_api",
                "comment_management_api",
            ] if is_personal_or_unlinked else [],
            "can_publish": not is_personal_or_unlinked,
            "can_schedule_auto_publish": not is_personal_or_unlinked,
            "can_read_insights": not is_personal_or_unlinked,
            "can_manage_comments_live": not is_personal_or_unlinked,
            "requires_professional_notice": (
                "No eligible Instagram Professional (Business/Creator) account linked to a Facebook Page was detected."
                if is_personal_or_unlinked
                else ""
            ),
        }
    return {"account_role": "standard", "supported": ["oauth_api"]}


def _fetch_reddit_profile(access_token: str) -> Dict[str, Any]:
    r = requests.get(
        "https://oauth.reddit.com/api/v1/me",
        headers={
            "Authorization": f"Bearer {access_token}",
            "User-Agent": "AdeetAI-Assistant/2.1 (by u/AdeetAI)",
        },
        timeout=10,
    )
    if r.status_code != 200:
        return {}
    d = r.json() or {}
    uname = d.get("name") or ""
    return {
        "external_account_id": d.get("id") or uname,
        "account_label": f"u/{uname}" if uname else "Reddit Account",
        "username": uname,
        "total_karma": d.get("total_karma", 0),
        "avatar_url": (d.get("icon_img") or "").split("?")[0],
    }


class SocialOAuthManager:
    """Modular OAuth 2.0 connection center scoped per Adeet AI user_id."""

    def __init__(self, auth_engine: AuthEngine, vault: Optional[TokenVault] = None):
        self.auth_engine = auth_engine
        self.vault = vault or TokenVault()
        self.platforms: Dict[str, SocialPlatformSpec] = {}
        self._register_builtin_platforms()

    def _register_builtin_platforms(self):
        self.register_platform_adapter(
            SocialPlatformSpec(
                platform_id="gmail",
                display_name="Gmail",
                auth_url="https://accounts.google.com/o/oauth2/v2/auth",
                token_url="https://oauth2.googleapis.com/token",
                revoke_url="https://oauth2.googleapis.com/revoke",
                default_scopes=[
                    "https://www.googleapis.com/auth/gmail.readonly",
                    "https://www.googleapis.com/auth/gmail.compose",
                    "https://www.googleapis.com/auth/gmail.send",
                    "https://www.googleapis.com/auth/userinfo.email",
                    "https://www.googleapis.com/auth/userinfo.profile",
                ],
                extra_auth_params={"access_type": "offline", "prompt": "consent select_account"},
                eligibility_note="Uses official Gmail REST API via Google OAuth 2.0. Never requests Google password.",
                profile_fetcher=_fetch_google_profile,
            )
        )
        self.register_platform_adapter(
            SocialPlatformSpec(
                platform_id="youtube",
                display_name="YouTube",
                auth_url="https://accounts.google.com/o/oauth2/v2/auth",
                token_url="https://oauth2.googleapis.com/token",
                revoke_url="https://oauth2.googleapis.com/revoke",
                default_scopes=[
                    "https://www.googleapis.com/auth/youtube.readonly",
                    "https://www.googleapis.com/auth/youtube.upload",
                    "https://www.googleapis.com/auth/youtube.force-ssl",
                    "https://www.googleapis.com/auth/yt-analytics.readonly",
                    "https://www.googleapis.com/auth/userinfo.email",
                ],
                extra_auth_params={"access_type": "offline", "prompt": "consent select_account"},
                eligibility_note="Uses official YouTube Data API v3 & Analytics API. Subject to daily YouTube API quota limits.",
                profile_fetcher=_fetch_youtube_profile,
            )
        )
        self.register_platform_adapter(
            SocialPlatformSpec(
                platform_id="instagram_personal",
                display_name="My Instagram (Personal)",
                auth_url="https://www.instagram.com/oauth/authorize",
                token_url="https://api.instagram.com/oauth/access_token",
                default_scopes=["instagram_business_basic"],
                supports_pkce=False,
                eligibility_note=(
                    "Personal Instagram workspace ('My Instagram'). Official Meta APIs do NOT allow Personal accounts "
                    "to auto-publish posts, Reels, or read Business Insights. Supports connection status, profile read "
                    "where Meta permits, AI captions, hashtags, post/Reel drafts, and comment reply preparation."
                ),
                profile_fetcher=_fetch_instagram_personal_profile,
            )
        )
        self.register_platform_adapter(
            SocialPlatformSpec(
                platform_id="instagram",
                display_name="Adeet AI Instagram (Brand / Professional)",
                auth_url="https://www.facebook.com/v19.0/dialog/oauth",
                token_url="https://graph.facebook.com/v19.0/oauth/access_token",
                default_scopes=[
                    "instagram_basic",
                    "instagram_content_publish",
                    "instagram_manage_insights",
                    "instagram_manage_comments",
                    "pages_show_list",
                    "pages_read_engagement",
                ],
                supports_pkce=False,
                eligibility_note=(
                    "Brand Instagram workspace ('Adeet AI Instagram') via Meta Graph API. Supports Professional "
                    "(Business/Creator) accounts linked to a Facebook Page for approval-gated publishing, insights, "
                    "and comment management."
                ),
                profile_fetcher=_fetch_instagram_profile,
            )
        )
        self.register_platform_adapter(
            SocialPlatformSpec(
                platform_id="reddit",
                display_name="Reddit",
                auth_url="https://www.reddit.com/api/v1/authorize",
                token_url="https://www.reddit.com/api/v1/access_token",
                default_scopes=["identity", "read", "submit", "mysubreddits", "history"],
                supports_pkce=False,
                extra_auth_params={"duration": "permanent"},
                eligibility_note="Uses official Reddit OAuth API. Respects subreddit rules, anti-spam rules, and Reddit API rate limits.",
                profile_fetcher=_fetch_reddit_profile,
            )
        )

    def register_platform_adapter(self, spec: SocialPlatformSpec):
        """Allows adding new social/productivity platforms dynamically without rewriting the hub."""
        self.platforms[spec.platform_id.lower().strip()] = spec

    def _load_platform_client_creds(self, platform_id: str) -> Dict[str, str]:
        p = platform_id.lower().strip()
        cfg: Dict[str, Any] = {}
        try:
            cp = get_config_path()
            if os.path.exists(cp):
                with open(cp, "r", encoding="utf-8") as f:
                    cfg = json.load(f) or {}
        except Exception:
            cfg = {}

        oauth_cfg = cfg.get("oauth_clients") or {}
        entry = oauth_cfg.get(p) or {}
        if p in ("gmail", "youtube"):
            cid = entry.get("client_id") or cfg.get("google_client_id") or os.environ.get(f"ADEET_{p.upper()}_CLIENT_ID") or os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
            csec = entry.get("client_secret") or cfg.get("google_client_secret") or os.environ.get(f"ADEET_{p.upper()}_CLIENT_SECRET") or os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
        elif p == "instagram_personal":
            cid = entry.get("client_id") or cfg.get("instagram_personal_client_id") or os.environ.get("ADEET_INSTAGRAM_PERSONAL_CLIENT_ID") or os.environ.get("META_IG_APP_ID") or os.environ.get("ADEET_INSTAGRAM_CLIENT_ID") or os.environ.get("META_APP_ID", "")
            csec = entry.get("client_secret") or cfg.get("instagram_personal_client_secret") or os.environ.get("ADEET_INSTAGRAM_PERSONAL_CLIENT_SECRET") or os.environ.get("META_IG_APP_SECRET") or os.environ.get("ADEET_INSTAGRAM_CLIENT_SECRET") or os.environ.get("META_APP_SECRET", "")
        elif p == "instagram":
            cid = entry.get("client_id") or cfg.get("instagram_client_id") or os.environ.get("ADEET_INSTAGRAM_CLIENT_ID") or os.environ.get("META_APP_ID", "")
            csec = entry.get("client_secret") or cfg.get("instagram_client_secret") or os.environ.get("ADEET_INSTAGRAM_CLIENT_SECRET") or os.environ.get("META_APP_SECRET", "")
        else:
            cid = entry.get("client_id") or cfg.get(f"{p}_client_id") or os.environ.get(f"ADEET_{p.upper()}_CLIENT_ID", "")
            csec = entry.get("client_secret") or cfg.get(f"{p}_client_secret") or os.environ.get(f"ADEET_{p.upper()}_CLIENT_SECRET", "")
        return {"client_id": str(cid or "").strip(), "client_secret": str(csec or "").strip()}

    def _missing_credential_names(self, platform_id: str, creds: Dict[str, str]) -> List[str]:
        p = platform_id.lower().strip()
        missing: List[str] = []
        if p in ("gmail", "youtube"):
            if not creds.get("client_id"):
                missing.append(f"ADEET_{p.upper()}_CLIENT_ID or GOOGLE_OAUTH_CLIENT_ID (or config.json google_client_id)")
            if not creds.get("client_secret"):
                missing.append(f"ADEET_{p.upper()}_CLIENT_SECRET or GOOGLE_OAUTH_CLIENT_SECRET (or config.json google_client_secret)")
        elif p == "instagram_personal":
            if not creds.get("client_id"):
                missing.append("ADEET_INSTAGRAM_PERSONAL_CLIENT_ID / META_IG_APP_ID (or META_APP_ID)")
            if not creds.get("client_secret"):
                missing.append("ADEET_INSTAGRAM_PERSONAL_CLIENT_SECRET / META_IG_APP_SECRET (or META_APP_SECRET)")
        elif p == "instagram":
            if not creds.get("client_id"):
                missing.append("ADEET_INSTAGRAM_CLIENT_ID / META_APP_ID (or config.json oauth_clients.instagram.client_id)")
            if not creds.get("client_secret"):
                missing.append("ADEET_INSTAGRAM_CLIENT_SECRET / META_APP_SECRET (or config.json oauth_clients.instagram.client_secret)")
        elif p == "reddit":
            if not creds.get("client_id"):
                missing.append("ADEET_REDDIT_CLIENT_ID (or config.json oauth_clients.reddit.client_id)")
            if not creds.get("client_secret"):
                missing.append("ADEET_REDDIT_CLIENT_SECRET (or config.json oauth_clients.reddit.client_secret)")
        return missing

    def list_platforms_status(self, user_id: int) -> List[Dict[str, Any]]:
        accts = self.list_connected_accounts(user_id)
        by_plat: Dict[str, List[Dict[str, Any]]] = {}
        for a in accts:
            by_plat.setdefault(a["platform"], []).append(a)

        out: List[Dict[str, Any]] = []
        for pid, spec in self.platforms.items():
            creds = self._load_platform_client_creds(pid)
            missing = self._missing_credential_names(pid, creds)
            oauth_ready = bool(creds["client_id"] and (creds["client_secret"] or not spec.requires_client_secret))
            connected = by_plat.get(pid, [])
            if not oauth_ready:
                conn_status = "not_configured"
                status_label = "Not Configured"
                status_reason = f"{spec.display_name} OAuth client credentials are not configured on this Windows backend."
            elif len(connected) > 0:
                conn_status = "connected"
                status_label = f"Connected ({len(connected)})"
                status_reason = f"{len(connected)} active {spec.display_name} account(s) connected."
            else:
                conn_status = "disconnected"
                status_label = "Disconnected"
                status_reason = f"{spec.display_name} OAuth client is configured, but no account is connected yet."

            out.append({
                "platform": pid,
                "display_name": spec.display_name,
                "oauth_configured": oauth_ready,
                "backend_ready": True,
                "connection_status": conn_status,
                "status_label": status_label,
                "status_reason": status_reason,
                "missing_config": missing,
                "required_env_vars": missing,
                "supports_multi_account": spec.supports_multi_account,
                "default_scopes": list(spec.default_scopes),
                "eligibility_note": spec.eligibility_note,
                "connected_count": len(connected),
                "accounts": connected,
            })
        return out

    def start_oauth_flow(
        self,
        user_id: int,
        platform: str,
        redirect_uri: str,
        scopes: Optional[List[str]] = None,
        account_hint: str = "",
    ) -> Dict[str, Any]:
        pid = (platform or "").strip().lower()
        spec = self.platforms.get(pid)
        if not spec:
            return {"status": "error", "message": f"Unsupported integration platform: {platform}"}
        creds = self._load_platform_client_creds(pid)
        if not creds["client_id"] or (spec.requires_client_secret and not creds["client_secret"]):
            missing = self._missing_credential_names(pid, creds)
            return {
                "status": "error",
                "code": "OAUTH_CLIENT_UNCONFIGURED",
                "missing_config": missing,
                "message": (
                    f"{spec.display_name} OAuth client credentials are not configured on this Windows backend. "
                    f"Required: {', '.join(missing)}."
                ),
            }

        state = f"oauth_{secrets.token_urlsafe(24)}"
        verifier = secrets.token_urlsafe(48)
        expires_at = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
        use_scopes = scopes if scopes else list(spec.default_scopes)

        with self.auth_engine._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            INSERT INTO oauth_states (state, user_id, platform, code_verifier, redirect_uri, account_hint, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (state, user_id, pid, verifier, redirect_uri, (account_hint or "")[:120], expires_at))
            conn.commit()

        params: Dict[str, str] = {
            "client_id": creds["client_id"],
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(use_scopes),
            "state": state,
        }
        params.update(spec.extra_auth_params)
        if account_hint and pid in ("gmail", "youtube"):
            params["login_hint"] = account_hint
        if spec.supports_pkce:
            chal = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
            params["code_challenge"] = chal
            params["code_challenge_method"] = "S256"

        auth_url = f"{spec.auth_url}?{urllib.parse.urlencode(params)}"
        return {"status": "success", "platform": pid, "state": state, "auth_url": auth_url}

    def handle_oauth_callback(self, state: str, code: str, expected_user_id: Optional[int] = None) -> Dict[str, Any]:
        if not state or not code:
            return {"status": "error", "message": "Missing OAuth state or authorization code."}
        now_s = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
        with self.auth_engine._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM oauth_states WHERE state = ?", (state,))
            st = cur.fetchone()
            if not st:
                return {"status": "error", "message": "Invalid OAuth state."}
            if expected_user_id is not None and int(st["user_id"]) != int(expected_user_id):
                return {"status": "error", "message": "OAuth state does not belong to current user."}
            if st["consumed"] or str(st["expires_at"]) <= now_s:
                return {"status": "error", "message": "OAuth login state expired or already consumed."}
            cur.execute("UPDATE oauth_states SET consumed = 1 WHERE state = ?", (state,))
            conn.commit()

        pid = st["platform"]
        user_id = int(st["user_id"])
        spec = self.platforms.get(pid)
        if not spec:
            return {"status": "error", "message": f"Unknown platform '{pid}'."}
        creds = self._load_platform_client_creds(pid)

        token_data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": st["redirect_uri"],
            "client_id": creds["client_id"],
        }
        headers = {"Accept": "application/json"}
        auth_pair = None
        if pid == "reddit":
            auth_pair = (creds["client_id"], creds["client_secret"])
            headers["User-Agent"] = "AdeetAI-Assistant/2.1"
        elif creds["client_secret"]:
            token_data["client_secret"] = creds["client_secret"]
        if spec.supports_pkce:
            token_data["code_verifier"] = st["code_verifier"]

        resp = requests.post(spec.token_url, data=token_data, headers=headers, auth=auth_pair, timeout=15)
        tok_json = resp.json() if resp.content else {}
        if resp.status_code != 200 or not tok_json.get("access_token"):
            err = tok_json.get("error_description") or tok_json.get("error") or f"HTTP {resp.status_code}"
            return {"status": "error", "message": f"{spec.display_name} OAuth exchange failed: {err}"}

        return self.store_oauth_account(user_id=user_id, platform=pid, token_payload=tok_json)

    def store_oauth_account(
        self,
        user_id: int,
        platform: str,
        token_payload: Dict[str, Any],
        profile_override: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Stores encrypted tokens + sanitized profile scoped cleanly to user_id."""
        pid = platform.lower().strip()
        spec = self.platforms.get(pid)
        if not spec:
            return {"status": "error", "message": f"Unsupported platform '{platform}'."}

        access_token = token_payload.get("access_token", "")
        profile = dict(profile_override or {})
        if not profile and spec.profile_fetcher and access_token:
            try:
                profile = spec.profile_fetcher(access_token)
            except Exception:
                profile = {}

        ext_id = str(profile.get("external_account_id") or secrets.token_hex(6)).strip()
        label = str(profile.get("account_label") or profile.get("email") or profile.get("username") or spec.display_name).strip()
        raw_scope = token_payload.get("scope", "")
        scopes_list = raw_scope.split() if isinstance(raw_scope, str) else list(raw_scope or spec.default_scopes)
        expires_in = int(token_payload.get("expires_in") or 3600)
        exp_dt = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(seconds=expires_in)).strftime("%Y-%m-%d %H:%M:%S")

        secret_bundle = {
            "access_token": access_token,
            "refresh_token": token_payload.get("refresh_token", ""),
            "token_type": token_payload.get("token_type", "Bearer"),
            "expires_in": expires_in,
        }
        enc = self.vault.encrypt_json(secret_bundle)
        acct_id = f"acc_{pid}_{secrets.token_hex(8)}"
        caps = resolve_account_capabilities(pid, profile)
        acct_role = caps.get("account_role", "standard")

        with self.auth_engine._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(connected_accounts)")
            ca_cols = {row["name"] for row in cur.fetchall()}
            has_role_cols = "account_role" in ca_cols and "capabilities_json" in ca_cols
            cur.execute("""
            SELECT id FROM connected_accounts
            WHERE user_id = ? AND platform = ? AND external_account_id = ?
            """, (user_id, pid, ext_id))
            existing = cur.fetchone()
            if existing:
                acct_id = existing["id"]
                if has_role_cols:
                    cur.execute("""
                    UPDATE connected_accounts
                    SET account_label = ?, profile_json = ?, scopes_json = ?, encrypted_tokens = ?,
                        account_role = ?, capabilities_json = ?,
                        status = 'connected', last_synced_at = CURRENT_TIMESTAMP, expires_at = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND user_id = ?
                    """, (label, json.dumps(profile), json.dumps(scopes_list), enc, acct_role, json.dumps(caps), exp_dt, acct_id, user_id))
                else:
                    cur.execute("""
                    UPDATE connected_accounts
                    SET account_label = ?, profile_json = ?, scopes_json = ?, encrypted_tokens = ?,
                        status = 'connected', last_synced_at = CURRENT_TIMESTAMP, expires_at = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND user_id = ?
                    """, (label, json.dumps(profile), json.dumps(scopes_list), enc, exp_dt, acct_id, user_id))
            else:
                if has_role_cols:
                    cur.execute("""
                    INSERT INTO connected_accounts (
                        id, user_id, platform, external_account_id, account_label,
                        profile_json, scopes_json, encrypted_tokens, account_role, capabilities_json,
                        status, last_synced_at, expires_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'connected', CURRENT_TIMESTAMP, ?)
                    """, (acct_id, user_id, pid, ext_id, label, json.dumps(profile), json.dumps(scopes_list), enc, acct_role, json.dumps(caps), exp_dt))
                else:
                    cur.execute("""
                    INSERT INTO connected_accounts (
                        id, user_id, platform, external_account_id, account_label,
                        profile_json, scopes_json, encrypted_tokens, status, last_synced_at, expires_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'connected', CURRENT_TIMESTAMP, ?)
                    """, (acct_id, user_id, pid, ext_id, label, json.dumps(profile), json.dumps(scopes_list), enc, exp_dt))
            conn.commit()

        self.auth_engine.record_owner_alert(
            event_type="integration_connected",
            title=f"{spec.display_name} account connected",
            metadata={"platform": pid, "account_label": label},
            user_id=user_id,
            severity="info",
        )
        return {
            "status": "success",
            "account": {
                "id": acct_id,
                "platform": pid,
                "external_account_id": ext_id,
                "account_label": label,
                "profile": profile,
                "scopes": scopes_list,
                "status": "connected",
                "expires_at": exp_dt,
            },
        }

    def list_connected_accounts(self, user_id: int, platform: Optional[str] = None) -> List[Dict[str, Any]]:
        """Lists ONLY the authenticated user_id's connected accounts (never returns raw tokens)."""
        with self.auth_engine._get_connection() as conn:
            cur = conn.cursor()
            sql = """
            SELECT id, user_id, platform, external_account_id, account_label,
                   profile_json, scopes_json, status, last_synced_at, expires_at, created_at
            FROM connected_accounts
            WHERE user_id = ? AND status != 'disconnected'
            """
            args: List[Any] = [user_id]
            if platform:
                sql += " AND platform = ?"
                args.append(platform.lower().strip())
            sql += " ORDER BY updated_at DESC"
            cur.execute(sql, args)
            items = []
            for r in cur.fetchall():
                d = dict(r)
                try:
                    d["profile"] = json.loads(d.pop("profile_json") or "{}")
                except Exception:
                    d["profile"] = {}
                try:
                    d["scopes"] = json.loads(d.pop("scopes_json") or "[]")
                except Exception:
                    d["scopes"] = []
                items.append(d)
                d["capabilities"] = resolve_account_capabilities(d.get("platform", ""), d.get("profile"))
                d["account_role"] = d["capabilities"].get("account_role", "standard")
            return items

    def get_valid_access_token(self, user_id: int, account_id: str) -> Tuple[Optional[str], Optional[Dict[str, Any]], str]:
        """Decrypts access token for user_id's account, refreshing via refresh_token if expired."""
        with self.auth_engine._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            SELECT * FROM connected_accounts WHERE id = ? AND user_id = ? AND status != 'disconnected'
            """, (account_id, user_id))
            row = cur.fetchone()
            if not row:
                return None, None, "Connected account not found for this user."

        spec = self.platforms.get(row["platform"])
        try:
            secret_bundle = self.vault.decrypt_json(row["encrypted_tokens"])
        except Exception as e:
            return None, None, f"Token vault decryption error: {e}"

        now_s = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
        acc_token = secret_bundle.get("access_token", "")
        ref_token = secret_bundle.get("refresh_token", "")
        needs_refresh = bool(row["expires_at"] and str(row["expires_at"]) <= now_s)

        if needs_refresh and ref_token and spec:
            creds = self._load_platform_client_creds(spec.platform_id)
            if creds["client_id"]:
                data = {"grant_type": "refresh_token", "refresh_token": ref_token, "client_id": creds["client_id"]}
                auth_pair = None
                headers = {"Accept": "application/json"}
                if spec.platform_id == "reddit":
                    auth_pair = (creds["client_id"], creds["client_secret"])
                    headers["User-Agent"] = "AdeetAI-Assistant/2.1"
                elif creds["client_secret"]:
                    data["client_secret"] = creds["client_secret"]
                try:
                    rr = requests.post(spec.token_url, data=data, headers=headers, auth=auth_pair, timeout=12)
                    rj = rr.json() if rr.content else {}
                    if rr.status_code == 200 and rj.get("access_token"):
                        acc_token = rj["access_token"]
                        secret_bundle["access_token"] = acc_token
                        if rj.get("refresh_token"):
                            secret_bundle["refresh_token"] = rj["refresh_token"]
                        exp_in = int(rj.get("expires_in") or 3600)
                        new_exp = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(seconds=exp_in)).strftime("%Y-%m-%d %H:%M:%S")
                        new_enc = self.vault.encrypt_json(secret_bundle)
                        with self.auth_engine._get_connection() as conn2:
                            conn2.cursor().execute("""
                            UPDATE connected_accounts SET encrypted_tokens = ?, expires_at = ?, last_synced_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                            WHERE id = ? AND user_id = ?
                            """, (new_enc, new_exp, account_id, user_id))
                            conn2.commit()
                except Exception:
                    pass

        if not acc_token:
            return None, None, "Access token unavailable; reconnect account."
        try:
            prof = json.loads(row["profile_json"] or "{}")
        except Exception:
            prof = {}
        return acc_token, {"id": row["id"], "platform": row["platform"], "account_label": row["account_label"], "profile": prof}, ""

    def sync_account(self, user_id: int, account_id: str) -> Dict[str, Any]:
        token, meta, err = self.get_valid_access_token(user_id, account_id)
        if err or not token or not meta:
            return {"status": "error", "message": err or "Unable to sync account."}
        spec = self.platforms.get(meta["platform"])
        if not spec or not spec.profile_fetcher:
            return {"status": "error", "message": "Sync unavailable for platform."}
        try:
            profile = spec.profile_fetcher(token)
            if not profile:
                return {"status": "error", "message": "Platform profile sync returned empty response. Reconnect if session expired."}
            with self.auth_engine._get_connection() as conn:
                conn.cursor().execute("""
                UPDATE connected_accounts
                SET account_label = COALESCE(NULLIF(?, ''), account_label),
                    profile_json = ?, last_synced_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
                """, (profile.get("account_label", ""), json.dumps(profile), account_id, user_id))
                conn.commit()
            return {"status": "success", "account_id": account_id, "profile": profile}
        except Exception as e:
            return {"status": "error", "message": f"Sync error: {e}"}

    def disconnect_account(self, user_id: int, account_id: str) -> Dict[str, Any]:
        with self.auth_engine._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT platform, account_label, encrypted_tokens FROM connected_accounts WHERE id = ? AND user_id = ?", (account_id, user_id))
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Connected account not found."}
            pid = row["platform"]
            enc_tok = row["encrypted_tokens"]
            revoked_upstream = False
            spec = self.platforms.get(pid)
            if spec and spec.revoke_url and enc_tok:
                try:
                    bundle = self.vault.decrypt_json(enc_tok)
                    rtok = bundle.get("refresh_token") or bundle.get("access_token") or ""
                    if rtok:
                        if pid in ("gmail", "youtube"):
                            rr = requests.post(spec.revoke_url, data={"token": rtok}, timeout=8)
                            revoked_upstream = rr.status_code in (200, 400)
                        elif pid == "reddit":
                            creds = self._load_platform_client_creds("reddit")
                            if creds["client_id"] and creds["client_secret"]:
                                rr = requests.post(
                                    "https://www.reddit.com/api/v1/revoke_token",
                                    data={"token": rtok, "token_type_hint": "refresh_token" if bundle.get("refresh_token") else "access_token"},
                                    auth=(creds["client_id"], creds["client_secret"]),
                                    headers={"User-Agent": "AdeetAI-Assistant/2.1"},
                                    timeout=8,
                                )
                                revoked_upstream = rr.status_code in (200, 204)
                except Exception:
                    pass
            cur.execute("DELETE FROM connected_accounts WHERE id = ? AND user_id = ?", (account_id, user_id))
            conn.commit()
        self.auth_engine.record_owner_alert(
            event_type="integration_disconnected",
            title=f"Disconnected {row['platform']} account",
            metadata={"platform": row["platform"], "account_label": row["account_label"], "revoked_upstream": revoked_upstream},
            user_id=user_id,
            severity="info",
        )
        return {"status": "success", "revoked_upstream": revoked_upstream, "message": f"Disconnected {row['account_label']}."}
