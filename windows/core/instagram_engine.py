"""
Adeet AI — Official Instagram AI Manager & Studio Engine
Supports dual isolated account modes:
  1) My Instagram (Personal): Official profile read (where Meta permits) + AI caption/hashtag/
     Reel-script/comment-reply drafting. Explicitly blocks unsupported auto-publishing/Insights.
  2) Adeet AI Instagram (Brand Professional): Business/Creator Meta Graph API content
     publishing (two-step container flow, gated by human approval), insights, comments & calendar.
Never scrapes Instagram, stores passwords, or bypasses Meta API restrictions.
"""

import json
import secrets
from typing import Any, Callable, Dict, List, Optional

import requests

from core.social_oauth import SocialOAuthManager, resolve_account_capabilities
from core.platform_store import PlatformStore


def _uid_val(user_id):
    if isinstance(user_id, int) and not isinstance(user_id, bool):
        return user_id
    s = str(user_id or "").strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return s



GRAPH_BASE = "https://graph.facebook.com/v19.0"


class InstagramEngine:
    def __init__(self, oauth_manager: SocialOAuthManager, store: Optional[PlatformStore] = None):
        self.oauth = oauth_manager
        self.store = store or PlatformStore(oauth_manager.auth_engine, vault=oauth_manager.vault)

    def list_dual_accounts(self, user_id: int) -> Dict[str, Any]:
        """Separates user's Personal ('My Instagram') and Brand ('Adeet AI Instagram') accounts & capabilities."""
        personal = self.oauth.list_connected_accounts(user_id, platform="instagram_personal")
        brand_all = self.oauth.list_connected_accounts(user_id, platform="instagram")
        brand: List[Dict[str, Any]] = []
        for a in brand_all:
            caps = resolve_account_capabilities("instagram", a.get("profile"))
            if caps.get("account_role") == "personal" or "PERSONAL" in str((a.get("profile") or {}).get("account_type") or "").upper():
                personal.append(a)
            else:
                brand.append(a)
        return {
            "my_instagram": {
                "platform": "instagram_personal",
                "title": "My Instagram (Personal)",
                "accounts": personal,
                "connected": len(personal) > 0,
                "capabilities": resolve_account_capabilities("instagram_personal", personal[0].get("profile") if personal else {}),
            },
            "brand_instagram": {
                "platform": "instagram",
                "title": "Adeet AI Instagram (Brand / Professional)",
                "accounts": brand,
                "connected": len(brand) > 0,
                "capabilities": resolve_account_capabilities("instagram", brand[0].get("profile") if brand else {"account_type": "BUSINESS_OR_CREATOR", "ig_user_id": "pending"}),
            },
        }

    def _auth_pro(self, user_id: int, account_id: Optional[str] = None):
        if account_id:
            token, acct, err = self.oauth.get_valid_access_token(user_id, account_id)
        else:
            accts = self.oauth.list_connected_accounts(user_id, platform="instagram")
            if not accts:
                return None, None, None, "No Instagram account connected. Connect a Professional account in Social Connections."
            token, acct, err = self.oauth.get_valid_access_token(user_id, accts[0]["id"])
        if err or not token or not acct:
            return None, None, None, err or "Instagram token unavailable."

        prof = acct.get("profile") or {}
        ig_user_id = prof.get("ig_user_id") or prof.get("external_account_id")
        acct_type = str(prof.get("account_type") or "").upper()
        if "PERSONAL" in acct_type or not ig_user_id:
            return None, acct, None, (
                "Official Instagram Graph Content Publishing & Insights APIs require an Instagram Professional "
                "(Business or Creator) account linked to a Facebook Page. Personal Instagram accounts are restricted by Meta policy."
            )
        return token, acct, ig_user_id, ""

    def get_profile_and_media(self, user_id: int, account_id: Optional[str] = None, limit: int = 12) -> Dict[str, Any]:
        token, acct, ig_uid, err = self._auth_pro(user_id, account_id)
        if err:
            return {"status": "error", "code": "INSTAGRAM_ELIGIBILITY_OR_AUTH", "message": err, "account": acct}
        try:
            r = requests.get(
                f"{GRAPH_BASE}/{ig_uid}/media",
                params={"fields": "id,caption,media_type,media_url,permalink,timestamp,like_count,comments_count", "limit": min(25, max(1, int(limit))), "access_token": token},
                timeout=12,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"Instagram Graph API error (HTTP {r.status_code}): {r.text[:220]}"}
            return {"status": "success", "account": acct, "media": (r.json() or {}).get("data") or []}
        except Exception as e:
            return {"status": "error", "message": f"Instagram media fetch error: {e}"}

    def get_insights(self, user_id: int, account_id: Optional[str] = None, period: str = "day") -> Dict[str, Any]:
        token, acct, ig_uid, err = self._auth_pro(user_id, account_id)
        if err:
            return {"status": "error", "code": "INSTAGRAM_ELIGIBILITY_OR_AUTH", "message": err}
        try:
            r = requests.get(
                f"{GRAPH_BASE}/{ig_uid}/insights",
                params={"metric": "impressions,reach,profile_views", "period": period, "access_token": token},
                timeout=12,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"Instagram Insights API error (HTTP {r.status_code}): {r.text[:220]}"}
            return {"status": "success", "insights": (r.json() or {}).get("data") or []}
        except Exception as e:
            return {"status": "error", "message": f"Insights fetch error: {e}"}

    def check_container_status(self, user_id: int, container_id: str, account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, ig_uid, err = self._auth_pro(user_id, account_id)
        if err:
            return {"status": "error", "message": err}
        try:
            r = requests.get(
                f"{GRAPH_BASE}/{container_id}",
                params={"fields": "status_code,status", "access_token": token},
                timeout=10,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"Status check failed (HTTP {r.status_code})"}
            return {"status": "success", **(r.json() or {})}
        except Exception as e:
            return {"status": "error", "message": f"Container status error: {e}"}

    def publish_media(
        self,
        user_id: int,
        media_url: str,
        caption: str = "",
        media_kind: str = "PHOTO",
        confirmed: bool = False,
        account_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Publishes photo (IMAGE) or Reel (REELS) through official two-step IG Graph API container flow."""
        if not media_url or not media_url.startswith(("http://", "https://")):
            return {
                "status": "error",
                "message": "Official Instagram Graph API requires a publicly reachable HTTPS media_url for server-to-server ingestion.",
            }
        token, acct, ig_uid, err = self._auth_pro(user_id, account_id)
        if err:
            return {"status": "error", "code": "INSTAGRAM_ELIGIBILITY_OR_AUTH", "message": err}

        kind_up = (media_kind or "PHOTO").strip().upper()
        is_reel = kind_up in ("REEL", "REELS", "VIDEO")
        preview = {
            "account": (acct or {}).get("account_label", ""),
            "media_kind": "REELS" if is_reel else "PHOTO",
            "media_url": media_url,
            "caption_preview": (caption or "")[:500],
            "note": "Official Meta Graph API publishes immediately once container processing completes; scheduled future publishing is queued locally in Adeet Publishing Center.",
        }
        if not confirmed:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "preview": preview,
                "message": "Confirm publishing this Instagram post.",
            }

        try:
            container_payload: Dict[str, Any] = {"caption": (caption or "")[:2200], "access_token": token}
            if is_reel:
                container_payload["media_type"] = "REELS"
                container_payload["video_url"] = media_url
            else:
                container_payload["image_url"] = media_url

            c_resp = requests.post(f"{GRAPH_BASE}/{ig_uid}/media", data=container_payload, timeout=20)
            c_json = c_resp.json() if c_resp.content else {}
            container_id = c_json.get("id")
            if c_resp.status_code != 200 or not container_id:
                return {"status": "error", "message": f"Instagram container creation failed (HTTP {c_resp.status_code}): {c_resp.text[:240]}"}

            p_resp = requests.post(
                f"{GRAPH_BASE}/{ig_uid}/media_publish",
                data={"creation_id": container_id, "access_token": token},
                timeout=20,
            )
            p_json = p_resp.json() if p_resp.content else {}
            pub_id = p_json.get("id")
            if p_resp.status_code != 200 or not pub_id:
                return {
                    "status": "processing_or_failed",
                    "container_id": container_id,
                    "message": f"Instagram publish pending/rejected (HTTP {p_resp.status_code}): {p_resp.text[:220]}",
                }
            return {"status": "success", "id": pub_id, "container_id": container_id, "media_kind": preview["media_kind"]}
        except Exception as e:
            return {"status": "error", "message": f"Instagram publish failed: {e}"}

    def list_comments(self, user_id: int, media_id: str, account_id: Optional[str] = None, limit: int = 25) -> Dict[str, Any]:
        mid = str(media_id or "").strip()
        if not mid:
            return {"status": "error", "message": "media_id is required."}
        token, acct, ig_uid, err = self._auth_pro(user_id, account_id)
        if err:
            return {"status": "error", "code": "UNSUPPORTED_FOR_PERSONAL_ACCOUNT", "message": err}
        try:
            r = requests.get(
                f"{GRAPH_BASE}/{mid}/comments",
                params={"fields": "id,text,username,timestamp,like_count,replies{id,text,username,timestamp}", "limit": min(50, max(1, int(limit))), "access_token": token},
                timeout=12,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"Comments fetch error (HTTP {r.status_code}): {r.text[:220]}"}
            return {"status": "success", "media_id": mid, "comments": (r.json() or {}).get("data") or []}
        except Exception as e:
            return {"status": "error", "message": f"Comments fetch error: {e}"}

    def reply_to_comment(
        self,
        user_id: int,
        comment_id: str,
        message_text: str,
        confirmed: bool = False,
        account_id: Optional[str] = None,
        account_role: str = "brand",
    ) -> Dict[str, Any]:
        cid = str(comment_id or "").strip()
        msg = str(message_text or "").strip()
        if not msg:
            return {"status": "error", "message": "Reply text cannot be empty."}
        if str(account_role).lower() == "personal":
            return {
                "status": "unsupported",
                "code": "UNSUPPORTED_FOR_PERSONAL_ACCOUNT",
                "draft_reply": msg[:2200],
                "message": "Personal Instagram accounts cannot post live replies via API. Copied draft reply for manual posting.",
            }
        token, acct, ig_uid, err = self._auth_pro(user_id, account_id)
        if err:
            return {"status": "error", "code": "UNSUPPORTED_FOR_PERSONAL_ACCOUNT", "message": err}
        if not cid:
            return {"status": "error", "message": "comment_id is required."}
        if not confirmed:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "preview": {"account": (acct or {}).get("account_label", ""), "comment_id": cid, "reply": msg[:500]},
                "message": "Confirm sending Instagram comment reply.",
            }
        try:
            r = requests.post(
                f"{GRAPH_BASE}/{cid}/replies",
                data={"message": msg[:2200], "access_token": token},
                timeout=15,
            )
            rj = r.json() if r.content else {}
            if r.status_code != 200 or not rj.get("id"):
                return {"status": "error", "message": f"Instagram comment reply failed (HTTP {r.status_code}): {r.text[:220]}"}
            self.store.log_action(user_id, "instagram_studio", "instagram_reply_comment", "comment", cid, {"comment_id": cid}, rj, "success", verified=True)
            return {"status": "success", "id": rj["id"], "comment_id": cid}
        except Exception as e:
            return {"status": "error", "message": f"Comment reply failed: {e}"}

    # ── Instagram Studio: AI Content, Calendar, Queue & Approval Workflow ──
    def generate_studio_content(
        self,
        user_id: int,
        topic: str,
        content_kind: str = "REELS",
        account_role: str = "brand",
        tone: str = "authentic, modern, concise",
        audience: str = "creators, developers, tech users",
        cta: str = "Try Adeet AI and share your thoughts below.",
        ai_generator_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        clean_topic = str(topic or "").strip()
        if not clean_topic:
            return {"status": "error", "message": "Provide a topic or brief for Instagram content generation."}
        kind = str(content_kind or "REELS").strip().upper()
        if kind not in ("PHOTO", "IMAGE", "CAROUSEL", "REEL", "REELS", "VIDEO", "COMMENT_REPLY"):
            kind = "REELS"
        if not ai_generator_fn:
            return {
                "status": "error",
                "code": "AI_PROVIDER_UNAVAILABLE",
                "message": "No configured AI generator provided. Configure an AI provider key in Settings first.",
            }

        prompt = (
            "You are Adeet AI's Instagram Strategist. Return ONLY valid JSON with keys: "
            "`hook`, `caption`, `hashtags` (array of 8-15 lowercase tags without spaces), "
            "`image_brief`, `video_script` (array of shot objects `{scene, visual, narration, duration_sec}`), "
            "`alt_text`, and `posting_notes`.\n"
            f"Account Mode: {'Personal (My Instagram - manual post prep)' if account_role == 'personal' else 'Brand (Adeet AI Official Professional)'}\n"
            f"Format: {kind}\nTone: {tone}\nAudience: {audience}\nCTA: {cta}\nTopic: {clean_topic}\n"
            "Do NOT invent analytics numbers or claim a post was published."
        )
        ai_res = ai_generator_fn(prompt)
        if not isinstance(ai_res, dict) or ai_res.get("status") == "error" or ai_res.get("code") == "USER_API_KEY_REQUIRED":
            return {
                "status": "error",
                "code": ai_res.get("code") or "AI_GENERATION_FAILED",
                "message": (ai_res or {}).get("reply") or (ai_res or {}).get("message") or "AI generation failed.",
            }
        raw_reply = str(ai_res.get("reply") or "").strip()
        parsed: Dict[str, Any] = {}
        try:
            s_idx = raw_reply.find("{")
            e_idx = raw_reply.rfind("}")
            if s_idx != -1 and e_idx > s_idx:
                parsed = json.loads(raw_reply[s_idx : e_idx + 1])
        except Exception:
            parsed = {}
        if not isinstance(parsed, dict) or not parsed.get("caption"):
            parsed = {
                "hook": clean_topic[:100],
                "caption": raw_reply[:2200] if raw_reply else clean_topic,
                "hashtags": ["AdeetAI", "AI", "Tech"],
                "image_brief": f"Clean editorial visual showcasing {clean_topic}",
                "video_script": [],
                "alt_text": clean_topic[:200],
                "posting_notes": "Generated cleanly from configured AI provider.",
            }
        parsed["hashtags"] = [str(t).strip().lstrip("#") for t in (parsed.get("hashtags") or []) if str(t).strip()][:30]
        return {
            "status": "success",
            "provider": ai_res.get("provider", ""),
            "model": ai_res.get("model", ""),
            "account_role": account_role,
            "content_kind": kind,
            "generated": parsed,
        }

    def save_calendar_item(
        self,
        user_id: int,
        title: str,
        caption: str = "",
        hashtags: Optional[List[str]] = None,
        content_kind: str = "REELS",
        account_role: str = "brand",
        account_id: str = "",
        media_path: str = "",
        media_url: str = "",
        calendar_date: str = "",
        scheduled_for: Optional[str] = None,
        item_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        clean_title = str(title or "").strip()[:180]
        if not clean_title:
            return {"status": "error", "message": "Title is required for Instagram calendar/draft item."}
        role = "personal" if str(account_role).lower() == "personal" else "brand"
        kind = str(content_kind or "REELS").upper()
        tags = [str(t).strip().lstrip("#") for t in (hashtags or []) if str(t).strip()][:30]
        cid = str(item_id or "").strip() or f"igc_{secrets.token_hex(8)}"
        pub_status = "scheduled" if (scheduled_for and role == "brand") else "drafted"
        meta = dict(metadata or {})
        if scheduled_for and role == "personal":
            meta["personal_schedule_note"] = "Personal Instagram accounts require manual posting; saved as reminder draft only."

        with self.oauth.auth_engine._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT user_id FROM scheduled_content WHERE id = ?", (cid,))
            ex = cur.fetchone()
            if ex and str(ex["user_id"]) != str(_uid_val(user_id)):
                return {"status": "error", "message": "Forbidden: Content item belongs to another account."}
            if ex:
                cur.execute("""
                UPDATE scheduled_content
                SET account_id = ?, account_role = ?, content_kind = ?, title = ?, caption = ?, hashtags_json = ?,
                    media_path = ?, media_url = ?, calendar_date = ?, scheduled_for = ?, publish_status = ?,
                    metadata_json = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
                """, (
                    account_id, role, kind, clean_title, caption[:2200], json.dumps(tags),
                    media_path, media_url, calendar_date, scheduled_for, pub_status,
                    json.dumps(meta), cid, _uid_val(user_id),
                ))
            else:
                cur.execute("""
                INSERT INTO scheduled_content
                (id, user_id, account_id, account_role, platform, content_kind, title, caption, hashtags_json,
                 media_path, media_url, calendar_date, scheduled_for, publish_status, metadata_json)
                VALUES (?, ?, ?, ?, 'instagram', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    cid, _uid_val(user_id), account_id, role, kind, clean_title, caption[:2200], json.dumps(tags),
                    media_path, media_url, calendar_date, scheduled_for, pub_status, json.dumps(meta),
                ))
            conn.commit()
        return {"status": "success", "id": cid, "publish_status": pub_status, "account_role": role}

    def list_calendar_items(self, user_id: int, account_role: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.oauth.auth_engine._get_connection() as conn:
            cur = conn.cursor()
            if account_role:
                cur.execute(
                    "SELECT * FROM scheduled_content WHERE user_id = ? AND account_role = ? ORDER BY COALESCE(scheduled_for, calendar_date, created_at) DESC",
                    (_uid_val(user_id), str(account_role).lower()),
                )
            else:
                cur.execute(
                    "SELECT * FROM scheduled_content WHERE user_id = ? ORDER BY COALESCE(scheduled_for, calendar_date, created_at) DESC",
                    (_uid_val(user_id),),
                )
            return [
                {
                    "id": r["id"],
                    "account_id": r["account_id"],
                    "account_role": r["account_role"],
                    "platform": r["platform"],
                    "content_kind": r["content_kind"],
                    "title": r["title"],
                    "caption": r["caption"],
                    "hashtags": json.loads(r["hashtags_json"] or "[]"),
                    "media_path": r["media_path"],
                    "media_url": r["media_url"],
                    "calendar_date": r["calendar_date"],
                    "scheduled_for": r["scheduled_for"],
                    "approval_id": r["approval_id"],
                    "publish_status": r["publish_status"],
                    "external_post_id": r["external_post_id"],
                    "error_message": r["error_message"],
                    "metadata": json.loads(r["metadata_json"] or "{}"),
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
                for r in cur.fetchall()
            ]

    def delete_calendar_item(self, user_id: int, item_id: str) -> bool:
        with self.oauth.auth_engine._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM scheduled_content WHERE id = ? AND user_id = ?", (str(item_id).strip(), _uid_val(user_id)))
            conn.commit()
            return cur.rowcount > 0

    def submit_calendar_item_for_approval(self, user_id: int, item_id: str) -> Dict[str, Any]:
        items = [x for x in self.list_calendar_items(user_id) if x["id"] == str(item_id).strip()]
        if not items:
            return {"status": "error", "message": "Calendar item not found for this user."}
        item = items[0]
        if item["account_role"] == "personal":
            with self.oauth.auth_engine._get_connection() as conn:
                conn.execute("UPDATE scheduled_content SET publish_status = 'unsupported' WHERE id = ? AND user_id = ?", (item["id"], _uid_val(user_id)))
                conn.commit()
            return {
                "status": "unsupported",
                "code": "UNSUPPORTED_FOR_PERSONAL_ACCOUNT",
                "message": "Direct publishing is unsupported for Personal Instagram accounts by Meta API policy. Switch to an eligible Brand Professional account or post manually.",
            }
        full_caption = item["caption"]
        if item["hashtags"]:
            ht = " ".join("#" + t for t in item["hashtags"])
            full_caption = f"{full_caption}\n\n{ht}".strip()
        apr = self.store.enqueue_approval(
            user_id=user_id,
            action_type="instagram_publish",
            target_id=item["id"],
            title=f"Publish Instagram {item['content_kind']}: {item['title']}",
            preview={
                "account_role": item["account_role"],
                "content_kind": item["content_kind"],
                "media_url": item["media_url"],
                "caption_preview": full_caption[:400],
                "scheduled_for": item["scheduled_for"],
            },
            risk_level="high",
            requested_by="instagram_studio",
        )
        with self.oauth.auth_engine._get_connection() as conn:
            conn.execute(
                "UPDATE scheduled_content SET approval_id = ?, publish_status = 'awaiting_approval', updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (apr["id"], item["id"], _uid_val(user_id)),
            )
            conn.commit()
        return {"status": "confirmation_required", "requires_confirmation": True, "approval": apr, "item_id": item["id"]}

    def publish_calendar_item(
        self,
        user_id: int,
        item_id: str,
        confirmed: bool = False,
        account_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        items = [x for x in self.list_calendar_items(user_id) if x["id"] == str(item_id).strip()]
        if not items:
            return {"status": "error", "message": "Content item not found for this user."}
        item = items[0]
        if item["publish_status"] == "published" and item.get("external_post_id"):
            return {"status": "already_published", "id": item["external_post_id"], "message": "Already published."}
        if item["account_role"] == "personal":
            with self.oauth.auth_engine._get_connection() as conn:
                conn.execute("UPDATE scheduled_content SET publish_status = 'unsupported' WHERE id = ? AND user_id = ?", (item["id"], _uid_val(user_id)))
                conn.commit()
            self.store.log_action(user_id, "instagram_studio", "instagram_publish_post", "instagram_personal", item["id"], {"item_id": item["id"]}, {"code": "UNSUPPORTED_FOR_PERSONAL_ACCOUNT"}, "unsupported", verified=False, error_message="Meta prohibits Personal API publishing.")
            return {
                "status": "unsupported",
                "code": "UNSUPPORTED_FOR_PERSONAL_ACCOUNT",
                "message": "Personal Instagram accounts cannot publish through Meta APIs. Use Adeet AI Instagram (Professional Business/Creator) or export your draft for manual upload.",
            }
        # Verify either explicit human confirmation OR approved queue record
        apr = self.store.get_approval(user_id, item["approval_id"]) if item.get("approval_id") else None
        is_approved = confirmed or (apr and apr.get("status") == "approved")
        if not is_approved:
            return self.submit_calendar_item_for_approval(user_id, item["id"])

        full_caption = item["caption"]
        if item["hashtags"]:
            ht = " ".join("#" + t for t in item["hashtags"])
            full_caption = f"{full_caption}\n\n{ht}".strip()
        pub_res = self.publish_media(
            user_id=user_id,
            media_url=item.get("media_url", ""),
            caption=full_caption,
            media_kind=item.get("content_kind", "REELS"),
            confirmed=True,
            account_id=account_id or item.get("account_id") or None,
        )
        ok = pub_res.get("status") == "success"
        with self.oauth.auth_engine._get_connection() as conn:
            conn.execute("""
            UPDATE scheduled_content
            SET publish_status = ?, external_post_id = ?, error_message = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """, (
                "published" if ok else "failed",
                str(pub_res.get("id") or ""),
                "" if ok else str(pub_res.get("message") or ""),
                item["id"],
                _uid_val(user_id),
            ))
            conn.commit()
        self.store.log_action(
            user_id,
            "instagram_studio",
            "instagram_publish_post",
            "instagram_brand",
            item["id"],
            {"title": item["title"], "kind": item["content_kind"]},
            pub_res,
            "success" if ok else "failed",
            verified=ok,
            error_message="" if ok else str(pub_res.get("message") or ""),
        )
        return pub_res
