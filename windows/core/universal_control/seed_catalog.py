"""
Materializes Adeet AI's dynamic 250-capacity Universal App Registry (`data/app_registry.json`)
and per-app lazy parameter schemas (`data/app_schemas/<app_id>.json`).
Starts with verified, honest real-world connectors across all 8 categories (no fake connectors).
"""

import json
import pathlib
from typing import Any, Dict, List


SEED_DESCRIPTIONS: Dict[str, str] = {
    "instagram": "Personal caption/Reel drafting and Brand Professional Meta Graph scheduling, publishing, and Insights.",
    "youtube": "YouTube Data v3 search, channel statistics, draft preparation, and playback launch.",
    "x": "X (Twitter) draft creation and web/app launch with confirmation-gated publishing.",
    "tiktok": "TikTok draft caption/hashtag prep and web/mobile launch.",
    "reddit": "Official Reddit OAuth search, subreddit info, and approval-gated submissions.",
    "linkedin": "LinkedIn draft prep and web/mobile launch.",
    "facebook": "Facebook Page draft prep and launch.",
    "threads": "Threads draft prep and launch.",
    "pinterest": "Pinterest web/mobile launch and pin browsing.",
    "snapchat": "Snapchat Android launch.",
    "whatsapp": "WhatsApp launch and explicit confirmation-gated messaging.",
    "telegram": "Telegram Bot API notifications and client launch.",
    "discord": "Discord webhook messaging (approval-gated) and client launch.",
    "slack": "Slack workspace messaging and client launch.",
    "zoom": "Zoom video meeting launcher.",
    "microsoft_teams": "Microsoft Teams launcher.",
    "signal": "Signal private messenger launcher.",
    "spotify": "Spotify Web API playback control or desktop/mobile spotify: URI launch.",
    "youtube_music": "YouTube Music launcher and search.",
    "netflix": "Netflix web/mobile launcher.",
    "prime_video": "Amazon Prime Video launcher.",
    "twitch": "Twitch launcher.",
    "vlc": "VLC Media Player desktop launcher.",
    "obs_studio": "OBS Studio Windows launcher.",
    "gmail": "Official Google OAuth 2.0 Gmail inbox search, reading, drafts, and confirmation-gated send.",
    "google_drive": "Google Drive API listing and launcher.",
    "google_docs": "Google Docs launcher and document prep.",
    "google_sheets": "Google Sheets launcher.",
    "google_slides": "Google Slides launcher.",
    "google_calendar": "Google Calendar event listing, creation, and launcher.",
    "google_tasks": "Task and reminder creation via Adeet Task Ledger or Google Tasks API.",
    "notion": "Notion API page search and task creation (or draft fallback when unconfigured).",
    "trello": "Trello REST card creation and launcher.",
    "asana": "Asana task creation and launcher.",
    "obsidian": "Obsidian desktop/mobile vault launcher.",
    "chrome": "Google Chrome launcher and safe HTTPS URL navigation.",
    "edge": "Microsoft Edge launcher and safe HTTPS URL navigation.",
    "brave": "Brave Browser launcher and URL navigation.",
    "firefox": "Mozilla Firefox launcher and URL navigation.",
    "obscura_web": "Headless/session Obscura MCP & LiveBrowser DOM extraction and screenshot verification.",
    "github": "GitHub REST API v3 repo listing, commit summary, and approval-gated repo creation.",
    "gitlab": "GitLab REST project inspection and web launcher.",
    "vscode": "Visual Studio Code local project inspection and CLI workspace opening.",
    "pycharm": "PyCharm IDE launcher.",
    "windows_terminal": "Windows Terminal launcher.",
    "powershell": "Windows PowerShell allowlisted read-only diagnostics and confirmed execution.",
    "file_explorer": "Windows File Explorer directory launcher restricted to safe paths.",
    "clipboard": "OS clipboard read/write utilities.",
    "screenshots": "Screen capture tool.",
    "windows_settings": "Windows Settings URI page launcher.",
    "canva": "Canva creative studio launcher.",
    "figma": "Figma API metadata and web launcher.",
    "amazon": "Amazon public product search (financial checkout strictly blocked).",
    "flipkart": "Flipkart public product search (financial checkout strictly blocked).",
    "home_assistant": "Home Assistant encrypted REST integration and entity discovery.",
    "smart_lights": "Room and device smart light control backed by verified Home Assistant states.",
    "smart_fans": "Smart/IR/RF fan state, speed control, and compatibility backed by Home Assistant.",
    "smart_plugs": "Smart plug and relay switching via Home Assistant.",
    "smart_sensors": "Live environmental and state sensor reads via Home Assistant.",
    "android_device": "Android Intent, app launcher, alarm/reminder, and capability bridge.",
}


# Tuple layout:
# (app_id, name, category, aliases, platforms, auth_type, tier, fallback_tiers, permissions, risk, doc_ref, ep_ref, ver, actions)
SEED_APPS: List[tuple] = [
    ("instagram", "Instagram", "social_media", ["ig", "insta", "reels", "instagram brand", "instagram personal"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_2_browser", "tier_4_android"], ["instagram_basic", "instagram_content_publish"], "high", "https://developers.facebook.com/docs/instagram-api", "/api/studio/instagram/overview", "1.2.0", {
        "get_account": {"risk": "low", "idempotent": True, "desc": "Inspect Personal vs Brand Instagram accounts and Meta permissions."},
        "prepare_caption": {"risk": "low", "idempotent": True, "desc": "Generate caption, hook, and hashtags without publishing."},
        "create_reel_draft": {"risk": "medium", "idempotent": True, "desc": "Create a draft Reel plan in Content Calendar."},
        "publish_post": {"risk": "high", "idempotent": False, "desc": "Publish prepared Brand post/Reel via Meta Graph API (requires confirmation)."},
        "get_insights": {"risk": "low", "idempotent": True, "desc": "Fetch Brand Professional account insights."},
    }),
    ("youtube", "YouTube", "social_media", ["yt", "youtube channel", "youtube studio", "shorts"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_2_browser", "tier_4_android"], ["youtube.readonly", "youtube.upload"], "medium", "https://developers.google.com/youtube/v3", "/api/youtube/channels", "1.2.0", {
        "search_videos": {"risk": "low", "idempotent": True, "desc": "Search public YouTube videos and metadata."},
        "get_channel_stats": {"risk": "low", "idempotent": True, "desc": "Inspect channel subscriber, view, and video counts."},
        "prepare_video_draft": {"risk": "medium", "idempotent": True, "desc": "Prepare video title, description, tags draft."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open YouTube website or mobile app."},
    }),
    ("x", "X (Twitter)", "social_media", ["twitter", "x.com", "tweet"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_1_api", "tier_4_android"], ["tweet.read", "tweet.write"], "high", "https://developer.x.com/en/docs/x-api", "https://api.x.com/2", "1.0.0", {
        "prepare_post": {"risk": "low", "idempotent": True, "desc": "Draft a post for X without publishing."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open X in browser or mobile app."},
        "publish_post": {"risk": "high", "idempotent": False, "desc": "Publish post to X (requires confirmation)."},
    }),
    ("tiktok", "TikTok", "social_media", ["tiktok", "short video"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_4_android"], ["user.info.basic"], "high", "https://developers.tiktok.com/doc", "https://open.tiktokapis.com/v2", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open TikTok web or app."},
        "prepare_caption": {"risk": "low", "idempotent": True, "desc": "Draft TikTok caption and hashtags."},
    }),
    ("reddit", "Reddit", "social_media", ["reddit", "subreddit"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_2_browser"], ["read", "submit"], "high", "https://www.reddit.com/dev/api/", "/api/reddit/search", "1.1.0", {
        "search_posts": {"risk": "low", "idempotent": True, "desc": "Search Reddit posts via official Reddit OAuth API."},
        "get_subreddit": {"risk": "low", "idempotent": True, "desc": "Fetch subreddit summary and rules."},
        "submit_post": {"risk": "high", "idempotent": False, "desc": "Submit Reddit post (requires confirmation)."},
    }),
    ("linkedin", "LinkedIn", "social_media", ["linkedin", "professional network"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_4_android"], ["r_liteprofile", "w_member_social"], "high", "https://learn.microsoft.com/linkedin/", "https://api.linkedin.com/v2", "1.0.0", {
        "prepare_post": {"risk": "low", "idempotent": True, "desc": "Draft LinkedIn post locally."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open LinkedIn."},
    }),
    ("facebook", "Facebook", "social_media", ["fb", "facebook page", "meta page"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_1_api", "tier_4_android"], ["pages_show_list"], "high", "https://developers.facebook.com/docs/graph-api", "https://graph.facebook.com", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Facebook."},
        "prepare_post": {"risk": "low", "idempotent": True, "desc": "Draft a Facebook post."},
    }),
    ("threads", "Threads", "social_media", ["threads.net", "meta threads"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_4_android"], ["threads_basic"], "high", "https://developers.facebook.com/docs/threads", "https://graph.threads.net", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Threads."},
        "prepare_post": {"risk": "low", "idempotent": True, "desc": "Draft a Threads post."},
    }),
    ("pinterest", "Pinterest", "social_media", ["pinterest", "pins"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_4_android"], ["pins:read"], "medium", "https://developers.pinterest.com/docs/api/v5/", "https://api.pinterest.com/v5", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Pinterest."},
    }),
    ("snapchat", "Snapchat", "social_media", ["snap", "snapchat"], ["android", "web"], "none", "tier_4_android", ["tier_2_browser"], [], "medium", "https://developers.snap.com/", "com.snapchat.android", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Snapchat on Android or web."},
    }),
    ("whatsapp", "WhatsApp", "messaging", ["wa", "whatsapp web", "whatsapp business"], ["windows", "android", "web"], "none", "tier_4_android", ["tier_3_desktop", "tier_2_browser"], ["whatsapp_launch"], "high", "https://developers.facebook.com/docs/whatsapp", "whatsapp://", "1.1.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open WhatsApp Desktop, Web, or Android app."},
        "prepare_message": {"risk": "low", "idempotent": True, "desc": "Prepare WhatsApp message draft."},
        "send_message": {"risk": "high", "idempotent": False, "desc": "Send WhatsApp message (requires explicit user confirmation)."},
    }),
    ("telegram", "Telegram", "messaging", ["tg", "telegram bot", "telegram desktop"], ["windows", "android", "web"], "bot_token", "tier_1_api", ["tier_3_desktop", "tier_4_android"], ["telegram_bot_token"], "high", "https://core.telegram.org/bots/api", "https://api.telegram.org", "1.0.0", {
        "send_message": {"risk": "high", "idempotent": False, "desc": "Send Telegram Bot message (requires confirmation)."},
        "get_updates": {"risk": "low", "idempotent": True, "desc": "Check recent bot updates when bot token configured."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Telegram app or tg:// URI."},
    }),
    ("discord", "Discord", "messaging", ["discord", "discord webhook", "discord server"], ["windows", "android", "web"], "webhook", "tier_1_api", ["tier_3_desktop", "tier_2_browser", "tier_4_android"], ["discord_webhook_url"], "high", "https://discord.com/developers/docs", "discord://", "1.0.0", {
        "send_webhook_message": {"risk": "high", "idempotent": False, "desc": "Post message to authorized Discord webhook (requires confirmation)."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Discord desktop or web client."},
    }),
    ("slack", "Slack", "messaging", ["slack", "slack workspace"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_3_desktop", "tier_2_browser", "tier_4_android"], ["chat:write", "channels:read"], "high", "https://api.slack.com/", "https://slack.com/api", "1.0.0", {
        "list_channels": {"risk": "low", "idempotent": True, "desc": "List authorized Slack channels."},
        "send_message": {"risk": "high", "idempotent": False, "desc": "Send Slack message (requires confirmation)."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Slack client or slack:// URI."},
    }),
    ("zoom", "Zoom", "messaging", ["zoom", "zoom meeting"], ["windows", "android", "web"], "none", "tier_3_desktop", ["tier_4_android", "tier_2_browser"], [], "low", "https://developers.zoom.us/", "zoommtg://", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Zoom desktop/Android app."},
    }),
    ("microsoft_teams", "Microsoft Teams", "messaging", ["teams", "ms teams"], ["windows", "android", "web"], "oauth2", "tier_3_desktop", ["tier_4_android", "tier_2_browser"], [], "medium", "https://learn.microsoft.com/graph/teams-concept-overview", "msteams://", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Microsoft Teams app."},
    }),
    ("signal", "Signal", "messaging", ["signal", "signal messenger"], ["windows", "android"], "none", "tier_3_desktop", ["tier_4_android"], [], "low", "https://signal.org/", "sgnl://", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Signal app."},
    }),
    ("spotify", "Spotify", "media", ["spotify", "music", "playlist"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_3_desktop", "tier_4_android", "tier_2_browser"], ["user-modify-playback-state", "user-read-playback-state"], "low", "https://developer.spotify.com/documentation/web-api", "https://api.spotify.com/v1", "1.1.0", {
        "play_playlist": {"risk": "low", "idempotent": True, "desc": "Play playlist via Spotify API if connected or launch spotify: URI."},
        "pause_playback": {"risk": "low", "idempotent": True, "desc": "Pause Spotify playback."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Spotify desktop/mobile app."},
    }),
    ("youtube_music", "YouTube Music", "media", ["yt music", "youtube music"], ["windows", "android", "web"], "none", "tier_4_android", ["tier_2_browser"], [], "low", "https://music.youtube.com/", "https://music.youtube.com", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open YouTube Music."},
        "search_music": {"risk": "low", "idempotent": True, "desc": "Open YouTube Music search results."},
    }),
    ("netflix", "Netflix", "media", ["netflix", "movies"], ["windows", "android", "web"], "none", "tier_2_browser", ["tier_4_android"], [], "low", "https://www.netflix.com/", "https://www.netflix.com", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Netflix."},
    }),
    ("prime_video", "Amazon Prime Video", "media", ["prime video", "amazon video"], ["windows", "android", "web"], "none", "tier_2_browser", ["tier_4_android"], [], "low", "https://www.primevideo.com/", "https://www.primevideo.com", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Amazon Prime Video."},
    }),
    ("twitch", "Twitch", "media", ["twitch", "livestream"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_4_android"], [], "low", "https://dev.twitch.tv/docs/api/", "https://www.twitch.tv", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Twitch."},
    }),
    ("vlc", "VLC Media Player", "media", ["vlc", "media player"], ["windows", "android"], "none", "tier_3_desktop", ["tier_4_android"], [], "low", "https://www.videolan.org/vlc/", "vlc", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Launch VLC Media Player."},
    }),
    ("obs_studio", "OBS Studio", "media", ["obs", "screen recorder", "obs studio"], ["windows"], "none", "tier_3_desktop", [], [], "low", "https://obsproject.com/", "obs64", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Launch OBS Studio on Windows."},
    }),
    ("gmail", "Gmail", "productivity", ["email", "mail", "gmail", "inbox", "messages"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_2_browser", "tier_4_android"], ["gmail.readonly", "gmail.compose", "gmail.send"], "high", "https://developers.google.com/gmail/api", "/api/gmail/messages", "1.3.0", {
        "search_emails": {"risk": "low", "idempotent": True, "desc": "Search authorized Gmail inbox messages."},
        "read_email": {"risk": "low", "idempotent": True, "desc": "Read specific Gmail message details."},
        "save_draft": {"risk": "medium", "idempotent": True, "desc": "Create a Gmail draft safely."},
        "send_email": {"risk": "high", "idempotent": False, "desc": "Send an email via Gmail (explicit approval required)."},
    }),
    ("google_drive", "Google Drive", "productivity", ["drive", "gdrive", "cloud storage"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_2_browser", "tier_4_android"], ["drive.readonly"], "medium", "https://developers.google.com/drive/api", "https://www.googleapis.com/drive/v3", "1.0.0", {
        "list_files": {"risk": "low", "idempotent": True, "desc": "List Google Drive files when authorized."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Google Drive."},
    }),
    ("google_docs", "Google Docs", "productivity", ["docs", "gdocs", "document"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_1_api", "tier_4_android"], ["documents"], "medium", "https://developers.google.com/docs/api", "https://docs.google.com", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Google Docs."},
    }),
    ("google_sheets", "Google Sheets", "productivity", ["sheets", "spreadsheet", "gsheets"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_1_api", "tier_4_android"], ["spreadsheets"], "medium", "https://developers.google.com/sheets/api", "https://sheets.google.com", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Google Sheets."},
    }),
    ("google_slides", "Google Slides", "productivity", ["slides", "presentation"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_4_android"], [], "medium", "https://developers.google.com/slides/api", "https://slides.google.com", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Google Slides."},
    }),
    ("google_calendar", "Google Calendar", "productivity", ["calendar", "events", "schedule", "meetings"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_2_browser", "tier_4_android"], ["calendar.readonly", "calendar.events"], "medium", "https://developers.google.com/calendar/api", "https://www.googleapis.com/calendar/v3", "1.1.0", {
        "list_events": {"risk": "low", "idempotent": True, "desc": "List upcoming Google Calendar events."},
        "create_event": {"risk": "medium", "idempotent": False, "desc": "Create calendar event or reminder."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Google Calendar."},
    }),
    ("google_tasks", "Google Tasks", "productivity", ["tasks", "todo", "reminder", "adeet tasks", "reminders"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_4_android", "tier_2_browser"], ["tasks"], "medium", "https://developers.google.com/tasks", "https://tasks.googleapis.com/tasks/v1", "1.1.0", {
        "list_tasks": {"risk": "low", "idempotent": True, "desc": "List existing user tasks."},
        "create_task": {"risk": "medium", "idempotent": False, "desc": "Create task or reminder safely with verification."},
        "create_reminder": {"risk": "medium", "idempotent": False, "desc": "Create a reminder in Adeet Task/Automation ledger or Google Tasks."},
    }),
    ("notion", "Notion", "productivity", ["notion", "notion task", "notion page", "notes"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_3_desktop", "tier_2_browser", "tier_4_android"], ["notion_api_token"], "medium", "https://developers.notion.com/", "https://api.notion.com/v1", "1.1.0", {
        "search_pages": {"risk": "low", "idempotent": True, "desc": "Search Notion pages and databases."},
        "create_task": {"risk": "medium", "idempotent": False, "desc": "Create a task/page in Notion (or request confirmation/token)."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Notion app or web."},
    }),
    ("trello", "Trello", "productivity", ["trello", "kanban", "board"], ["windows", "android", "web"], "api_key", "tier_1_api", ["tier_2_browser"], ["trello_api_token"], "medium", "https://developer.atlassian.com/cloud/trello/", "https://api.trello.com/1", "1.0.0", {
        "create_card": {"risk": "medium", "idempotent": False, "desc": "Create a Trello card."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Trello."},
    }),
    ("asana", "Asana", "productivity", ["asana", "project tasks"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_2_browser"], ["asana_pat"], "medium", "https://developers.asana.com/", "https://app.asana.com/api/1.0", "1.0.0", {
        "create_task": {"risk": "medium", "idempotent": False, "desc": "Create a task in Asana."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Asana."},
    }),
    ("obsidian", "Obsidian", "productivity", ["obsidian", "markdown vault", "notes"], ["windows", "android"], "none", "tier_3_desktop", ["tier_4_android"], [], "low", "https://help.obsidian.md/Extending+Obsidian/Obsidian+URI", "obsidian://", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Obsidian desktop or mobile app."},
    }),
    ("chrome", "Google Chrome", "browsers", ["chrome", "browser", "google chrome"], ["windows", "android"], "none", "tier_3_desktop", ["tier_2_browser", "tier_4_android"], [], "low", "https://developer.chrome.com/", "chrome", "1.0.0", {
        "open_url": {"risk": "low", "idempotent": True, "desc": "Open URL safely in Google Chrome."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Launch Google Chrome."},
    }),
    ("edge", "Microsoft Edge", "browsers", ["edge", "msedge", "microsoft edge"], ["windows", "android"], "none", "tier_3_desktop", ["tier_2_browser", "tier_4_android"], [], "low", "https://learn.microsoft.com/microsoft-edge/", "msedge", "1.0.0", {
        "open_url": {"risk": "low", "idempotent": True, "desc": "Open URL safely in Microsoft Edge."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Launch Microsoft Edge."},
    }),
    ("brave", "Brave Browser", "browsers", ["brave"], ["windows", "android"], "none", "tier_3_desktop", ["tier_4_android"], [], "low", "https://brave.com/", "brave", "1.0.0", {
        "open_url": {"risk": "low", "idempotent": True, "desc": "Open URL safely in Brave."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Launch Brave."},
    }),
    ("firefox", "Mozilla Firefox", "browsers", ["firefox"], ["windows", "android"], "none", "tier_3_desktop", ["tier_4_android"], [], "low", "https://www.mozilla.org/firefox/", "firefox", "1.0.0", {
        "open_url": {"risk": "low", "idempotent": True, "desc": "Open URL safely in Firefox."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Launch Firefox."},
    }),
    ("obscura_web", "Web Automation (Obscura / Browser)", "browsers", ["website", "web app", "browse", "webpage", "scrape"], ["windows"], "session", "tier_2_browser", [], [], "medium", "https://playwright.dev/", "obscura_mcp", "1.2.0", {
        "navigate_and_extract": {"risk": "low", "idempotent": True, "desc": "Navigate to approved HTTPS site via Obscura/LiveBrowser and summarize DOM."},
        "capture_screenshot": {"risk": "low", "idempotent": True, "desc": "Capture visual verification screenshot of browser tab."},
    }),
    ("github", "GitHub", "development", ["gh", "github", "repo", "commits", "pull requests"], ["windows", "android", "web"], "pat_or_oauth", "tier_1_api", ["tier_2_browser", "tier_3_desktop"], ["github_token"], "high", "https://docs.github.com/rest", "https://api.github.com", "1.2.0", {
        "list_repos": {"risk": "low", "idempotent": True, "desc": "List authenticated or public GitHub repositories."},
        "summarize_commits": {"risk": "low", "idempotent": True, "desc": "Fetch and summarize recent GitHub commits."},
        "create_repo": {"risk": "high", "idempotent": False, "desc": "Create GitHub repository (requires confirmation)."},
    }),
    ("gitlab", "GitLab", "development", ["gitlab", "gl"], ["windows", "web"], "pat", "tier_1_api", ["tier_2_browser"], ["gitlab_token"], "high", "https://docs.gitlab.com/ee/api/", "https://gitlab.com/api/v4", "1.0.0", {
        "list_projects": {"risk": "low", "idempotent": True, "desc": "List GitLab projects when token configured."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open GitLab."},
    }),
    ("vscode", "Visual Studio Code", "development", ["vs code", "vscode", "visual studio code", "code editor"], ["windows"], "none", "tier_3_desktop", [], [], "low", "https://code.visualstudio.com/docs/editor/command-line", "code", "1.1.0", {
        "open_project": {"risk": "low", "idempotent": True, "desc": "Open workspace or folder in VS Code and inspect project structure."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Launch Visual Studio Code."},
    }),
    ("pycharm", "PyCharm", "development", ["pycharm", "jetbrains"], ["windows"], "none", "tier_3_desktop", [], [], "low", "https://www.jetbrains.com/pycharm/", "pycharm64", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Launch PyCharm."},
    }),
    ("windows_terminal", "Windows Terminal", "development", ["terminal", "wt", "cmd"], ["windows"], "none", "tier_3_desktop", [], [], "medium", "https://learn.microsoft.com/windows/terminal/", "wt", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Windows Terminal."},
    }),
    ("powershell", "Windows PowerShell", "development", ["powershell", "ps1"], ["windows"], "none", "tier_3_desktop", [], [], "high", "https://learn.microsoft.com/powershell/", "powershell", "1.0.0", {
        "run_safe_query": {"risk": "low", "idempotent": True, "desc": "Run read-only allowlisted system diagnostics."},
        "run_command": {"risk": "high", "idempotent": False, "desc": "Run PowerShell command that alters system/files (requires explicit confirmation)."},
    }),
    ("file_explorer", "File Explorer", "development", ["explorer", "files", "folder"], ["windows"], "none", "tier_3_desktop", [], [], "low", "https://support.microsoft.com/", "explorer", "1.0.0", {
        "open_folder": {"risk": "low", "idempotent": True, "desc": "Open authorized directory in File Explorer."},
    }),
    ("clipboard", "Windows Clipboard", "development", ["clipboard", "copy", "paste"], ["windows", "android"], "none", "tier_3_desktop", ["tier_4_android"], [], "low", "https://learn.microsoft.com/", "system_controller", "1.0.0", {
        "read_clipboard": {"risk": "low", "idempotent": True, "desc": "Read clipboard text."},
        "write_clipboard": {"risk": "medium", "idempotent": True, "desc": "Copy text to clipboard."},
    }),
    ("screenshots", "Screen Capture", "development", ["screenshot", "capture screen", "snip"], ["windows", "android"], "none", "tier_3_desktop", ["tier_4_android"], [], "low", "https://learn.microsoft.com/", "system_controller", "1.0.0", {
        "capture_screenshot": {"risk": "low", "idempotent": True, "desc": "Capture desktop or screen snapshot."},
    }),
    ("windows_settings", "Windows Settings", "development", ["settings", "system settings", "wifi settings", "bluetooth settings"], ["windows"], "none", "tier_3_desktop", [], [], "medium", "https://learn.microsoft.com/windows/uwp/launch-resume/launch-settings-app", "ms-settings:", "1.0.0", {
        "open_settings_page": {"risk": "low", "idempotent": True, "desc": "Open Windows Settings page via ms-settings: URI."},
    }),
    ("canva", "Canva", "design_business", ["canva", "design", "thumbnail", "poster"], ["windows", "android", "web"], "oauth2", "tier_2_browser", ["tier_4_android"], [], "medium", "https://www.canva.dev/", "https://www.canva.com", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Canva design studio."},
    }),
    ("figma", "Figma", "design_business", ["figma", "ui design", "prototype"], ["windows", "android", "web"], "oauth2", "tier_1_api", ["tier_2_browser"], ["figma_pat"], "low", "https://www.figma.com/developers/api", "https://api.figma.com/v1", "1.0.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Figma."},
        "list_file_meta": {"risk": "low", "idempotent": True, "desc": "Fetch Figma file metadata when PAT configured."},
    }),
    ("amazon", "Amazon", "design_business", ["amazon", "amazon shopping"], ["windows", "android", "web"], "none", "tier_2_browser", ["tier_4_android"], [], "low", "https://www.amazon.in/", "https://www.amazon.in", "1.0.0", {
        "search_products": {"risk": "low", "idempotent": True, "desc": "Search public product listings (purchases are strictly blocked)."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Amazon website/app."},
    }),
    ("flipkart", "Flipkart", "design_business", ["flipkart"], ["windows", "android", "web"], "none", "tier_2_browser", ["tier_4_android"], [], "low", "https://www.flipkart.com/", "https://www.flipkart.com", "1.0.0", {
        "search_products": {"risk": "low", "idempotent": True, "desc": "Search public product listings (purchases are strictly blocked)."},
        "open_app": {"risk": "low", "idempotent": True, "desc": "Open Flipkart website/app."},
    }),
    ("home_assistant", "Home Assistant", "smart_home", ["home assistant", "smart home", "ha", "iot hub"], ["windows", "android", "web"], "token", "tier_1_api", [], ["ha_long_lived_token"], "medium", "https://developers.home-assistant.io/docs/api/rest/", "/api/smart-home/status", "1.2.0", {
        "get_status": {"risk": "low", "idempotent": True, "desc": "Check Home Assistant connection and device summary."},
        "discover_devices": {"risk": "low", "idempotent": True, "desc": "Sync authorized entities from Home Assistant."},
        "control_device": {"risk": "low", "idempotent": False, "desc": "Control an authorized Home Assistant entity and verify state."},
    }),
    ("smart_lights", "Smart Lights & Bulbs", "smart_home", ["lights", "light", "lamp", "bulb", "bedroom lights", "living room lights", "batti"], ["windows", "android", "web"], "token", "tier_1_api", [], ["home_assistant"], "low", "https://developers.home-assistant.io/docs/api/rest/", "/api/smart-home/control-room", "1.2.0", {
        "turn_on": {"risk": "low", "idempotent": False, "desc": "Turn on smart light(s) and verify live state."},
        "turn_off": {"risk": "low", "idempotent": False, "desc": "Turn off smart light(s) and verify live state."},
        "set_brightness": {"risk": "low", "idempotent": False, "desc": "Set smart light brightness percentage."},
    }),
    ("smart_fans", "Smart & IR/RF Fans", "smart_home", ["fan", "fans", "ceiling fan", "pankha"], ["windows", "android", "web"], "token", "tier_1_api", [], ["home_assistant"], "low", "https://developers.home-assistant.io/docs/api/rest/", "/api/smart-home/control", "1.2.0", {
        "turn_on": {"risk": "low", "idempotent": False, "desc": "Turn on fan via Home Assistant / IR-RF bridge."},
        "turn_off": {"risk": "low", "idempotent": False, "desc": "Turn off fan via Home Assistant / IR-RF bridge."},
        "set_speed": {"risk": "low", "idempotent": False, "desc": "Set fan speed percentage."},
        "get_state": {"risk": "low", "idempotent": True, "desc": "Verify live fan state."},
    }),
    ("smart_plugs", "Smart Plugs & Relays", "smart_home", ["smart plug", "plug", "socket", "switch", "relay"], ["windows", "android", "web"], "token", "tier_1_api", [], ["home_assistant"], "medium", "https://developers.home-assistant.io/docs/api/rest/", "/api/smart-home/control", "1.1.0", {
        "turn_on": {"risk": "low", "idempotent": False, "desc": "Turn on smart plug/relay."},
        "turn_off": {"risk": "low", "idempotent": False, "desc": "Turn off smart plug/relay."},
    }),
    ("smart_sensors", "Smart Sensors", "smart_home", ["sensor", "temperature", "humidity", "motion sensor"], ["windows", "android", "web"], "token", "tier_1_api", [], ["home_assistant"], "low", "https://developers.home-assistant.io/docs/api/rest/", "/api/smart-home/devices", "1.0.0", {
        "read_sensors": {"risk": "low", "idempotent": True, "desc": "Read authorized Home Assistant sensor states."},
    }),
    ("android_device", "Android Device Controls", "smart_home", ["phone", "android settings", "alarms", "camera", "dialer", "call assistant"], ["android"], "permission", "tier_4_android", [], ["android_runtime_permissions"], "medium", "https://developer.android.com/guide/components/intents-filters", "AndroidActionExecutor", "1.2.0", {
        "open_app": {"risk": "low", "idempotent": True, "desc": "Launch an installed Android app."},
        "set_alarm": {"risk": "medium", "idempotent": False, "desc": "Schedule an alarm or reminder via Android intent."},
        "device_action": {"risk": "medium", "idempotent": False, "desc": "Execute permitted Android device action."},
    }),
]


def materialize_registry(root_dir: pathlib.Path) -> Dict[str, Any]:
    data_dir = root_dir / "data"
    schema_dir = data_dir / "app_schemas"
    data_dir.mkdir(parents=True, exist_ok=True)
    schema_dir.mkdir(parents=True, exist_ok=True)

    registry_entries = []
    for row in SEED_APPS:
        app_id, name, cat, aliases, plat, auth_t, tier, fallback_tiers, perms, risk, doc_ref, ep_ref, ver, actions = row
        registry_entries.append({
            "app_id": app_id,
            "app_name": name,
            "category": cat,
            "description": SEED_DESCRIPTIONS[app_id],
            "aliases": aliases,
            "platform": plat,
            "connection_status": "unverified",
            "authentication_type": auth_t,
            "control_tier": tier,
            "fallback_tiers": fallback_tiers,
            "supported_actions": list(actions.keys()),
            "required_permissions": perms,
            "risk_level": risk,
            "documentation_reference": doc_ref,
            "endpoint_reference": ep_ref,
            "availability": "registry_defined",
            "version": ver,
        })
        schema_doc = {
            "app_id": app_id,
            "version": ver,
            "actions": {
                aname: {
                    **ameta,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string"},
                            "target": {"type": "string"},
                            "title": {"type": "string"},
                            "content": {"type": "string"},
                            "url": {"type": "string"},
                            "room": {"type": "string"},
                            "confirmed": {"type": "boolean"},
                        },
                    },
                }
                for aname, ameta in actions.items()
            },
        }
        (schema_dir / f"{app_id}.json").write_text(json.dumps(schema_doc, indent=2), encoding="utf-8")

    registry_doc = {
        "registry_version": "1.0.0",
        "max_capacity": 250,
        "categories": [
            {"id": "social_media", "label": "Social Media"},
            {"id": "messaging", "label": "Messaging & Communication"},
            {"id": "media", "label": "Media & Entertainment"},
            {"id": "productivity", "label": "Google & Productivity"},
            {"id": "browsers", "label": "Browsers & Web"},
            {"id": "development", "label": "Development & System Tools"},
            {"id": "design_business", "label": "Design & Business"},
            {"id": "smart_home", "label": "Smart Home & Devices"},
        ],
        "integrations": registry_entries,
    }
    (data_dir / "app_registry.json").write_text(json.dumps(registry_doc, indent=2), encoding="utf-8")
    return {"count": len(registry_entries), "max_capacity": 250}


if __name__ == "__main__":
    res = materialize_registry(pathlib.Path(__file__).resolve().parent.parent.parent)
    print("Materialized registry:", res)
