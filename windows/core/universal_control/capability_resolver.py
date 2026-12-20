"""
Capability Resolver: Distinguishes honestly between:
- connected_authorized (live token / OAuth / PAT verified for user)
- installed_local (OS desktop CLI/binary verified present)
- awaiting_configuration (requires OAuth client / token / Home Assistant setup)
- available_browser_or_uri (web/URI control supported without external OAuth secret)
- unsupported (platform or OS constraint)
"""

import os
import shutil
from typing import Any, Dict, List, Optional


LOCAL_WINDOWS_BINARIES = {
    "vscode": ("code", os.path.expandvars(r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe")),
    "chrome": ("chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    "edge": ("msedge", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    "brave": ("brave", r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"),
    "firefox": ("firefox", r"C:\Program Files\Mozilla Firefox\firefox.exe"),
    "vlc": ("vlc", r"C:\Program Files\VideoLAN\VLC\vlc.exe"),
    "obs_studio": ("obs64", r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"),
    "pycharm": ("pycharm64",),
    "windows_terminal": ("wt",),
    "powershell": ("powershell",),
    "file_explorer": ("explorer",),
}


def _check_windows_installed(app_id: str) -> bool:
    candidates = LOCAL_WINDOWS_BINARIES.get(app_id, ())
    for c in candidates:
        if os.path.isabs(c):
            if os.path.exists(c):
                return True
        elif shutil.which(c):
            return True
    if app_id in ("clipboard", "screenshots", "windows_settings"):
        return os.name == "nt"
    return False


class CapabilityResolver:
    def __init__(
        self,
        social_oauth=None,
        platform_store=None,
        smart_home=None,
        github_engine=None,
        obscura_status_fn=None,
        config_loader=None,
    ):
        self.social_oauth = social_oauth
        self.platform_store = platform_store
        self.smart_home = smart_home
        self.github_engine = github_engine
        self.obscura_status_fn = obscura_status_fn
        self.config_loader = config_loader

    def resolve_app_state(
        self,
        app_spec: Dict[str, Any],
        user_id: Optional[Any] = None,
        platform: str = "windows",
        android_packages: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        app_id = str(app_spec.get("app_id") or "")
        plat_l = str(platform or "windows").lower()
        supported_plats = [str(p).lower() for p in (app_spec.get("platform") or [])]

        if plat_l not in supported_plats and "web" not in supported_plats:
            return {
                "connection_status": "unsupported",
                "availability": "unsupported",
                "authorized": False,
                "installed": False,
                "ready_tiers": [],
                "reason": f"Not supported on platform '{plat_l}'.",
            }

        connected = False
        authorized = False
        installed = False
        token_expires_at = None
        last_verified = None
        reason = ""
        oauth_platform_map = {
            "gmail": ("gmail",),
            "youtube": ("youtube",),
            "instagram": ("instagram", "instagram_personal"),
            "reddit": ("reddit",),
            "google_calendar": ("google_calendar", "gmail"),
            "google_tasks": ("google_tasks", "gmail"),
            "google_drive": ("google_drive", "gmail"),
        }

        if user_id is not None and self.social_oauth is not None and app_id in oauth_platform_map:
            for plat_key in oauth_platform_map[app_id]:
                try:
                    accts = self.social_oauth.list_connected_accounts(user_id, plat_key)
                except Exception:
                    accts = []
                if accts:
                    connected = True
                    authorized = True
                    token_expires_at = accts[0].get("token_expires_at")
                    last_verified = accts[0].get("updated_at")
                    break

        if not connected and user_id is not None and self.smart_home is not None and app_id in (
            "home_assistant", "smart_lights", "smart_fans", "smart_plugs", "smart_sensors"
        ):
            try:
                ha_st = self.smart_home.get_connection_status(user_id)
                if ha_st.get("connected"):
                    connected = True
                    authorized = True
                    last_verified = ha_st.get("last_verified_at")
            except Exception:
                pass

        if not connected and app_id == "github" and self.github_engine is not None:
            try:
                tok = self.github_engine.get_token()
                if tok:
                    connected = True
                    authorized = True
            except Exception:
                pass

        if app_id == "google_tasks":
            # Built-in Adeet Task / Automation ledger is always authorized for authenticated user
            authorized = user_id is not None

        if plat_l == "windows":
            installed = _check_windows_installed(app_id)
        elif plat_l == "android" and android_packages:
            installed = app_id in android_packages

        if app_id == "obscura_web" and self.obscura_status_fn:
            try:
                obs = self.obscura_status_fn() or {}
                installed = bool(obs.get("available") or obs.get("playwright_available"))
                authorized = True
            except Exception:
                pass

        ready_tiers: List[str] = []
        primary_tier = app_spec.get("control_tier")
        all_tiers = [primary_tier] + list(app_spec.get("fallback_tiers") or [])
        for t in all_tiers:
            if not t:
                continue
            if t == "tier_1_api" and (connected or authorized or app_id == "youtube"):
                ready_tiers.append(t)
            elif t == "tier_2_browser" and plat_l in ("windows", "web"):
                ready_tiers.append(t)
            elif t == "tier_3_desktop" and plat_l == "windows" and installed:
                ready_tiers.append(t)
            elif t == "tier_4_android" and plat_l == "android":
                ready_tiers.append(t)

        auth_type = app_spec.get("authentication_type", "none")
        if connected and authorized:
            availability = "connected_authorized"
            conn_st = "connected"
        elif installed and auth_type == "none":
            availability = "installed_local"
            conn_st = "installed"
            authorized = True
        elif auth_type in ("oauth2", "token", "bot_token", "webhook", "api_key", "pat", "pat_or_oauth"):
            if ready_tiers:
                availability = "available_browser_or_uri" if "tier_2_browser" in ready_tiers or "tier_3_desktop" in ready_tiers or "tier_4_android" in ready_tiers else "awaiting_configuration"
            else:
                availability = "awaiting_configuration"
            conn_st = "disconnected"
            reason = f"Requires {auth_type} authorization for full API control."
        elif "tier_2_browser" in ready_tiers or "tier_4_android" in ready_tiers:
            availability = "available_browser_or_uri"
            conn_st = "available"
            authorized = True
        else:
            availability = "awaiting_configuration"
            conn_st = "not_installed"
            reason = "Not installed or configured on current platform."

        return {
            "connection_status": conn_st,
            "availability": availability,
            "authorized": authorized,
            "installed": installed,
            "ready_tiers": ready_tiers,
            "token_expires_at": token_expires_at,
            "last_verified_at": last_verified,
            "reason": reason,
        }
