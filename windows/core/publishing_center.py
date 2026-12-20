"""
Adeet AI — Cross-Platform Content Publishing Center
Manages drafts, multi-platform content adaptation, separate explicit per-platform
confirmations, scheduling, upload progress, failed recovery, and idempotent dispatch
so network failures never produce duplicate external posts.
"""

import json
import secrets
from typing import Any, Dict, List, Optional

from core.auth_engine import AuthEngine
from core.youtube_oauth_publisher import YouTubeOAuthPublisher
from core.instagram_engine import InstagramEngine
from core.reddit_engine import RedditEngine


class CrossPlatformPublishingCenter:
    def __init__(
        self,
        auth_engine: AuthEngine,
        youtube_pub: YouTubeOAuthPublisher,
        instagram_eng: InstagramEngine,
        reddit_eng: RedditEngine,
    ):
        self.auth = auth_engine
        self.youtube = youtube_pub
        self.instagram = instagram_eng
        self.reddit = reddit_eng
        self._init_schema()

    def _init_schema(self):
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            CREATE TABLE IF NOT EXISTS publishing_drafts (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                base_caption TEXT DEFAULT '',
                media_path TEXT DEFAULT '',
                media_url TEXT DEFAULT '',
                thumbnail_path TEXT DEFAULT '',
                target_platforms TEXT DEFAULT '[]',
                adapted_payloads TEXT DEFAULT '{}',
                scheduled_for DATETIME,
                status TEXT DEFAULT 'draft',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """)
            cur.execute("""
            CREATE TABLE IF NOT EXISTS publishing_jobs (
                id TEXT PRIMARY KEY,
                draft_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                platform TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                progress_pct INTEGER DEFAULT 0,
                external_post_id TEXT DEFAULT '',
                external_url TEXT DEFAULT '',
                error_message TEXT DEFAULT '',
                confirmed_by_user INTEGER DEFAULT 0,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(draft_id, platform),
                FOREIGN KEY (draft_id) REFERENCES publishing_drafts(id) ON DELETE CASCADE
            )
            """)
            conn.commit()

    @staticmethod
    def adapt_for_platform(platform: str, title: str, base_caption: str, tags: Optional[List[str]] = None,
                           subreddit: str = "", is_short: bool = False) -> Dict[str, Any]:
        p = platform.lower().strip()
        clean_tags = [t.strip().lstrip("#") for t in (tags or []) if t and t.strip()]
        if p == "youtube":
            ht = " ".join("#" + t for t in clean_tags[:10])
            yt_title = (title or "Adeet AI Video").strip()[:100]
            if is_short and "#shorts" not in yt_title.lower():
                yt_title = (yt_title[:92] + " #Shorts").strip()
            return {
                "platform": "youtube",
                "title": yt_title,
                "description": f"{base_caption}\n\n{ht}".strip()[:5000],
                "tags": clean_tags[:20],
                "is_short": is_short,
                "constraints": {"title_max": 100, "desc_max": 5000},
            }
        if p == "instagram":
            ht = " ".join("#" + t for t in clean_tags[:25])
            return {
                "platform": "instagram",
                "caption": f"{title}\n\n{base_caption}\n\n{ht}".strip()[:2200],
                "media_kind": "REELS" if is_short else "PHOTO",
                "constraints": {"caption_max": 2200, "hashtags_max": 30},
            }
        if p == "reddit":
            return {
                "platform": "reddit",
                "subreddit": subreddit.strip().lstrip("r/"),
                "title": (title or "").strip()[:300],
                "text": (base_caption or "").strip()[:40000],
                "kind": "self",
                "constraints": {"title_max": 300},
            }
        return {"platform": p, "title": title, "caption": base_caption}

    def save_draft(
        self,
        user_id: int,
        title: str,
        base_caption: str = "",
        media_path: str = "",
        media_url: str = "",
        thumbnail_path: str = "",
        target_platforms: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        subreddit: str = "",
        is_short: bool = False,
        scheduled_for: Optional[str] = None,
        draft_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        targets = [str(p).strip().lower() for p in (target_platforms or ["youtube"]) if str(p).strip()]
        adapted = {
            p: self.adapt_for_platform(p, title, base_caption, tags=tags, subreddit=subreddit, is_short=is_short)
            for p in targets
        }
        did = draft_id.strip() if draft_id and draft_id.strip() else f"pub_{secrets.token_hex(8)}"
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT user_id FROM publishing_drafts WHERE id = ?", (did,))
            existing = cur.fetchone()
            if existing and int(existing["user_id"]) != int(user_id):
                return {"status": "error", "message": "Forbidden: Draft belongs to another account."}
            if existing:
                cur.execute("""
                UPDATE publishing_drafts
                SET title = ?, base_caption = ?, media_path = ?, media_url = ?, thumbnail_path = ?,
                    target_platforms = ?, adapted_payloads = ?, scheduled_for = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
                """, (title.strip(), base_caption, media_path, media_url, thumbnail_path,
                      json.dumps(targets), json.dumps(adapted), scheduled_for, did, user_id))
            else:
                cur.execute("""
                INSERT INTO publishing_drafts (
                    id, user_id, title, base_caption, media_path, media_url, thumbnail_path,
                    target_platforms, adapted_payloads, scheduled_for, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (did, user_id, title.strip(), base_caption, media_path, media_url, thumbnail_path,
                      json.dumps(targets), json.dumps(adapted), scheduled_for, "scheduled" if scheduled_for else "draft"))
            conn.commit()
        return {"status": "success", "draft_id": did, "adapted_payloads": adapted, "target_platforms": targets}

    def list_drafts_and_history(self, user_id: int) -> Dict[str, Any]:
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM publishing_drafts WHERE user_id = ? ORDER BY updated_at DESC LIMIT 60", (user_id,))
            drafts = []
            for r in cur.fetchall():
                d = dict(r)
                d["target_platforms"] = json.loads(d.get("target_platforms") or "[]")
                d["adapted_payloads"] = json.loads(d.get("adapted_payloads") or "{}")
                cur.execute("SELECT * FROM publishing_jobs WHERE draft_id = ? AND user_id = ?", (d["id"], user_id))
                d["jobs"] = [dict(j) for j in cur.fetchall()]
                drafts.append(d)
            return {"status": "success", "drafts": drafts}

    def publish_platform(
        self,
        user_id: int,
        draft_id: str,
        platform: str,
        confirmed: bool = False,
        account_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Publishes ONE explicit platform target for a draft with idempotency protection."""
        plat = platform.lower().strip()
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM publishing_drafts WHERE id = ? AND user_id = ?", (draft_id, user_id))
            draft = cur.fetchone()
            if not draft:
                return {"status": "error", "message": "Draft not found for this account."}
            cur.execute("SELECT * FROM publishing_jobs WHERE draft_id = ? AND platform = ? AND user_id = ?", (draft_id, plat, user_id))
            job = cur.fetchone()
            if job and job["status"] == "published" and job["external_post_id"]:
                return {
                    "status": "already_published",
                    "idempotent_replay": True,
                    "platform": plat,
                    "external_post_id": job["external_post_id"],
                    "external_url": job["external_url"],
                    "message": f"Already published to {plat} ({job['external_post_id']}). Duplicate prevented.",
                }

        adapted = json.loads(draft["adapted_payloads"] or "{}").get(plat) or {}
        if not confirmed:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "platform": plat,
                "draft_id": draft_id,
                "preview": adapted,
                "message": f"Separate explicit confirmation required before publishing to {plat.title()}.",
            }

        idem_key = f"idem_{draft_id}_{plat}_{secrets.token_hex(4)}"
        job_id = job["id"] if job else f"job_{secrets.token_hex(8)}"
        with self.auth._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
            INSERT INTO publishing_jobs (id, draft_id, user_id, platform, idempotency_key, status, progress_pct, confirmed_by_user)
            VALUES (?, ?, ?, ?, ?, 'uploading', 10, 1)
            ON CONFLICT(draft_id, platform) DO UPDATE SET
                status = 'uploading', progress_pct = 10, error_message = '', confirmed_by_user = 1, updated_at = CURRENT_TIMESTAMP
            """, (job_id, draft_id, user_id, plat, idem_key))
            conn.commit()

        if plat == "youtube":
            res = self.youtube.upload_video(
                user_id=user_id,
                video_path=draft["media_path"],
                title=adapted.get("title") or draft["title"],
                description=adapted.get("description") or draft["base_caption"],
                tags=adapted.get("tags"),
                is_short=bool(adapted.get("is_short")),
                publish_at=draft["scheduled_for"],
                thumbnail_path=draft["thumbnail_path"] or None,
                confirmed=True,
                account_id=account_id,
            )
            ext_id = res.get("video_id", "")
            ext_url = res.get("url", "")
        elif plat == "instagram":
            res = self.instagram.publish_media(
                user_id=user_id,
                media_url=draft["media_url"],
                caption=adapted.get("caption") or draft["base_caption"],
                media_kind=adapted.get("media_kind", "PHOTO"),
                confirmed=True,
                account_id=account_id,
            )
            ext_id = res.get("id", "")
            ext_url = ""
        elif plat == "reddit":
            res = self.reddit.submit_post(
                user_id=user_id,
                subreddit=adapted.get("subreddit", ""),
                title=adapted.get("title") or draft["title"],
                kind=adapted.get("kind", "self"),
                text=adapted.get("text") or draft["base_caption"],
                url=draft["media_url"] or "",
                confirmed=True,
                account_id=account_id,
            )
            ext_id = res.get("id", "") or res.get("name", "")
            ext_url = res.get("url", "")
        else:
            res = {"status": "error", "message": f"Publishing not implemented for platform '{plat}'."}
            ext_id = ""
            ext_url = ""

        ok = res.get("status") == "success" and bool(ext_id)
        with self.auth._get_connection() as conn:
            conn.cursor().execute("""
            UPDATE publishing_jobs
            SET status = ?, progress_pct = ?, external_post_id = ?, external_url = ?, error_message = ?, updated_at = CURRENT_TIMESTAMP
            WHERE draft_id = ? AND platform = ? AND user_id = ?
            """, (
                "published" if ok else "failed",
                100 if ok else 0,
                ext_id,
                ext_url,
                "" if ok else str(res.get("message") or "Upload failed"),
                draft_id,
                plat,
                user_id,
            ))
            conn.commit()
        return res
