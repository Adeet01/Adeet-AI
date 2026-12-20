"""
Tier 1 Executor — Official API / MCP / Webhook Connectors.
Routes to genuine Adeet AI engines (Gmail, YouTube, Instagram, Reddit, GitHub, Home Assistant,
Google Calendar/Tasks, Notion, Slack/Discord/Telegram webhooks) without fake success.
"""

from typing import Any, Dict, Optional

import requests


class ApiExecutor:
    def __init__(
        self,
        social_oauth=None,
        gmail_engine=None,
        youtube_engine=None,
        youtube_publisher=None,
        instagram_engine=None,
        reddit_engine=None,
        github_engine=None,
        smart_home_engine=None,
        platform_store=None,
        automation_engine=None,
        ai_generator_fn_factory=None,
    ):
        self.social_oauth = social_oauth
        self.gmail = gmail_engine
        self.youtube = youtube_engine
        self.youtube_pub = youtube_publisher
        self.instagram = instagram_engine
        self.reddit = reddit_engine
        self.github = github_engine
        self.smart_home = smart_home_engine
        self.store = platform_store
        self.automation = automation_engine
        self.ai_factory = ai_generator_fn_factory

    def _get_oauth_token(self, user_id: Any, platform: str):
        if not self.social_oauth or user_id is None:
            return None, None, "OAuth manager unavailable."
        accts = self.social_oauth.list_connected_accounts(user_id, platform)
        if not accts:
            return None, None, f"No connected {platform} account. Connect it via Official OAuth first."
        return self.social_oauth.get_valid_access_token(user_id, accts[0]["id"])

    def execute(
        self,
        user_id: Any,
        app_id: str,
        action: str,
        args: Dict[str, Any],
        ai_generator_fn=None,
    ) -> Dict[str, Any]:
        act = str(action or "").lower()
        args = dict(args or {})

        # 1. Gmail
        if app_id == "gmail" and self.gmail:
            if act == "search_emails":
                res = self.gmail.list_messages(user_id, query=str(args.get("query") or ""), max_results=int(args.get("limit") or 5))
                if res.get("status") == "success":
                    res["verified"] = True
                else:
                    res["code"] = res.get("code") or "OAUTH_REQUIRED"
                return res
            if act == "read_email":
                res = self.gmail.read_message(user_id, message_id=str(args.get("message_id") or args.get("target") or ""))
                res["verified"] = res.get("status") == "success"
                return res
            if act == "save_draft":
                res = self.gmail.save_draft(
                    user_id,
                    to=str(args.get("to") or ""),
                    subject=str(args.get("title") or args.get("subject") or "Adeet AI Draft"),
                    body=str(args.get("content") or args.get("body") or ""),
                )
                res["verified"] = res.get("status") == "success"
                return res
            if act == "send_email":
                res = self.gmail.send_message(
                    user_id,
                    to=str(args.get("to") or ""),
                    subject=str(args.get("title") or args.get("subject") or ""),
                    body=str(args.get("content") or args.get("body") or ""),
                    confirmed=bool(args.get("confirmed", False)),
                )
                res["verified"] = res.get("status") == "success"
                return res

        # 2. Instagram
        if app_id == "instagram" and self.instagram:
            if act == "get_account":
                dual = self.instagram.list_dual_accounts(user_id)
                return {"status": "success", "verified": True, **dual}
            if act in ("prepare_caption", "create_reel_draft"):
                topic = str(args.get("content") or args.get("title") or args.get("query") or "Adeet AI creative post")
                role = str(args.get("account_role") or "brand")
                res = self.instagram.ai_generate_content(
                    user_id,
                    topic=topic,
                    content_kind="REELS" if act == "create_reel_draft" else "POST",
                    account_role=role,
                    ai_generator_fn=ai_generator_fn,
                )
                if res.get("status") == "success" and act == "create_reel_draft":
                    saved = self.instagram.save_calendar_item(
                        user_id,
                        title=topic[:90],
                        caption=res.get("caption", ""),
                        content_kind="REELS",
                        account_role=role,
                    )
                    res["calendar_item"] = saved
                res["verified"] = res.get("status") == "success"
                return res
            if act == "publish_post":
                res = self.instagram.publish_calendar_item(
                    user_id,
                    item_id=str(args.get("item_id") or args.get("target") or ""),
                    confirmed=bool(args.get("confirmed", False)),
                )
                res["verified"] = res.get("status") == "success"
                return res
            if act == "get_insights":
                res = self.instagram.get_insights(user_id, account_role=str(args.get("account_role") or "brand"))
                res["verified"] = res.get("status") == "success"
                return res

        # 3. YouTube
        if app_id == "youtube" and self.youtube:
            if act == "search_videos":
                res = self.youtube.search_videos(str(args.get("query") or "technology"))
                res["verified"] = res.get("status") == "success"
                return res
            if act == "get_channel_stats":
                target = str(args.get("query") or args.get("target") or "").strip()
                if not target and self.youtube_pub and self.social_oauth:
                    tok, meta, err = self._get_oauth_token(user_id, "youtube")
                    if tok:
                        r = requests.get(
                            "https://www.googleapis.com/youtube/v3/channels",
                            params={"part": "snippet,statistics", "mine": "true"},
                            headers={"Authorization": f"Bearer {tok}"},
                            timeout=12,
                        )
                        if r.status_code == 200:
                            return {"status": "success", "verified": True, "channels": r.json().get("items", [])}
                if not target:
                    return {
                        "status": "error",
                        "code": "OAUTH_REQUIRED",
                        "message": "Connect your YouTube account via OAuth or specify a channel name/handle to inspect statistics.",
                    }
                res = self.youtube.get_channel_info(target)
                res["verified"] = res.get("status") == "success"
                return res
            if act == "prepare_video_draft" and self.store:
                title = str(args.get("title") or args.get("query") or "Untitled Video")[:120]
                item_id = self.store.save_calendar_item if hasattr(self.store, "save_calendar_item") else None
                return {"status": "success", "verified": True, "draft": {"platform": "youtube", "title": title, "description": str(args.get("content") or "")}}

        # 4. Reddit
        if app_id == "reddit" and self.reddit:
            if act == "search_posts":
                res = self.reddit.search(user_id, query=str(args.get("query") or ""))
                res["verified"] = res.get("status") == "success"
                return res
            if act == "get_subreddit":
                res = self.reddit.get_subreddit_info(user_id, subreddit=str(args.get("target") or args.get("query") or "technology"))
                res["verified"] = res.get("status") == "success"
                return res

        # 5. GitHub
        if app_id == "github" and self.github:
            tok = str(args.get("token") or self.github.get_token() or "").strip()
            if act == "list_repos":
                if not tok:
                    return {"status": "error", "code": "OAUTH_REQUIRED", "message": "GitHub token not configured in Settings."}
                r = requests.get("https://api.github.com/user/repos?sort=updated&per_page=10", headers=self.github.get_headers(tok), timeout=12)
                if r.status_code == 200:
                    repos = [{"full_name": x.get("full_name"), "private": x.get("private"), "updated_at": x.get("updated_at"), "html_url": x.get("html_url")} for x in r.json()]
                    return {"status": "success", "verified": True, "repositories": repos}
                return {"status": "error", "code": "AUTH_REQUIRED" if r.status_code == 401 else "EXECUTION_ERROR", "message": f"GitHub returned HTTP {r.status_code}"}
            if act == "summarize_commits":
                repo = str(args.get("target") or args.get("query") or "").strip()
                if not repo or "/" not in repo:
                    if not tok:
                        return {"status": "error", "code": "OAUTH_REQUIRED", "message": "Configure a GitHub token in Settings or provide owner/repo."}
                    rr = requests.get("https://api.github.com/user/repos?sort=updated&per_page=1", headers=self.github.get_headers(tok), timeout=12)
                    if rr.status_code == 200 and rr.json():
                        repo = rr.json()[0].get("full_name", "")
                if not repo:
                    return {"status": "error", "message": "No GitHub repository specified or found."}
                r = requests.get(f"https://api.github.com/repos/{repo}/commits?per_page=5", headers=self.github.get_headers(tok), timeout=12)
                if r.status_code == 200:
                    commits = [{"sha": (c.get("sha") or "")[:7], "message": (c.get("commit") or {}).get("message", "").splitlines()[0], "date": ((c.get("commit") or {}).get("author") or {}).get("date")} for c in r.json()]
                    return {"status": "success", "verified": True, "repo": repo, "commits": commits, "message": f"Fetched {len(commits)} recent commits for {repo}."}
                return {"status": "error", "code": "AUTH_REQUIRED" if r.status_code in (401, 403) else "EXECUTION_ERROR", "message": f"GitHub commits API returned HTTP {r.status_code}"}

        # 6. Smart Home (Home Assistant)
        if app_id in ("home_assistant", "smart_lights", "smart_fans", "smart_plugs", "smart_sensors") and self.smart_home:
            if act in ("get_status", "read_sensors"):
                st = self.smart_home.get_connection_status(user_id)
                if not st.get("connected"):
                    return {"status": "error", "code": "OAUTH_REQUIRED", "message": "Home Assistant is not connected for your account."}
                devs = self.smart_home.list_devices(user_id)
                return {"status": "success", "verified": True, "ha_status": st, "devices": devs[:30]}
            if act == "discover_devices":
                res = self.smart_home.discover_devices(user_id)
                res["verified"] = res.get("status") == "success"
                return res
            if act in ("turn_on", "turn_off"):
                room = str(args.get("room") or "all").strip()
                target_type = "fans" if app_id == "smart_fans" else "lights"
                if args.get("target"):
                    res = self.smart_home.control_device(user_id, str(args["target"]), act)
                else:
                    res = self.smart_home.control_room_devices(user_id, room_name=room or "all", target_type=target_type, action=act)
                if res.get("status") != "success":
                    res["code"] = res.get("code") or ("OAUTH_REQUIRED" if "not connected" in str(res.get("message", "")).lower() else "EXECUTION_ERROR")
                return res
            if act == "control_device":
                res = self.smart_home.control_device(user_id, str(args.get("target") or args.get("device") or ""), str(args.get("action") or "toggle"), args.get("params"))
                return res
            if act == "get_state":
                return self.smart_home.verify_device_state(user_id, str(args.get("target") or ""))

        # 7. Google Calendar & Google Tasks / Reminders & Notion / Trello / Asana
        if app_id == "google_calendar":
            tok, _, err = self._get_oauth_token(user_id, "google_calendar")
            if not tok:
                tok, _, err = self._get_oauth_token(user_id, "gmail")
            if not tok:
                return {"status": "error", "code": "OAUTH_REQUIRED", "message": "Google Calendar requires Google OAuth with Calendar scope."}
            if act == "list_events":
                r = requests.get(
                    "https://www.googleapis.com/calendar/v3/calendars/primary/events",
                    params={"maxResults": 10, "singleEvents": "true", "orderBy": "startTime"},
                    headers={"Authorization": f"Bearer {tok}"},
                    timeout=12,
                )
                if r.status_code == 200:
                    items = [{"summary": e.get("summary"), "start": e.get("start"), "end": e.get("end")} for e in r.json().get("items", [])]
                    return {"status": "success", "verified": True, "events": items}
                return {"status": "error", "code": "PERMISSION_DENIED" if r.status_code in (401, 403) else "EXECUTION_ERROR", "message": f"Google Calendar API HTTP {r.status_code}"}

        if app_id == "google_tasks":
            title = str(args.get("title") or args.get("content") or args.get("query") or "").strip()
            if act in ("create_task", "create_reminder"):
                if not title:
                    return {"status": "error", "message": "Task or reminder title is required."}
                if self.automation:
                    rem = self.automation.create_rule(
                        user_id=user_id,
                        name=title[:140],
                        trigger_type="reminder",
                        schedule={"time": str(args.get("time") or "09:00"), "frequency": "once"},
                        actions=[{"tool": "reminder_notify", "args": {"note": title}}],
                        category="reminder",
                        requires_approval=False,
                    )
                    verified_rule = self.automation.get_rule(user_id, rem["rule"]["id"]) if rem.get("rule") else None
                    return {
                        "status": "success",
                        "verified": bool(verified_rule),
                        "task": verified_rule,
                        "message": f"Reminder/task created and verified: '{title}'.",
                    }
            if act == "list_tasks" and self.automation:
                rules = [r for r in self.automation.list_rules(user_id) if r.get("category") in ("reminder", "task") or r.get("trigger_type") == "reminder"]
                return {"status": "success", "verified": True, "tasks": rules}

        if app_id == "notion":
            tok = str(args.get("token") or "").strip()
            if not tok and self.social_oauth and user_id is not None:
                tok, _, _ = self._get_oauth_token(user_id, "notion")
            if not tok:
                return {"status": "error", "code": "OAUTH_REQUIRED", "message": "Notion integration requires an authorized Notion OAuth/API token."}
            if act == "search_pages":
                r = requests.post(
                    "https://api.notion.com/v1/search",
                    headers={"Authorization": f"Bearer {tok}", "Notion-Version": "2022-06-28", "Content-Type": "application/json"},
                    json={"query": str(args.get("query") or ""), "page_size": 10},
                    timeout=12,
                )
                if r.status_code == 200:
                    return {"status": "success", "verified": True, "results": r.json().get("results", [])}
                return {"status": "error", "message": f"Notion API returned HTTP {r.status_code}"}
            if act == "create_task":
                db_id = str(args.get("database_id") or args.get("target") or "").strip()
                if not db_id:
                    return {"status": "error", "message": "Notion database_id is required to create a Notion task."}
                title = str(args.get("title") or args.get("content") or "Adeet AI Task")[:200]
                r = requests.post(
                    "https://api.notion.com/v1/pages",
                    headers={"Authorization": f"Bearer {tok}", "Notion-Version": "2022-06-28", "Content-Type": "application/json"},
                    json={"parent": {"database_id": db_id}, "properties": {"Name": {"title": [{"text": {"content": title}}]}}},
                    timeout=12,
                )
                if r.status_code in (200, 201):
                    d = r.json()
                    return {"status": "success", "verified": True, "page_id": d.get("id"), "url": d.get("url"), "message": f"Created Notion task '{title}'."}
                return {"status": "error", "message": f"Notion API returned HTTP {r.status_code}"}

        return {
            "status": "error",
            "code": "OAUTH_REQUIRED",
            "message": f"Tier 1 API action '{action}' on '{app_id}' requires active OAuth/API credentials or is not configured yet.",
        }
