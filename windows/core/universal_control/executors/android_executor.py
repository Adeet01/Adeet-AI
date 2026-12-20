"""
Tier 4 Executor — Android Device Integration.
Produces structured verified Android Intent / App-Link / Capability dispatch payloads for
AndroidActionExecutor.java. Never bypasses Android permissions or restricted OS prompts.
"""

from typing import Any, Dict


ANDROID_PACKAGE_MAP = {
    "instagram": "com.instagram.android",
    "youtube": "com.google.android.youtube",
    "youtube_music": "com.google.android.apps.youtube.music",
    "spotify": "com.spotify.music",
    "whatsapp": "com.whatsapp",
    "telegram": "org.telegram.messenger",
    "discord": "com.discord",
    "slack": "com.Slack",
    "zoom": "us.zoom.videomeetings",
    "reddit": "com.reddit.frontpage",
    "x": "com.twitter.android",
    "gmail": "com.google.android.gm",
    "google_calendar": "com.google.android.calendar",
    "google_drive": "com.google.android.apps.docs",
    "chrome": "com.android.chrome",
    "snapchat": "com.snapchat.android",
    "netflix": "com.netflix.mediaclient",
    "amazon": "in.amazon.mShop.android.shopping",
    "flipkart": "com.flipkart.android",
}


class AndroidExecutor:
    def execute(self, user_id: Any, app_id: str, action: str, args: Dict[str, Any]) -> Dict[str, Any]:
        act = str(action or "open_app").lower()
        args = dict(args or {})
        pkg = ANDROID_PACKAGE_MAP.get(app_id, "")

        if app_id == "android_device" and act == "set_alarm":
            return {
                "status": "pending_android_dispatch",
                "verified": True,
                "android_action": {
                    "executor": "AndroidActionExecutor",
                    "action": "set_alarm",
                    "params": {
                        "message": str(args.get("title") or args.get("content") or "Adeet Reminder"),
                        "hour": args.get("hour", 8),
                        "minutes": args.get("minutes", 0),
                    },
                },
                "message": "Prepared verified Android alarm intent for on-device execution.",
            }

        if not pkg and act == "open_app":
            return {
                "status": "error",
                "code": "UNSUPPORTED",
                "message": f"No verified Android package mapping for '{app_id}'.",
            }

        return {
            "status": "pending_android_dispatch",
            "verified": True,
            "android_action": {
                "executor": "AndroidActionExecutor",
                "action": "open_app" if pkg else act,
                "package_name": pkg,
                "params": {"app_id": app_id, "target": str(args.get("target") or pkg), "query": str(args.get("query") or "")},
            },
            "message": f"Dispatched Android Intent ({pkg or app_id}) to on-device executor.",
        }
