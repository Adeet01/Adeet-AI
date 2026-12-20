"""
Adeet AI — Official YouTube Data v3 & Analytics OAuth Engine
Handles channel lookup, search, playlists, video & Shorts resumable uploads,
thumbnails, scheduled publishing (publishAt), analytics, and AI metadata drafts.
"""

import json
import os
from typing import Any, Callable, Dict, List, Optional

import requests

from core.social_oauth import SocialOAuthManager


YT_API = "https://www.googleapis.com/youtube/v3"
YT_UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
YT_ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"


class YouTubeOAuthPublisher:
    def __init__(self, oauth_manager: SocialOAuthManager):
        self.oauth = oauth_manager

    def _auth(self, user_id: int, account_id: Optional[str] = None):
        if account_id:
            return self.oauth.get_valid_access_token(user_id, account_id)
        accts = self.oauth.list_connected_accounts(user_id, platform="youtube")
        if not accts:
            return None, None, "No YouTube channel connected. Connect YouTube in Social Connections first."
        return self.oauth.get_valid_access_token(user_id, accts[0]["id"])

    def get_my_channel(self, user_id: int, account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        try:
            r = requests.get(
                f"{YT_API}/channels",
                params={"part": "snippet,statistics,contentDetails", "mine": "true"},
                headers={"Authorization": f"Bearer {token}"},
                timeout=12,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"YouTube API error (HTTP {r.status_code}): {r.text[:220]}"}
            items = (r.json() or {}).get("items") or []
            if not items:
                return {"status": "error", "message": "No YouTube channel found on this Google account."}
            return {"status": "success", "account": acct, "channel": items[0]}
        except Exception as e:
            return {"status": "error", "message": f"YouTube channel request failed: {e}"}

    def update_channel_description(self, user_id: int, channel_id: str, description: str, confirmed: bool = False,
                                   account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        if not confirmed:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "preview": {"channel_id": channel_id, "description": (description or "")[:400]},
                "message": "Confirm updating your YouTube channel description.",
            }
        try:
            r = requests.put(
                f"{YT_API}/channels",
                params={"part": "brandingSettings"},
                json={"id": channel_id, "brandingSettings": {"channel": {"description": description}}},
                headers={"Authorization": f"Bearer {token}"},
                timeout=12,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"Channel update failed (HTTP {r.status_code}): {r.text[:200]}"}
            return {"status": "success", "channel": r.json()}
        except Exception as e:
            return {"status": "error", "message": f"Channel update error: {e}"}

    def search_official(self, user_id: int, query: str, search_type: str = "video", max_results: int = 12,
                        account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        stype = search_type if search_type in ("video", "channel", "playlist") else "video"
        try:
            r = requests.get(
                f"{YT_API}/search",
                params={"part": "snippet", "q": query.strip(), "type": stype, "maxResults": max(1, min(25, int(max_results)))},
                headers={"Authorization": f"Bearer {token}"},
                timeout=12,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"YouTube search error (HTTP {r.status_code}): {r.text[:200]}"}
            return {"status": "success", "items": (r.json() or {}).get("items") or []}
        except Exception as e:
            return {"status": "error", "message": f"YouTube search failed: {e}"}

    def list_playlists(self, user_id: int, account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        try:
            r = requests.get(
                f"{YT_API}/playlists",
                params={"part": "snippet,contentDetails,status", "mine": "true", "maxResults": 25},
                headers={"Authorization": f"Bearer {token}"},
                timeout=12,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"Playlists fetch failed (HTTP {r.status_code})"}
            return {"status": "success", "playlists": (r.json() or {}).get("items") or []}
        except Exception as e:
            return {"status": "error", "message": f"Playlists error: {e}"}

    def create_playlist(self, user_id: int, title: str, description: str = "", privacy_status: str = "private",
                        confirmed: bool = False, account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        if not title or not title.strip():
            return {"status": "error", "message": "Playlist title is required."}
        priv = privacy_status if privacy_status in ("private", "unlisted", "public") else "private"
        if not confirmed:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "preview": {"title": title.strip(), "description": description, "privacy": priv},
                "message": "Confirm creating this YouTube playlist.",
            }
        try:
            r = requests.post(
                f"{YT_API}/playlists",
                params={"part": "snippet,status"},
                json={"snippet": {"title": title.strip(), "description": description}, "status": {"privacyStatus": priv}},
                headers={"Authorization": f"Bearer {token}"},
                timeout=12,
            )
            if r.status_code not in (200, 201):
                return {"status": "error", "message": f"Create playlist failed (HTTP {r.status_code}): {r.text[:200]}"}
            return {"status": "success", "playlist": r.json()}
        except Exception as e:
            return {"status": "error", "message": f"Create playlist error: {e}"}

    def add_to_playlist(self, user_id: int, playlist_id: str, video_id: str, account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        try:
            r = requests.post(
                f"{YT_API}/playlistItems",
                params={"part": "snippet"},
                json={"snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
                headers={"Authorization": f"Bearer {token}"},
                timeout=12,
            )
            if r.status_code not in (200, 201):
                return {"status": "error", "message": f"Add to playlist failed (HTTP {r.status_code})"}
            return {"status": "success", "item": r.json()}
        except Exception as e:
            return {"status": "error", "message": f"Playlist add error: {e}"}

    def get_video_analytics(self, user_id: int, start_date: str, end_date: str, video_id: Optional[str] = None,
                            account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        params: Dict[str, Any] = {
            "ids": "channel==MINE",
            "startDate": start_date,
            "endDate": end_date,
            "metrics": "views,estimatedMinutesWatched,averageViewDuration,likes,subscribersGained",
            "dimensions": "day",
        }
        if video_id:
            params["filters"] = f"video=={video_id}"
        try:
            r = requests.get(YT_ANALYTICS, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=15)
            if r.status_code != 200:
                return {"status": "error", "message": f"YouTube Analytics API error (HTTP {r.status_code}): {r.text[:220]}"}
            return {"status": "success", "analytics": r.json()}
        except Exception as e:
            return {"status": "error", "message": f"Analytics request failed: {e}"}

    def generate_ai_metadata(self, topic_or_script: str, is_short: bool = False, ai_engine: Any = None) -> Dict[str, Any]:
        base_topic = (topic_or_script or "Adeet AI Video").strip()
        if ai_engine is not None:
            prompt = (
                f"Generate YouTube {'Shorts ' if is_short else ''}metadata for:\n{base_topic[:1500]}\n"
                f"Respond ONLY in strict JSON: {{\"title\":\"...\",\"description\":\"...\",\"tags\":[...],\"hashtags\":[\"#...\"]}}"
            )
            try:
                res = ai_engine.generate_response(prompt, mode="normal")
                raw = (res or {}).get("reply") or ""
                s = raw.find("{")
                e = raw.rfind("}")
                if s != -1 and e > s:
                    parsed = json.loads(raw[s:e + 1])
                    if isinstance(parsed, dict) and parsed.get("title"):
                        return {"status": "success", **parsed}
            except Exception:
                pass
        tags = ["AdeetAI", "Technology", "Shorts"] if is_short else ["AdeetAI", "Tutorial", "Technology"]
        title = base_topic[:90] + (" #Shorts" if is_short and "#shorts" not in base_topic.lower() else "")
        return {
            "status": "success",
            "title": title[:100],
            "description": f"{base_topic}\n\n" + ("#Shorts " if is_short else "") + "#AdeetAI",
            "tags": tags,
            "hashtags": ["#Shorts", "#AdeetAI"] if is_short else ["#AdeetAI"],
        }

    def upload_video(
        self,
        user_id: int,
        video_path: str,
        title: str,
        description: str = "",
        tags: Optional[List[str]] = None,
        category_id: str = "22",
        privacy_status: str = "private",
        is_short: bool = False,
        publish_at: Optional[str] = None,
        thumbnail_path: Optional[str] = None,
        confirmed: bool = False,
        account_id: Optional[str] = None,
        progress_cb: Optional[Callable[[int, str], None]] = None,
    ) -> Dict[str, Any]:
        if not video_path or not os.path.isfile(video_path):
            return {"status": "error", "message": "Selected video file does not exist on disk."}
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}

        clean_title = (title or os.path.basename(video_path)).strip()[:100]
        clean_desc = (description or "").strip()
        if is_short and "#shorts" not in clean_title.lower() and "#shorts" not in clean_desc.lower():
            clean_desc = (clean_desc + "\n\n#Shorts").strip()
        priv = privacy_status if privacy_status in ("private", "unlisted", "public") else "private"
        status_obj: Dict[str, Any] = {"privacyStatus": priv, "selfDeclaredMadeForKids": False}
        if publish_at:
            # YouTube Data API v3 requires privacyStatus='private' when scheduling publishAt
            status_obj["privacyStatus"] = "private"
            status_obj["publishAt"] = publish_at

        preview = {
            "channel": (acct or {}).get("account_label", ""),
            "video_file": os.path.basename(video_path),
            "size_bytes": os.path.getsize(video_path),
            "title": clean_title,
            "description_preview": clean_desc[:300],
            "tags": tags or [],
            "category_id": category_id,
            "privacy_status": status_obj["privacyStatus"],
            "publish_at": publish_at or "",
            "is_short": is_short,
            "thumbnail": os.path.basename(thumbnail_path) if thumbnail_path else "",
        }
        if not confirmed:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "preview": preview,
                "message": "Review full YouTube preview and confirm upload before publishing.",
            }

        metadata = {
            "snippet": {
                "title": clean_title,
                "description": clean_desc,
                "tags": tags or [],
                "categoryId": str(category_id or "22"),
            },
            "status": status_obj,
        }
        total_size = os.path.getsize(video_path)
        try:
            if progress_cb:
                progress_cb(5, "Initializing YouTube resumable upload session")
            init_r = requests.post(
                YT_UPLOAD,
                params={"uploadType": "resumable", "part": "snippet,status"},
                json=metadata,
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Upload-Content-Length": str(total_size),
                    "X-Upload-Content-Type": "video/*",
                },
                timeout=20,
            )
            if init_r.status_code not in (200, 201) or "Location" not in init_r.headers:
                return {"status": "error", "message": f"YouTube upload init rejected (HTTP {init_r.status_code}): {init_r.text[:240]}"}

            upload_url = init_r.headers["Location"]
            chunk_size = 4 * 1024 * 1024
            sent = 0
            final_resp = None
            with open(video_path, "rb") as vf:
                while sent < total_size:
                    chunk = vf.read(chunk_size)
                    if not chunk:
                        break
                    end_byte = sent + len(chunk) - 1
                    cr = requests.put(
                        upload_url,
                        data=chunk,
                        headers={
                            "Content-Length": str(len(chunk)),
                            "Content-Range": f"bytes {sent}-{end_byte}/{total_size}",
                            "Content-Type": "video/*",
                        },
                        timeout=60,
                    )
                    sent += len(chunk)
                    if progress_cb:
                        progress_cb(10 + int(80 * sent / max(1, total_size)), f"Uploaded {sent}/{total_size} bytes")
                    if cr.status_code in (200, 201):
                        final_resp = cr
                        break
                    if cr.status_code != 308:
                        return {"status": "error", "message": f"YouTube upload interrupted (HTTP {cr.status_code}): {cr.text[:220]}"}

            if not final_resp or final_resp.status_code not in (200, 201):
                return {"status": "error", "message": "YouTube upload did not receive confirmation from YouTube servers."}

            video_data = final_resp.json() or {}
            video_id = video_data.get("id")
            if not video_id:
                return {"status": "error", "message": "YouTube response missing confirmed video ID."}

            thumb_status = "none"
            if thumbnail_path and os.path.isfile(thumbnail_path):
                with open(thumbnail_path, "rb") as tf:
                    tr = requests.post(
                        "https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                        params={"videoId": video_id, "uploadType": "media"},
                        data=tf.read(),
                        headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"},
                        timeout=20,
                    )
                thumb_status = "uploaded" if tr.status_code in (200, 201) else f"failed_http_{tr.status_code}"

            if progress_cb:
                progress_cb(100, f"YouTube confirmed video {video_id}")
            return {
                "status": "success",
                "video_id": video_id,
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "thumbnail_status": thumb_status,
                "processing_status": "uploaded_pending_youtube_processing",
                "video": video_data,
            }
        except Exception as e:
            return {"status": "error", "message": f"YouTube upload error: {e}"}
