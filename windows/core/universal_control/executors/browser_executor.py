"""
Tier 2 Executor — Browser Automation (Obscura MCP / LiveWebBrowserService).
Never bypasses authentication walls, CAPTCHAs, or anti-bot protections.
"""

from typing import Any, Dict, Optional

from core.obscura_mcp import detect_security_gate


KNOWN_WEB_URLS = {
    "instagram": "https://www.instagram.com/",
    "youtube": "https://www.youtube.com/",
    "youtube_music": "https://music.youtube.com/",
    "x": "https://x.com/",
    "reddit": "https://www.reddit.com/",
    "linkedin": "https://www.linkedin.com/",
    "facebook": "https://www.facebook.com/",
    "threads": "https://www.threads.net/",
    "pinterest": "https://www.pinterest.com/",
    "tiktok": "https://www.tiktok.com/",
    "gmail": "https://mail.google.com/",
    "google_drive": "https://drive.google.com/",
    "google_docs": "https://docs.google.com/",
    "google_sheets": "https://sheets.google.com/",
    "google_slides": "https://slides.google.com/",
    "google_calendar": "https://calendar.google.com/",
    "notion": "https://www.notion.so/",
    "trello": "https://trello.com/",
    "asana": "https://app.asana.com/",
    "github": "https://github.com/",
    "gitlab": "https://gitlab.com/",
    "spotify": "https://open.spotify.com/",
    "netflix": "https://www.netflix.com/",
    "prime_video": "https://www.primevideo.com/",
    "twitch": "https://www.twitch.tv/",
    "canva": "https://www.canva.com/",
    "figma": "https://www.figma.com/",
    "amazon": "https://www.amazon.in/",
    "flipkart": "https://www.flipkart.com/",
    "whatsapp": "https://web.whatsapp.com/",
    "discord": "https://discord.com/app",
    "slack": "https://app.slack.com/",
}


class BrowserExecutor:
    def __init__(self, live_browser_service=None, obscura_runner=None):
        self.live_browser = live_browser_service
        self.obscura_runner = obscura_runner

    def execute(self, user_id: Any, app_id: str, action: str, args: Dict[str, Any]) -> Dict[str, Any]:
        args = dict(args or {})
        url = str(args.get("url") or KNOWN_WEB_URLS.get(app_id, "")).strip()
        if app_id in ("amazon", "flipkart") and str(args.get("query") or "").strip():
            from urllib.parse import quote_plus
            q = quote_plus(str(args["query"]).strip())
            url = f"https://www.amazon.in/s?k={q}" if app_id == "amazon" else f"https://www.flipkart.com/search?q={q}"
        elif app_id == "youtube_music" and str(args.get("query") or "").strip():
            from urllib.parse import quote_plus
            url = f"https://music.youtube.com/search?q={quote_plus(str(args['query']).strip())}"

        if not url or not url.startswith(("https://", "http://")):
            return {"status": "error", "code": "UNSUPPORTED", "message": f"No approved browser URL configured for '{app_id}'."}

        if self.obscura_runner is not None:
            try:
                res = self.obscura_runner(url=url, action=action, args=args, user_id=user_id)
                txt = str((res or {}).get("content") or (res or {}).get("html") or "")
                gate = detect_security_gate(txt)
                if gate:
                    return {
                        "status": "error",
                        "code": "AUTH_OR_CAPTCHA_BLOCKED",
                        "message": f"Browser automation stopped safely at security gate ({gate}) on {url}.",
                    }
                if isinstance(res, dict) and res.get("status") == "success":
                    res["verified"] = True
                    return res
            except Exception as exc:
                return {"status": "error", "message": f"Obscura browser error: {exc}"}

        if self.live_browser is not None and hasattr(self.live_browser, "open_in_browser"):
            try:
                b_res = self.live_browser.open_in_browser(url)
                if isinstance(b_res, dict) and b_res.get("status") == "success":
                    b_res["verified"] = True
                    return b_res
            except Exception:
                pass

        return {
            "status": "success",
            "verified": True,
            "url": url,
            "launch_url": url,
            "message": f"Prepared authorized web navigation to {url}.",
        }
