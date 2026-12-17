/**
 * Adeet AI Serverless Universal App Catalog (up to 250 integrations, lazy action schema lookup).
 * Synchronized cleanly from core/universal_control/seed_catalog.py.
 */
const MAX_CAPACITY = 250;
const CATEGORIES = [
  {
    "id": "social_media",
    "label": "Social Media"
  },
  {
    "id": "messaging",
    "label": "Messaging & Communication"
  },
  {
    "id": "media",
    "label": "Media & Entertainment"
  },
  {
    "id": "productivity",
    "label": "Google & Productivity"
  },
  {
    "id": "browsers",
    "label": "Browsers & Web"
  },
  {
    "id": "development",
    "label": "Development & System Tools"
  },
  {
    "id": "design_business",
    "label": "Design & Business"
  },
  {
    "id": "smart_home",
    "label": "Smart Home & Devices"
  }
];
const APPS = [
  {
    "app_id": "instagram",
    "app_name": "Instagram",
    "category": "social_media",
    "description": "Personal caption/Reel drafting and Brand Professional Meta Graph scheduling, publishing, and Insights.",
    "aliases": [
      "ig",
      "insta",
      "reels",
      "instagram brand",
      "instagram personal"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser",
      "tier_4_android"
    ],
    "supported_actions": [
      "get_account",
      "prepare_caption",
      "create_reel_draft",
      "publish_post",
      "get_insights"
    ],
    "required_permissions": [
      "instagram_basic",
      "instagram_content_publish"
    ],
    "risk_level": "high",
    "documentation_reference": "https://developers.facebook.com/docs/instagram-api",
    "endpoint_reference": "/api/studio/instagram/overview",
    "availability": "registry_defined",
    "version": "1.2.0"
  },
  {
    "app_id": "youtube",
    "app_name": "YouTube",
    "category": "social_media",
    "description": "YouTube Data v3 search, channel statistics, draft preparation, and playback launch.",
    "aliases": [
      "yt",
      "youtube channel",
      "youtube studio",
      "shorts"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser",
      "tier_4_android"
    ],
    "supported_actions": [
      "search_videos",
      "get_channel_stats",
      "prepare_video_draft",
      "open_app"
    ],
    "required_permissions": [
      "youtube.readonly",
      "youtube.upload"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.google.com/youtube/v3",
    "endpoint_reference": "/api/youtube/channels",
    "availability": "registry_defined",
    "version": "1.2.0"
  },
  {
    "app_id": "x",
    "app_name": "X (Twitter)",
    "category": "social_media",
    "description": "X (Twitter) draft creation and web/app launch with confirmation-gated publishing.",
    "aliases": [
      "twitter",
      "x.com",
      "tweet"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_1_api",
      "tier_4_android"
    ],
    "supported_actions": [
      "prepare_post",
      "open_app",
      "publish_post"
    ],
    "required_permissions": [
      "tweet.read",
      "tweet.write"
    ],
    "risk_level": "high",
    "documentation_reference": "https://developer.x.com/en/docs/x-api",
    "endpoint_reference": "https://api.x.com/2",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "tiktok",
    "app_name": "TikTok",
    "category": "social_media",
    "description": "TikTok draft caption/hashtag prep and web/mobile launch.",
    "aliases": [
      "tiktok",
      "short video"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app",
      "prepare_caption"
    ],
    "required_permissions": [
      "user.info.basic"
    ],
    "risk_level": "high",
    "documentation_reference": "https://developers.tiktok.com/doc",
    "endpoint_reference": "https://open.tiktokapis.com/v2",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "reddit",
    "app_name": "Reddit",
    "category": "social_media",
    "description": "Official Reddit OAuth search, subreddit info, and approval-gated submissions.",
    "aliases": [
      "reddit",
      "subreddit"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser"
    ],
    "supported_actions": [
      "search_posts",
      "get_subreddit",
      "submit_post"
    ],
    "required_permissions": [
      "read",
      "submit"
    ],
    "risk_level": "high",
    "documentation_reference": "https://www.reddit.com/dev/api/",
    "endpoint_reference": "/api/reddit/search",
    "availability": "registry_defined",
    "version": "1.1.0"
  },
  {
    "app_id": "linkedin",
    "app_name": "LinkedIn",
    "category": "social_media",
    "description": "LinkedIn draft prep and web/mobile launch.",
    "aliases": [
      "linkedin",
      "professional network"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "prepare_post",
      "open_app"
    ],
    "required_permissions": [
      "r_liteprofile",
      "w_member_social"
    ],
    "risk_level": "high",
    "documentation_reference": "https://learn.microsoft.com/linkedin/",
    "endpoint_reference": "https://api.linkedin.com/v2",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "facebook",
    "app_name": "Facebook",
    "category": "social_media",
    "description": "Facebook Page draft prep and launch.",
    "aliases": [
      "fb",
      "facebook page",
      "meta page"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_1_api",
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app",
      "prepare_post"
    ],
    "required_permissions": [
      "pages_show_list"
    ],
    "risk_level": "high",
    "documentation_reference": "https://developers.facebook.com/docs/graph-api",
    "endpoint_reference": "https://graph.facebook.com",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "threads",
    "app_name": "Threads",
    "category": "social_media",
    "description": "Threads draft prep and launch.",
    "aliases": [
      "threads.net",
      "meta threads"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app",
      "prepare_post"
    ],
    "required_permissions": [
      "threads_basic"
    ],
    "risk_level": "high",
    "documentation_reference": "https://developers.facebook.com/docs/threads",
    "endpoint_reference": "https://graph.threads.net",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "pinterest",
    "app_name": "Pinterest",
    "category": "social_media",
    "description": "Pinterest web/mobile launch and pin browsing.",
    "aliases": [
      "pinterest",
      "pins"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [
      "pins:read"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.pinterest.com/docs/api/v5/",
    "endpoint_reference": "https://api.pinterest.com/v5",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "snapchat",
    "app_name": "Snapchat",
    "category": "social_media",
    "description": "Snapchat Android launch.",
    "aliases": [
      "snap",
      "snapchat"
    ],
    "platform": [
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_4_android",
    "fallback_tiers": [
      "tier_2_browser"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "medium",
    "documentation_reference": "https://developers.snap.com/",
    "endpoint_reference": "com.snapchat.android",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "whatsapp",
    "app_name": "WhatsApp",
    "category": "messaging",
    "description": "WhatsApp launch and explicit confirmation-gated messaging.",
    "aliases": [
      "wa",
      "whatsapp web",
      "whatsapp business"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_4_android",
    "fallback_tiers": [
      "tier_3_desktop",
      "tier_2_browser"
    ],
    "supported_actions": [
      "open_app",
      "prepare_message",
      "send_message"
    ],
    "required_permissions": [
      "whatsapp_launch"
    ],
    "risk_level": "high",
    "documentation_reference": "https://developers.facebook.com/docs/whatsapp",
    "endpoint_reference": "whatsapp://",
    "availability": "registry_defined",
    "version": "1.1.0"
  },
  {
    "app_id": "telegram",
    "app_name": "Telegram",
    "category": "messaging",
    "description": "Telegram Bot API notifications and client launch.",
    "aliases": [
      "tg",
      "telegram bot",
      "telegram desktop"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "bot_token",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_3_desktop",
      "tier_4_android"
    ],
    "supported_actions": [
      "send_message",
      "get_updates",
      "open_app"
    ],
    "required_permissions": [
      "telegram_bot_token"
    ],
    "risk_level": "high",
    "documentation_reference": "https://core.telegram.org/bots/api",
    "endpoint_reference": "https://api.telegram.org",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "discord",
    "app_name": "Discord",
    "category": "messaging",
    "description": "Discord webhook messaging (approval-gated) and client launch.",
    "aliases": [
      "discord",
      "discord webhook",
      "discord server"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "webhook",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_3_desktop",
      "tier_2_browser",
      "tier_4_android"
    ],
    "supported_actions": [
      "send_webhook_message",
      "open_app"
    ],
    "required_permissions": [
      "discord_webhook_url"
    ],
    "risk_level": "high",
    "documentation_reference": "https://discord.com/developers/docs",
    "endpoint_reference": "discord://",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "slack",
    "app_name": "Slack",
    "category": "messaging",
    "description": "Slack workspace messaging and client launch.",
    "aliases": [
      "slack",
      "slack workspace"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_3_desktop",
      "tier_2_browser",
      "tier_4_android"
    ],
    "supported_actions": [
      "list_channels",
      "send_message",
      "open_app"
    ],
    "required_permissions": [
      "chat:write",
      "channels:read"
    ],
    "risk_level": "high",
    "documentation_reference": "https://api.slack.com/",
    "endpoint_reference": "https://slack.com/api",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "zoom",
    "app_name": "Zoom",
    "category": "messaging",
    "description": "Zoom video meeting launcher.",
    "aliases": [
      "zoom",
      "zoom meeting"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_4_android",
      "tier_2_browser"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://developers.zoom.us/",
    "endpoint_reference": "zoommtg://",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "microsoft_teams",
    "app_name": "Microsoft Teams",
    "category": "messaging",
    "description": "Microsoft Teams launcher.",
    "aliases": [
      "teams",
      "ms teams"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_4_android",
      "tier_2_browser"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "medium",
    "documentation_reference": "https://learn.microsoft.com/graph/teams-concept-overview",
    "endpoint_reference": "msteams://",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "signal",
    "app_name": "Signal",
    "category": "messaging",
    "description": "Signal private messenger launcher.",
    "aliases": [
      "signal",
      "signal messenger"
    ],
    "platform": [
      "windows",
      "android"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://signal.org/",
    "endpoint_reference": "sgnl://",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "spotify",
    "app_name": "Spotify",
    "category": "media",
    "description": "Spotify Web API playback control or desktop/mobile spotify: URI launch.",
    "aliases": [
      "spotify",
      "music",
      "playlist"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_3_desktop",
      "tier_4_android",
      "tier_2_browser"
    ],
    "supported_actions": [
      "play_playlist",
      "pause_playback",
      "open_app"
    ],
    "required_permissions": [
      "user-modify-playback-state",
      "user-read-playback-state"
    ],
    "risk_level": "low",
    "documentation_reference": "https://developer.spotify.com/documentation/web-api",
    "endpoint_reference": "https://api.spotify.com/v1",
    "availability": "registry_defined",
    "version": "1.1.0"
  },
  {
    "app_id": "youtube_music",
    "app_name": "YouTube Music",
    "category": "media",
    "description": "YouTube Music launcher and search.",
    "aliases": [
      "yt music",
      "youtube music"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_4_android",
    "fallback_tiers": [
      "tier_2_browser"
    ],
    "supported_actions": [
      "open_app",
      "search_music"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://music.youtube.com/",
    "endpoint_reference": "https://music.youtube.com",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "netflix",
    "app_name": "Netflix",
    "category": "media",
    "description": "Netflix web/mobile launcher.",
    "aliases": [
      "netflix",
      "movies"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://www.netflix.com/",
    "endpoint_reference": "https://www.netflix.com",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "prime_video",
    "app_name": "Amazon Prime Video",
    "category": "media",
    "description": "Amazon Prime Video launcher.",
    "aliases": [
      "prime video",
      "amazon video"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://www.primevideo.com/",
    "endpoint_reference": "https://www.primevideo.com",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "twitch",
    "app_name": "Twitch",
    "category": "media",
    "description": "Twitch launcher.",
    "aliases": [
      "twitch",
      "livestream"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://dev.twitch.tv/docs/api/",
    "endpoint_reference": "https://www.twitch.tv",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "vlc",
    "app_name": "VLC Media Player",
    "category": "media",
    "description": "VLC Media Player desktop launcher.",
    "aliases": [
      "vlc",
      "media player"
    ],
    "platform": [
      "windows",
      "android"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://www.videolan.org/vlc/",
    "endpoint_reference": "vlc",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "obs_studio",
    "app_name": "OBS Studio",
    "category": "media",
    "description": "OBS Studio Windows launcher.",
    "aliases": [
      "obs",
      "screen recorder",
      "obs studio"
    ],
    "platform": [
      "windows"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://obsproject.com/",
    "endpoint_reference": "obs64",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "gmail",
    "app_name": "Gmail",
    "category": "productivity",
    "description": "Official Google OAuth 2.0 Gmail inbox search, reading, drafts, and confirmation-gated send.",
    "aliases": [
      "email",
      "mail",
      "gmail",
      "inbox",
      "messages"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser",
      "tier_4_android"
    ],
    "supported_actions": [
      "search_emails",
      "read_email",
      "save_draft",
      "send_email"
    ],
    "required_permissions": [
      "gmail.readonly",
      "gmail.compose",
      "gmail.send"
    ],
    "risk_level": "high",
    "documentation_reference": "https://developers.google.com/gmail/api",
    "endpoint_reference": "/api/gmail/messages",
    "availability": "registry_defined",
    "version": "1.3.0"
  },
  {
    "app_id": "google_drive",
    "app_name": "Google Drive",
    "category": "productivity",
    "description": "Google Drive API listing and launcher.",
    "aliases": [
      "drive",
      "gdrive",
      "cloud storage"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser",
      "tier_4_android"
    ],
    "supported_actions": [
      "list_files",
      "open_app"
    ],
    "required_permissions": [
      "drive.readonly"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.google.com/drive/api",
    "endpoint_reference": "https://www.googleapis.com/drive/v3",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "google_docs",
    "app_name": "Google Docs",
    "category": "productivity",
    "description": "Google Docs launcher and document prep.",
    "aliases": [
      "docs",
      "gdocs",
      "document"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_1_api",
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [
      "documents"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.google.com/docs/api",
    "endpoint_reference": "https://docs.google.com",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "google_sheets",
    "app_name": "Google Sheets",
    "category": "productivity",
    "description": "Google Sheets launcher.",
    "aliases": [
      "sheets",
      "spreadsheet",
      "gsheets"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_1_api",
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [
      "spreadsheets"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.google.com/sheets/api",
    "endpoint_reference": "https://sheets.google.com",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "google_slides",
    "app_name": "Google Slides",
    "category": "productivity",
    "description": "Google Slides launcher.",
    "aliases": [
      "slides",
      "presentation"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "medium",
    "documentation_reference": "https://developers.google.com/slides/api",
    "endpoint_reference": "https://slides.google.com",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "google_calendar",
    "app_name": "Google Calendar",
    "category": "productivity",
    "description": "Google Calendar event listing, creation, and launcher.",
    "aliases": [
      "calendar",
      "events",
      "schedule",
      "meetings"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser",
      "tier_4_android"
    ],
    "supported_actions": [
      "list_events",
      "create_event",
      "open_app"
    ],
    "required_permissions": [
      "calendar.readonly",
      "calendar.events"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.google.com/calendar/api",
    "endpoint_reference": "https://www.googleapis.com/calendar/v3",
    "availability": "registry_defined",
    "version": "1.1.0"
  },
  {
    "app_id": "google_tasks",
    "app_name": "Google Tasks",
    "category": "productivity",
    "description": "Task and reminder creation via Adeet Task Ledger or Google Tasks API.",
    "aliases": [
      "tasks",
      "todo",
      "reminder",
      "adeet tasks",
      "reminders"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_4_android",
      "tier_2_browser"
    ],
    "supported_actions": [
      "list_tasks",
      "create_task",
      "create_reminder"
    ],
    "required_permissions": [
      "tasks"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.google.com/tasks",
    "endpoint_reference": "https://tasks.googleapis.com/tasks/v1",
    "availability": "registry_defined",
    "version": "1.1.0"
  },
  {
    "app_id": "notion",
    "app_name": "Notion",
    "category": "productivity",
    "description": "Notion API page search and task creation (or draft fallback when unconfigured).",
    "aliases": [
      "notion",
      "notion task",
      "notion page",
      "notes"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_3_desktop",
      "tier_2_browser",
      "tier_4_android"
    ],
    "supported_actions": [
      "search_pages",
      "create_task",
      "open_app"
    ],
    "required_permissions": [
      "notion_api_token"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.notion.com/",
    "endpoint_reference": "https://api.notion.com/v1",
    "availability": "registry_defined",
    "version": "1.1.0"
  },
  {
    "app_id": "trello",
    "app_name": "Trello",
    "category": "productivity",
    "description": "Trello REST card creation and launcher.",
    "aliases": [
      "trello",
      "kanban",
      "board"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "api_key",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser"
    ],
    "supported_actions": [
      "create_card",
      "open_app"
    ],
    "required_permissions": [
      "trello_api_token"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developer.atlassian.com/cloud/trello/",
    "endpoint_reference": "https://api.trello.com/1",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "asana",
    "app_name": "Asana",
    "category": "productivity",
    "description": "Asana task creation and launcher.",
    "aliases": [
      "asana",
      "project tasks"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser"
    ],
    "supported_actions": [
      "create_task",
      "open_app"
    ],
    "required_permissions": [
      "asana_pat"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.asana.com/",
    "endpoint_reference": "https://app.asana.com/api/1.0",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "obsidian",
    "app_name": "Obsidian",
    "category": "productivity",
    "description": "Obsidian desktop/mobile vault launcher.",
    "aliases": [
      "obsidian",
      "markdown vault",
      "notes"
    ],
    "platform": [
      "windows",
      "android"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://help.obsidian.md/Extending+Obsidian/Obsidian+URI",
    "endpoint_reference": "obsidian://",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "chrome",
    "app_name": "Google Chrome",
    "category": "browsers",
    "description": "Google Chrome launcher and safe HTTPS URL navigation.",
    "aliases": [
      "chrome",
      "browser",
      "google chrome"
    ],
    "platform": [
      "windows",
      "android"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_2_browser",
      "tier_4_android"
    ],
    "supported_actions": [
      "open_url",
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://developer.chrome.com/",
    "endpoint_reference": "chrome",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "edge",
    "app_name": "Microsoft Edge",
    "category": "browsers",
    "description": "Microsoft Edge launcher and safe HTTPS URL navigation.",
    "aliases": [
      "edge",
      "msedge",
      "microsoft edge"
    ],
    "platform": [
      "windows",
      "android"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_2_browser",
      "tier_4_android"
    ],
    "supported_actions": [
      "open_url",
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://learn.microsoft.com/microsoft-edge/",
    "endpoint_reference": "msedge",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "brave",
    "app_name": "Brave Browser",
    "category": "browsers",
    "description": "Brave Browser launcher and URL navigation.",
    "aliases": [
      "brave"
    ],
    "platform": [
      "windows",
      "android"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_url",
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://brave.com/",
    "endpoint_reference": "brave",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "firefox",
    "app_name": "Mozilla Firefox",
    "category": "browsers",
    "description": "Mozilla Firefox launcher and URL navigation.",
    "aliases": [
      "firefox"
    ],
    "platform": [
      "windows",
      "android"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_url",
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://www.mozilla.org/firefox/",
    "endpoint_reference": "firefox",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "obscura_web",
    "app_name": "Web Automation (Obscura / Browser)",
    "category": "browsers",
    "description": "Headless/session Obscura MCP & LiveBrowser DOM extraction and screenshot verification.",
    "aliases": [
      "website",
      "web app",
      "browse",
      "webpage",
      "scrape"
    ],
    "platform": [
      "windows"
    ],
    "connection_status": "unverified",
    "authentication_type": "session",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [],
    "supported_actions": [
      "navigate_and_extract",
      "capture_screenshot"
    ],
    "required_permissions": [],
    "risk_level": "medium",
    "documentation_reference": "https://playwright.dev/",
    "endpoint_reference": "obscura_mcp",
    "availability": "registry_defined",
    "version": "1.2.0"
  },
  {
    "app_id": "github",
    "app_name": "GitHub",
    "category": "development",
    "description": "GitHub REST API v3 repo listing, commit summary, and approval-gated repo creation.",
    "aliases": [
      "gh",
      "github",
      "repo",
      "commits",
      "pull requests"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "pat_or_oauth",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser",
      "tier_3_desktop"
    ],
    "supported_actions": [
      "list_repos",
      "summarize_commits",
      "create_repo"
    ],
    "required_permissions": [
      "github_token"
    ],
    "risk_level": "high",
    "documentation_reference": "https://docs.github.com/rest",
    "endpoint_reference": "https://api.github.com",
    "availability": "registry_defined",
    "version": "1.2.0"
  },
  {
    "app_id": "gitlab",
    "app_name": "GitLab",
    "category": "development",
    "description": "GitLab REST project inspection and web launcher.",
    "aliases": [
      "gitlab",
      "gl"
    ],
    "platform": [
      "windows",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "pat",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser"
    ],
    "supported_actions": [
      "list_projects",
      "open_app"
    ],
    "required_permissions": [
      "gitlab_token"
    ],
    "risk_level": "high",
    "documentation_reference": "https://docs.gitlab.com/ee/api/",
    "endpoint_reference": "https://gitlab.com/api/v4",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "vscode",
    "app_name": "Visual Studio Code",
    "category": "development",
    "description": "Visual Studio Code local project inspection and CLI workspace opening.",
    "aliases": [
      "vs code",
      "vscode",
      "code editor",
      "code"
    ],
    "platform": [
      "windows"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [],
    "supported_actions": [
      "open_project",
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://code.visualstudio.com/docs/editor/command-line",
    "endpoint_reference": "code",
    "availability": "registry_defined",
    "version": "1.1.0"
  },
  {
    "app_id": "pycharm",
    "app_name": "PyCharm",
    "category": "development",
    "description": "PyCharm IDE launcher.",
    "aliases": [
      "pycharm",
      "jetbrains"
    ],
    "platform": [
      "windows"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://www.jetbrains.com/pycharm/",
    "endpoint_reference": "pycharm64",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "windows_terminal",
    "app_name": "Windows Terminal",
    "category": "development",
    "description": "Windows Terminal launcher.",
    "aliases": [
      "terminal",
      "wt",
      "cmd"
    ],
    "platform": [
      "windows"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "medium",
    "documentation_reference": "https://learn.microsoft.com/windows/terminal/",
    "endpoint_reference": "wt",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "powershell",
    "app_name": "Windows PowerShell",
    "category": "development",
    "description": "Windows PowerShell allowlisted read-only diagnostics and confirmed execution.",
    "aliases": [
      "powershell",
      "ps1"
    ],
    "platform": [
      "windows"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [],
    "supported_actions": [
      "run_safe_query",
      "run_command"
    ],
    "required_permissions": [],
    "risk_level": "high",
    "documentation_reference": "https://learn.microsoft.com/powershell/",
    "endpoint_reference": "powershell",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "file_explorer",
    "app_name": "File Explorer",
    "category": "development",
    "description": "Windows File Explorer directory launcher restricted to safe paths.",
    "aliases": [
      "explorer",
      "files",
      "folder"
    ],
    "platform": [
      "windows"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [],
    "supported_actions": [
      "open_folder"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://support.microsoft.com/",
    "endpoint_reference": "explorer",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "clipboard",
    "app_name": "Windows Clipboard",
    "category": "development",
    "description": "OS clipboard read/write utilities.",
    "aliases": [
      "clipboard",
      "copy",
      "paste"
    ],
    "platform": [
      "windows",
      "android"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "read_clipboard",
      "write_clipboard"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://learn.microsoft.com/",
    "endpoint_reference": "system_controller",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "screenshots",
    "app_name": "Screen Capture",
    "category": "development",
    "description": "Screen capture tool.",
    "aliases": [
      "screenshot",
      "capture screen",
      "snip"
    ],
    "platform": [
      "windows",
      "android"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "capture_screenshot"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://learn.microsoft.com/",
    "endpoint_reference": "system_controller",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "windows_settings",
    "app_name": "Windows Settings",
    "category": "development",
    "description": "Windows Settings URI page launcher.",
    "aliases": [
      "settings",
      "system settings",
      "wifi settings",
      "bluetooth settings"
    ],
    "platform": [
      "windows"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_3_desktop",
    "fallback_tiers": [],
    "supported_actions": [
      "open_settings_page"
    ],
    "required_permissions": [],
    "risk_level": "medium",
    "documentation_reference": "https://learn.microsoft.com/windows/uwp/launch-resume/launch-settings-app",
    "endpoint_reference": "ms-settings:",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "canva",
    "app_name": "Canva",
    "category": "design_business",
    "description": "Canva creative studio launcher.",
    "aliases": [
      "canva",
      "design",
      "thumbnail",
      "poster"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "medium",
    "documentation_reference": "https://www.canva.dev/",
    "endpoint_reference": "https://www.canva.com",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "figma",
    "app_name": "Figma",
    "category": "design_business",
    "description": "Figma API metadata and web launcher.",
    "aliases": [
      "figma",
      "ui design",
      "prototype"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "oauth2",
    "control_tier": "tier_1_api",
    "fallback_tiers": [
      "tier_2_browser"
    ],
    "supported_actions": [
      "open_app",
      "list_file_meta"
    ],
    "required_permissions": [
      "figma_pat"
    ],
    "risk_level": "low",
    "documentation_reference": "https://www.figma.com/developers/api",
    "endpoint_reference": "https://api.figma.com/v1",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "amazon",
    "app_name": "Amazon",
    "category": "design_business",
    "description": "Amazon public product search (financial checkout strictly blocked).",
    "aliases": [
      "amazon",
      "amazon shopping"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "search_products",
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://www.amazon.in/",
    "endpoint_reference": "https://www.amazon.in",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "flipkart",
    "app_name": "Flipkart",
    "category": "design_business",
    "description": "Flipkart public product search (financial checkout strictly blocked).",
    "aliases": [
      "flipkart"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "none",
    "control_tier": "tier_2_browser",
    "fallback_tiers": [
      "tier_4_android"
    ],
    "supported_actions": [
      "search_products",
      "open_app"
    ],
    "required_permissions": [],
    "risk_level": "low",
    "documentation_reference": "https://www.flipkart.com/",
    "endpoint_reference": "https://www.flipkart.com",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "home_assistant",
    "app_name": "Home Assistant",
    "category": "smart_home",
    "description": "Home Assistant encrypted REST integration and entity discovery.",
    "aliases": [
      "home assistant",
      "smart home",
      "ha",
      "iot hub"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "token",
    "control_tier": "tier_1_api",
    "fallback_tiers": [],
    "supported_actions": [
      "get_status",
      "discover_devices",
      "control_device"
    ],
    "required_permissions": [
      "ha_long_lived_token"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.home-assistant.io/docs/api/rest/",
    "endpoint_reference": "/api/smart-home/status",
    "availability": "registry_defined",
    "version": "1.2.0"
  },
  {
    "app_id": "smart_lights",
    "app_name": "Smart Lights & Bulbs",
    "category": "smart_home",
    "description": "Room and device smart light control backed by verified Home Assistant states.",
    "aliases": [
      "lights",
      "light",
      "lamp",
      "bulb",
      "bedroom lights",
      "living room lights",
      "batti"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "token",
    "control_tier": "tier_1_api",
    "fallback_tiers": [],
    "supported_actions": [
      "turn_on",
      "turn_off",
      "set_brightness"
    ],
    "required_permissions": [
      "home_assistant"
    ],
    "risk_level": "low",
    "documentation_reference": "https://developers.home-assistant.io/docs/api/rest/",
    "endpoint_reference": "/api/smart-home/control-room",
    "availability": "registry_defined",
    "version": "1.2.0"
  },
  {
    "app_id": "smart_fans",
    "app_name": "Smart & IR/RF Fans",
    "category": "smart_home",
    "description": "Smart/IR/RF fan state, speed control, and compatibility backed by Home Assistant.",
    "aliases": [
      "fan",
      "fans",
      "ceiling fan",
      "pankha"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "token",
    "control_tier": "tier_1_api",
    "fallback_tiers": [],
    "supported_actions": [
      "turn_on",
      "turn_off",
      "set_speed",
      "get_state"
    ],
    "required_permissions": [
      "home_assistant"
    ],
    "risk_level": "low",
    "documentation_reference": "https://developers.home-assistant.io/docs/api/rest/",
    "endpoint_reference": "/api/smart-home/control",
    "availability": "registry_defined",
    "version": "1.2.0"
  },
  {
    "app_id": "smart_plugs",
    "app_name": "Smart Plugs & Relays",
    "category": "smart_home",
    "description": "Smart plug and relay switching via Home Assistant.",
    "aliases": [
      "smart plug",
      "plug",
      "socket",
      "switch",
      "relay"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "token",
    "control_tier": "tier_1_api",
    "fallback_tiers": [],
    "supported_actions": [
      "turn_on",
      "turn_off"
    ],
    "required_permissions": [
      "home_assistant"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developers.home-assistant.io/docs/api/rest/",
    "endpoint_reference": "/api/smart-home/control",
    "availability": "registry_defined",
    "version": "1.1.0"
  },
  {
    "app_id": "smart_sensors",
    "app_name": "Smart Sensors",
    "category": "smart_home",
    "description": "Live environmental and state sensor reads via Home Assistant.",
    "aliases": [
      "sensor",
      "temperature",
      "humidity",
      "motion sensor"
    ],
    "platform": [
      "windows",
      "android",
      "web"
    ],
    "connection_status": "unverified",
    "authentication_type": "token",
    "control_tier": "tier_1_api",
    "fallback_tiers": [],
    "supported_actions": [
      "read_sensors"
    ],
    "required_permissions": [
      "home_assistant"
    ],
    "risk_level": "low",
    "documentation_reference": "https://developers.home-assistant.io/docs/api/rest/",
    "endpoint_reference": "/api/smart-home/devices",
    "availability": "registry_defined",
    "version": "1.0.0"
  },
  {
    "app_id": "android_device",
    "app_name": "Android Device Controls",
    "category": "smart_home",
    "description": "Android Intent, app launcher, alarm/reminder, and capability bridge.",
    "aliases": [
      "phone",
      "android settings",
      "alarms",
      "camera",
      "dialer",
      "call assistant"
    ],
    "platform": [
      "android"
    ],
    "connection_status": "unverified",
    "authentication_type": "permission",
    "control_tier": "tier_4_android",
    "fallback_tiers": [],
    "supported_actions": [
      "open_app",
      "set_alarm",
      "device_action"
    ],
    "required_permissions": [
      "android_runtime_permissions"
    ],
    "risk_level": "medium",
    "documentation_reference": "https://developer.android.com/guide/components/intents-filters",
    "endpoint_reference": "AndroidActionExecutor",
    "availability": "registry_defined",
    "version": "1.2.0"
  }
];
const SCHEMAS = {
  "instagram": {
    "get_account": {
      "risk": "low",
      "idempotent": true,
      "desc": "Inspect Personal vs Brand Instagram accounts and Meta permissions.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "prepare_caption": {
      "risk": "low",
      "idempotent": true,
      "desc": "Generate caption, hook, and hashtags without publishing.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "create_reel_draft": {
      "risk": "medium",
      "idempotent": true,
      "desc": "Create a draft Reel plan in Content Calendar.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "publish_post": {
      "risk": "high",
      "idempotent": false,
      "desc": "Publish prepared Brand post/Reel via Meta Graph API (requires confirmation).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "get_insights": {
      "risk": "low",
      "idempotent": true,
      "desc": "Fetch Brand Professional account insights.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "youtube": {
    "search_videos": {
      "risk": "low",
      "idempotent": true,
      "desc": "Search public YouTube videos and metadata.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "get_channel_stats": {
      "risk": "low",
      "idempotent": true,
      "desc": "Inspect channel subscriber, view, and video counts.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "prepare_video_draft": {
      "risk": "medium",
      "idempotent": true,
      "desc": "Prepare video title, description, tags draft.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open YouTube website or mobile app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "x": {
    "prepare_post": {
      "risk": "low",
      "idempotent": true,
      "desc": "Draft a post for X without publishing.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open X in browser or mobile app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "publish_post": {
      "risk": "high",
      "idempotent": false,
      "desc": "Publish post to X (requires confirmation).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "tiktok": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open TikTok web or app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "prepare_caption": {
      "risk": "low",
      "idempotent": true,
      "desc": "Draft TikTok caption and hashtags.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "reddit": {
    "search_posts": {
      "risk": "low",
      "idempotent": true,
      "desc": "Search Reddit posts via official Reddit OAuth API.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "get_subreddit": {
      "risk": "low",
      "idempotent": true,
      "desc": "Fetch subreddit summary and rules.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "submit_post": {
      "risk": "high",
      "idempotent": false,
      "desc": "Submit Reddit post (requires confirmation).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "linkedin": {
    "prepare_post": {
      "risk": "low",
      "idempotent": true,
      "desc": "Draft LinkedIn post locally.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open LinkedIn.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "facebook": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Facebook.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "prepare_post": {
      "risk": "low",
      "idempotent": true,
      "desc": "Draft a Facebook post.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "threads": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Threads.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "prepare_post": {
      "risk": "low",
      "idempotent": true,
      "desc": "Draft a Threads post.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "pinterest": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Pinterest.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "snapchat": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Snapchat on Android or web.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "whatsapp": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open WhatsApp Desktop, Web, or Android app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "prepare_message": {
      "risk": "low",
      "idempotent": true,
      "desc": "Prepare WhatsApp message draft.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "send_message": {
      "risk": "high",
      "idempotent": false,
      "desc": "Send WhatsApp message (requires explicit user confirmation).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "telegram": {
    "send_message": {
      "risk": "high",
      "idempotent": false,
      "desc": "Send Telegram Bot message (requires confirmation).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "get_updates": {
      "risk": "low",
      "idempotent": true,
      "desc": "Check recent bot updates when bot token configured.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Telegram app or tg:// URI.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "discord": {
    "send_webhook_message": {
      "risk": "high",
      "idempotent": false,
      "desc": "Post message to authorized Discord webhook (requires confirmation).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Discord desktop or web client.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "slack": {
    "list_channels": {
      "risk": "low",
      "idempotent": true,
      "desc": "List authorized Slack channels.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "send_message": {
      "risk": "high",
      "idempotent": false,
      "desc": "Send Slack message (requires confirmation).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Slack client or slack:// URI.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "zoom": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Zoom desktop/Android app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "microsoft_teams": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Microsoft Teams app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "signal": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Signal app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "spotify": {
    "play_playlist": {
      "risk": "low",
      "idempotent": true,
      "desc": "Play playlist via Spotify API if connected or launch spotify: URI.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "pause_playback": {
      "risk": "low",
      "idempotent": true,
      "desc": "Pause Spotify playback.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Spotify desktop/mobile app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "youtube_music": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open YouTube Music.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "search_music": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open YouTube Music search results.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "netflix": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Netflix.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "prime_video": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Amazon Prime Video.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "twitch": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Twitch.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "vlc": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Launch VLC Media Player.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "obs_studio": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Launch OBS Studio on Windows.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "gmail": {
    "search_emails": {
      "risk": "low",
      "idempotent": true,
      "desc": "Search authorized Gmail inbox messages.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "read_email": {
      "risk": "low",
      "idempotent": true,
      "desc": "Read specific Gmail message details.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "save_draft": {
      "risk": "medium",
      "idempotent": true,
      "desc": "Create a Gmail draft safely.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "send_email": {
      "risk": "high",
      "idempotent": false,
      "desc": "Send an email via Gmail (explicit approval required).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "google_drive": {
    "list_files": {
      "risk": "low",
      "idempotent": true,
      "desc": "List Google Drive files when authorized.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Google Drive.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "google_docs": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Google Docs.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "google_sheets": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Google Sheets.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "google_slides": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Google Slides.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "google_calendar": {
    "list_events": {
      "risk": "low",
      "idempotent": true,
      "desc": "List upcoming Google Calendar events.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "create_event": {
      "risk": "medium",
      "idempotent": false,
      "desc": "Create calendar event or reminder.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Google Calendar.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "google_tasks": {
    "list_tasks": {
      "risk": "low",
      "idempotent": true,
      "desc": "List existing user tasks.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "create_task": {
      "risk": "medium",
      "idempotent": false,
      "desc": "Create task or reminder safely with verification.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "create_reminder": {
      "risk": "medium",
      "idempotent": false,
      "desc": "Create a reminder in Adeet Task/Automation ledger or Google Tasks.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "notion": {
    "search_pages": {
      "risk": "low",
      "idempotent": true,
      "desc": "Search Notion pages and databases.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "create_task": {
      "risk": "medium",
      "idempotent": false,
      "desc": "Create a task/page in Notion (or request confirmation/token).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Notion app or web.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "trello": {
    "create_card": {
      "risk": "medium",
      "idempotent": false,
      "desc": "Create a Trello card.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Trello.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "asana": {
    "create_task": {
      "risk": "medium",
      "idempotent": false,
      "desc": "Create a task in Asana.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Asana.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "obsidian": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Obsidian desktop or mobile app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "chrome": {
    "open_url": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open URL safely in Google Chrome.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Launch Google Chrome.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "edge": {
    "open_url": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open URL safely in Microsoft Edge.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Launch Microsoft Edge.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "brave": {
    "open_url": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open URL safely in Brave.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Launch Brave.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "firefox": {
    "open_url": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open URL safely in Firefox.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Launch Firefox.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "obscura_web": {
    "navigate_and_extract": {
      "risk": "low",
      "idempotent": true,
      "desc": "Navigate to approved HTTPS site via Obscura/LiveBrowser and summarize DOM.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "capture_screenshot": {
      "risk": "low",
      "idempotent": true,
      "desc": "Capture visual verification screenshot of browser tab.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "github": {
    "list_repos": {
      "risk": "low",
      "idempotent": true,
      "desc": "List authenticated or public GitHub repositories.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "summarize_commits": {
      "risk": "low",
      "idempotent": true,
      "desc": "Fetch and summarize recent GitHub commits.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "create_repo": {
      "risk": "high",
      "idempotent": false,
      "desc": "Create GitHub repository (requires confirmation).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "gitlab": {
    "list_projects": {
      "risk": "low",
      "idempotent": true,
      "desc": "List GitLab projects when token configured.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open GitLab.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "vscode": {
    "open_project": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open workspace or folder in VS Code and inspect project structure.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Launch Visual Studio Code.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "pycharm": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Launch PyCharm.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "windows_terminal": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Windows Terminal.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "powershell": {
    "run_safe_query": {
      "risk": "low",
      "idempotent": true,
      "desc": "Run read-only allowlisted system diagnostics.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "run_command": {
      "risk": "high",
      "idempotent": false,
      "desc": "Run PowerShell command that alters system/files (requires explicit confirmation).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "file_explorer": {
    "open_folder": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open authorized directory in File Explorer.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "clipboard": {
    "read_clipboard": {
      "risk": "low",
      "idempotent": true,
      "desc": "Read clipboard text.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "write_clipboard": {
      "risk": "medium",
      "idempotent": true,
      "desc": "Copy text to clipboard.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "screenshots": {
    "capture_screenshot": {
      "risk": "low",
      "idempotent": true,
      "desc": "Capture desktop or screen snapshot.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "windows_settings": {
    "open_settings_page": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Windows Settings page via ms-settings: URI.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "canva": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Canva design studio.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "figma": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Figma.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "list_file_meta": {
      "risk": "low",
      "idempotent": true,
      "desc": "Fetch Figma file metadata when PAT configured.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "amazon": {
    "search_products": {
      "risk": "low",
      "idempotent": true,
      "desc": "Search public product listings (purchases are strictly blocked).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Amazon website/app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "flipkart": {
    "search_products": {
      "risk": "low",
      "idempotent": true,
      "desc": "Search public product listings (purchases are strictly blocked).",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Open Flipkart website/app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "home_assistant": {
    "get_status": {
      "risk": "low",
      "idempotent": true,
      "desc": "Check Home Assistant connection and device summary.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "discover_devices": {
      "risk": "low",
      "idempotent": true,
      "desc": "Sync authorized entities from Home Assistant.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "control_device": {
      "risk": "low",
      "idempotent": false,
      "desc": "Control an authorized Home Assistant entity and verify state.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "smart_lights": {
    "turn_on": {
      "risk": "low",
      "idempotent": false,
      "desc": "Turn on smart light(s) and verify live state.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "turn_off": {
      "risk": "low",
      "idempotent": false,
      "desc": "Turn off smart light(s) and verify live state.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "set_brightness": {
      "risk": "low",
      "idempotent": false,
      "desc": "Set smart light brightness percentage.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "smart_fans": {
    "turn_on": {
      "risk": "low",
      "idempotent": false,
      "desc": "Turn on fan via Home Assistant / IR-RF bridge.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "turn_off": {
      "risk": "low",
      "idempotent": false,
      "desc": "Turn off fan via Home Assistant / IR-RF bridge.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "set_speed": {
      "risk": "low",
      "idempotent": false,
      "desc": "Set fan speed percentage.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "get_state": {
      "risk": "low",
      "idempotent": true,
      "desc": "Verify live fan state.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "smart_plugs": {
    "turn_on": {
      "risk": "low",
      "idempotent": false,
      "desc": "Turn on smart plug/relay.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "turn_off": {
      "risk": "low",
      "idempotent": false,
      "desc": "Turn off smart plug/relay.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "smart_sensors": {
    "read_sensors": {
      "risk": "low",
      "idempotent": true,
      "desc": "Read authorized Home Assistant sensor states.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  },
  "android_device": {
    "open_app": {
      "risk": "low",
      "idempotent": true,
      "desc": "Launch an installed Android app.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "set_alarm": {
      "risk": "medium",
      "idempotent": false,
      "desc": "Schedule an alarm or reminder via Android intent.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    },
    "device_action": {
      "risk": "medium",
      "idempotent": false,
      "desc": "Execute permitted Android device action.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {
            "type": "string"
          },
          "target": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "content": {
            "type": "string"
          },
          "url": {
            "type": "string"
          },
          "room": {
            "type": "string"
          },
          "confirmed": {
            "type": "boolean"
          }
        }
      }
    }
  }
};

const FINANCIAL_BLOCK_RE = /\b(pay|payment|purchase|buy\s+now|checkout|place\s+order|bank\s+transfer|wire\s+transfer|upi|send\s+money|crypto\s+transfer|billing|credit\s+card|debit\s+card)\b/i;

function tokens(s) {
  return String(s || '').toLowerCase().match(/[a-z0-9]+/g) || [];
}

function listApps(opts = {}) {
  const { page = 1, pageSize = 24, category = '', platform = '', customApps = [] } = opts;
  const map = new Map();
  for (const a of APPS) map.set(a.app_id, a);
  for (const c of (customApps || [])) if (c && c.app_id) map.set(c.app_id, c);
  let items = Array.from(map.values()).slice(0, MAX_CAPACITY);
  if (category && category.toLowerCase() !== 'all') {
    const cl = category.toLowerCase();
    items = items.filter(x => String(x.category || '').toLowerCase() === cl);
  }
  if (platform && platform.toLowerCase() !== 'all') {
    const pl = platform.toLowerCase();
    items = items.filter(x => Array.isArray(x.platform) && (x.platform.includes(pl) || x.platform.includes('web')));
  }
  const pg = Math.max(1, Number(page) || 1);
  const ps = Math.max(1, Math.min(100, Number(pageSize) || 24));
  const total = items.length;
  const slice = items.slice((pg - 1) * ps, pg * ps);
  return { page: pg, page_size: ps, total, total_pages: Math.max(1, Math.ceil(total / ps)), max_capacity: MAX_CAPACITY, items: slice };
}

function searchApps(query, opts = {}) {
  const raw = String(query || '').trim().toLowerCase();
  const limit = Math.max(1, Math.min(3, Number(opts.limit) || 3));
  const qToks = new Set(tokens(raw));
  if (!qToks.size) return [];
  const all = listApps({ page: 1, pageSize: 250, customApps: opts.customApps || [] }).items;
  const scored = [];
  for (const item of all) {
    let score = 0;
    const aid = String(item.app_id || '').toLowerCase();
    const aname = String(item.app_name || '').toLowerCase();
    if (qToks.has(aid) || raw.includes(aid.replace(/_/g, ' '))) score += 40;
    if (raw.includes(aname)) score += 45;
    for (const al of (item.aliases || [])) {
      const a = String(al).toLowerCase();
      if (raw.includes(a)) score += (a.includes(' ') || a.length >= 4) ? 36 : 24;
      else if (tokens(a).some(t => qToks.has(t))) score += 14;
    }
    for (const nt of tokens(aname)) if (qToks.has(nt)) score += 16;
    for (const dt of [...tokens(item.description), ...tokens(item.category), ...tokens((item.supported_actions || []).join(' '))]) {
      if (qToks.has(dt)) score += 5;
    }
    if (score > 0) scored.push({ score, item: Object.assign({}, item, { _match_score: score }) });
  }
  scored.sort((a, b) => b.score - a.score);
  return scored.slice(0, limit).map(x => x.item);
}

function getAppSchema(appId, customSchemas = {}) {
  const k = String(appId || '').trim().toLowerCase();
  return (customSchemas && customSchemas[k]) || SCHEMAS[k] || null;
}

function isFinancialBlocked(text, action, args) {
  const blob = [text || '', action || '', JSON.stringify(args || {})].join(' ');
  return FINANCIAL_BLOCK_RE.test(blob);
}

module.exports = { MAX_CAPACITY, CATEGORIES, APPS, listApps, searchApps, getAppSchema, isFinancialBlocked };
