"""
Adeet AI — Official Reddit OAuth API Integration Engine
Respects Reddit API rate limits, subreddit rules, anti-spam rules, and explicit
user confirmation before publishing posts or submitting drafted comments.
"""

from typing import Any, Dict, Optional

import requests

from core.social_oauth import SocialOAuthManager


REDDIT_API = "https://oauth.reddit.com"
REDDIT_UA = "AdeetAI-Assistant/2.1 (by u/AdeetAI)"


class RedditEngine:
    def __init__(self, oauth_manager: SocialOAuthManager):
        self.oauth = oauth_manager

    def _auth(self, user_id: int, account_id: Optional[str] = None):
        if account_id:
            return self.oauth.get_valid_access_token(user_id, account_id)
        accts = self.oauth.list_connected_accounts(user_id, platform="reddit")
        if not accts:
            return None, None, "No Reddit account connected. Connect Reddit via official OAuth first."
        return self.oauth.get_valid_access_token(user_id, accts[0]["id"])

    def _headers(self, token: str) -> Dict[str, str]:
        return {"Authorization": f"Bearer {token}", "User-Agent": REDDIT_UA}

    @staticmethod
    def _rate_info(resp: requests.Response) -> Dict[str, str]:
        return {
            "remaining": resp.headers.get("x-ratelimit-remaining", ""),
            "reset_seconds": resp.headers.get("x-ratelimit-reset", ""),
        }

    def search(self, user_id: int, query: str, kind: str = "link", subreddit: str = "", limit: int = 15,
               account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        endpoint = f"{REDDIT_API}/r/{subreddit.strip()}/search" if subreddit and subreddit.strip() else f"{REDDIT_API}/search"
        params = {
            "q": query.strip(),
            "type": "sr" if kind == "subreddit" else "link",
            "restrict_sr": "true" if subreddit and subreddit.strip() else "false",
            "limit": max(1, min(25, int(limit))),
        }
        try:
            r = requests.get(endpoint, params=params, headers=self._headers(token), timeout=12)
            if r.status_code != 200:
                return {"status": "error", "message": f"Reddit search error (HTTP {r.status_code})", "rate_limit": self._rate_info(r)}
            children = (((r.json() or {}).get("data")) or {}).get("children") or []
            return {"status": "success", "results": [c.get("data") for c in children], "rate_limit": self._rate_info(r)}
        except Exception as e:
            return {"status": "error", "message": f"Reddit search error: {e}"}

    def get_subreddit_info(self, user_id: int, subreddit: str, account_id: Optional[str] = None) -> Dict[str, Any]:
        sub = (subreddit or "").strip().lstrip("r/").strip("/")
        if not sub:
            return {"status": "error", "message": "Subreddit name is required."}
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        try:
            about_r = requests.get(f"{REDDIT_API}/r/{sub}/about", headers=self._headers(token), timeout=10)
            rules_r = requests.get(f"{REDDIT_API}/r/{sub}/about/rules", headers=self._headers(token), timeout=10)
            if about_r.status_code != 200:
                return {"status": "error", "message": f"Subreddit lookup failed (HTTP {about_r.status_code})"}
            about_data = (about_r.json() or {}).get("data") or {}
            rules_data = ((rules_r.json() or {}).get("rules") or []) if rules_r.status_code == 200 else []
            return {"status": "success", "subreddit": about_data, "rules": rules_data}
        except Exception as e:
            return {"status": "error", "message": f"Subreddit info error: {e}"}

    def read_post_and_comments(self, user_id: int, subreddit: str, post_id: str, account_id: Optional[str] = None) -> Dict[str, Any]:
        sub = (subreddit or "").strip().lstrip("r/").strip("/")
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        try:
            r = requests.get(f"{REDDIT_API}/r/{sub}/comments/{post_id}", params={"limit": 30}, headers=self._headers(token), timeout=12)
            if r.status_code != 200:
                return {"status": "error", "message": f"Failed to load post (HTTP {r.status_code})"}
            arr = r.json() if isinstance(r.json(), list) else []
            post_data = (((arr[0].get("data") or {}).get("children") or [{}])[0].get("data") or {}) if len(arr) > 0 else {}
            comments = [c.get("data") for c in ((arr[1].get("data") or {}).get("children") or []) if c.get("kind") == "t1"] if len(arr) > 1 else []
            return {"status": "success", "post": post_data, "comments": comments}
        except Exception as e:
            return {"status": "error", "message": f"Reddit thread error: {e}"}

    def submit_post(
        self,
        user_id: int,
        subreddit: str,
        title: str,
        kind: str = "self",
        text: str = "",
        url: str = "",
        confirmed: bool = False,
        account_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        sub = (subreddit or "").strip().lstrip("r/").strip("/")
        if not sub or not title or not title.strip():
            return {"status": "error", "message": "Subreddit and post title are required."}
        post_kind = kind if kind in ("self", "link", "image") else "self"
        if post_kind in ("link", "image") and not (url or "").startswith(("http://", "https://")):
            return {"status": "error", "message": f"A valid http(s) URL is required for {post_kind} posts."}

        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}

        preview = {
            "account": (acct or {}).get("account_label", ""),
            "subreddit": f"r/{sub}",
            "kind": post_kind,
            "title": title.strip()[:300],
            "body_preview": (text or url or "")[:500],
            "policy_notice": "Verify your post complies with subreddit rules and Reddit's anti-spam guidelines before publishing.",
        }
        if not confirmed:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "preview": preview,
                "message": f"Confirm submitting this Reddit post to r/{sub}.",
            }

        form = {"api_type": "json", "sr": sub, "title": title.strip()[:300], "kind": post_kind}
        if post_kind == "self":
            form["text"] = text or ""
        else:
            form["url"] = url
        try:
            r = requests.post(f"{REDDIT_API}/api/submit", data=form, headers=self._headers(token), timeout=15)
            rj = r.json() if r.content else {}
            api_errs = ((rj.get("json") or {}).get("errors")) or []
            if r.status_code != 200 or api_errs:
                return {"status": "error", "message": f"Reddit submit rejected: {api_errs or r.text[:220]}", "rate_limit": self._rate_info(r)}
            pdata = (rj.get("json") or {}).get("data") or {}
            return {"status": "success", "id": pdata.get("id"), "name": pdata.get("name"), "url": pdata.get("url"), "rate_limit": self._rate_info(r)}
        except Exception as e:
            return {"status": "error", "message": f"Reddit submit error: {e}"}

    def submit_comment(
        self,
        user_id: int,
        thing_id: str,
        text: str,
        confirmed: bool = False,
        account_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not thing_id or not (text or "").strip():
            return {"status": "error", "message": "Target fullname (thing_id) and comment text are required."}
        token, acct, err = self._auth(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        if not confirmed:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "preview": {"account": (acct or {}).get("account_label", ""), "parent_id": thing_id, "comment_preview": text.strip()[:500]},
                "message": "Confirm submitting this drafted Reddit comment.",
            }
        try:
            r = requests.post(
                f"{REDDIT_API}/api/comment",
                data={"api_type": "json", "thing_id": thing_id, "text": text.strip()},
                headers=self._headers(token),
                timeout=12,
            )
            rj = r.json() if r.content else {}
            api_errs = ((rj.get("json") or {}).get("errors")) or []
            if r.status_code != 200 or api_errs:
                return {"status": "error", "message": f"Reddit comment failed: {api_errs or r.text[:200]}"}
            return {"status": "success", "data": (rj.get("json") or {}).get("data")}
        except Exception as e:
            return {"status": "error", "message": f"Reddit comment error: {e}"}
