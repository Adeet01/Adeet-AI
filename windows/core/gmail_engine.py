"""
Adeet AI — Official Gmail Integration Engine
Uses connected Google OAuth accounts from SocialOAuthManager (multi-account).
Supports Inbox, Sent, Drafts, Search, Reading, Thread Summarization,
Reply/Forward draft preparation, Attachments, and Explicit-Confirmation Sending.
"""

import base64
import email.encoders
import mimetypes
import os
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict, List, Optional

import requests

from core.social_oauth import SocialOAuthManager


GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


def _b64url_decode(data: str) -> str:
    if not data:
        return ""
    pad = "=" * ((4 - len(data) % 4) % 4)
    try:
        return base64.urlsafe_b64decode((data + pad).encode("ascii")).decode("utf-8", errors="replace")
    except Exception:
        return ""


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _extract_headers_map(headers_list: List[Dict[str, Any]]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for h in headers_list or []:
        name = (h.get("name") or "").strip().lower()
        if name:
            out[name] = (h.get("value") or "").strip()
    return out


def _extract_body_and_attachments(payload: Dict[str, Any]) -> Dict[str, Any]:
    text_plain = []
    text_html = []
    attachments = []

    def walk(part: Dict[str, Any]):
        if not part:
            return
        mime = (part.get("mimeType") or "").lower()
        filename = (part.get("filename") or "").strip()
        body = part.get("body") or {}
        if filename:
            attachments.append({
                "filename": filename,
                "mime_type": mime,
                "size": body.get("size", 0),
                "attachment_id": body.get("attachmentId", ""),
            })
        elif mime == "text/plain" and body.get("data"):
            text_plain.append(_b64url_decode(body["data"]))
        elif mime == "text/html" and body.get("data"):
            text_html.append(_b64url_decode(body["data"]))
        for child in part.get("parts") or []:
            walk(child)

    walk(payload)
    return {
        "text": "\n".join(text_plain).strip(),
        "html": "\n".join(text_html).strip(),
        "attachments": attachments,
    }


class GmailEngine:
    def __init__(self, oauth_manager: SocialOAuthManager):
        self.oauth = oauth_manager

    def _auth_token(self, user_id: int, account_id: Optional[str] = None):
        if account_id:
            return self.oauth.get_valid_access_token(user_id, account_id)
        accounts = self.oauth.list_connected_accounts(user_id, platform="gmail")
        if not accounts:
            return None, None, "No Gmail account connected. Connect Gmail in Social Connections first."
        return self.oauth.get_valid_access_token(user_id, accounts[0]["id"])

    def list_messages(
        self,
        user_id: int,
        account_id: Optional[str] = None,
        folder: str = "INBOX",
        query: str = "",
        max_results: int = 20,
    ) -> Dict[str, Any]:
        token, acct, err = self._auth_token(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}

        params: Dict[str, Any] = {"maxResults": max(1, min(50, int(max_results)))}
        folder_up = (folder or "INBOX").strip().upper()
        if folder_up in ("INBOX", "SENT", "DRAFT", "STARRED", "SPAM", "TRASH"):
            params["labelIds"] = folder_up
        if query and query.strip():
            params["q"] = query.strip()

        try:
            r = requests.get(
                f"{GMAIL_API_BASE}/messages",
                params=params,
                headers={"Authorization": f"Bearer {token}"},
                timeout=12,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"Gmail API error (HTTP {r.status_code}): {r.text[:200]}"}
            refs = (r.json() or {}).get("messages") or []
            items: List[Dict[str, Any]] = []
            for mref in refs[:20]:
                mid = mref.get("id")
                mr = requests.get(
                    f"{GMAIL_API_BASE}/messages/{mid}",
                    params={"format": "metadata", "metadataHeaders": ["Subject", "From", "To", "Date"]},
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=8,
                )
                if mr.status_code == 200:
                    md = mr.json() or {}
                    hdr = _extract_headers_map((md.get("payload") or {}).get("headers") or [])
                    items.append({
                        "id": md.get("id"),
                        "thread_id": md.get("threadId"),
                        "subject": hdr.get("subject", "(No Subject)"),
                        "from": hdr.get("from", ""),
                        "to": hdr.get("to", ""),
                        "date": hdr.get("date", ""),
                        "snippet": md.get("snippet", ""),
                        "label_ids": md.get("labelIds") or [],
                        "unread": "UNREAD" in (md.get("labelIds") or []),
                    })
            return {"status": "success", "account": acct, "folder": folder_up, "messages": items}
        except Exception as e:
            return {"status": "error", "message": f"Failed to list Gmail messages: {e}"}

    def read_message(self, user_id: int, message_id: str, account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, err = self._auth_token(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        try:
            r = requests.get(
                f"{GMAIL_API_BASE}/messages/{message_id}",
                params={"format": "full"},
                headers={"Authorization": f"Bearer {token}"},
                timeout=12,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"Gmail API error (HTTP {r.status_code})"}
            md = r.json() or {}
            payload = md.get("payload") or {}
            hdr = _extract_headers_map(payload.get("headers") or [])
            parsed = _extract_body_and_attachments(payload)
            return {
                "status": "success",
                "account": acct,
                "message": {
                    "id": md.get("id"),
                    "thread_id": md.get("threadId"),
                    "subject": hdr.get("subject", "(No Subject)"),
                    "from": hdr.get("from", ""),
                    "to": hdr.get("to", ""),
                    "cc": hdr.get("cc", ""),
                    "date": hdr.get("date", ""),
                    "message_id_header": hdr.get("message-id", ""),
                    "snippet": md.get("snippet", ""),
                    "body_text": parsed["text"],
                    "body_html": parsed["html"],
                    "attachments": parsed["attachments"],
                    "label_ids": md.get("labelIds") or [],
                },
            }
        except Exception as e:
            return {"status": "error", "message": f"Failed to read Gmail message: {e}"}

    def summarize_conversation(self, user_id: int, thread_id: Optional[str] = None, message_id: Optional[str] = None,
                               account_id: Optional[str] = None, ai_engine: Any = None) -> Dict[str, Any]:
        token, acct, err = self._auth_token(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        try:
            if not thread_id and message_id:
                one = self.read_message(user_id, message_id, account_id=acct["id"])
                if one.get("status") != "success":
                    return one
                thread_id = one["message"].get("thread_id")
            if not thread_id:
                return {"status": "error", "message": "thread_id or message_id is required."}

            r = requests.get(
                f"{GMAIL_API_BASE}/threads/{thread_id}",
                params={"format": "full"},
                headers={"Authorization": f"Bearer {token}"},
                timeout=14,
            )
            if r.status_code != 200:
                return {"status": "error", "message": f"Unable to fetch Gmail thread (HTTP {r.status_code})"}
            msgs = (r.json() or {}).get("messages") or []
            digest_parts = []
            for idx, m in enumerate(msgs[:12], 1):
                pl = m.get("payload") or {}
                hdr = _extract_headers_map(pl.get("headers") or [])
                parsed = _extract_body_and_attachments(pl)
                snippet = (parsed["text"] or m.get("snippet") or "")[:900]
                digest_parts.append(f"[{idx}] From: {hdr.get('from','?')} | Date: {hdr.get('date','?')} | Subject: {hdr.get('subject','')}\n{snippet}")
            joined = "\n\n".join(digest_parts)
            summary_text = ""
            if ai_engine is not None:
                prompt = f"Summarize this email thread concisely into bullet points with key decisions, senders, and action items:\n\n{joined[:7000]}"
                res = ai_engine.generate_response(prompt, mode="normal")
                summary_text = (res or {}).get("reply") or ""
            if not summary_text:
                summary_text = f"Thread ({len(msgs)} messages):\n" + "\n".join(f"- {p.splitlines()[0]}" for p in digest_parts)
            return {"status": "success", "thread_id": thread_id, "message_count": len(msgs), "summary": summary_text}
        except Exception as e:
            return {"status": "error", "message": f"Thread summary failed: {e}"}

    def _build_mime_raw(self, to: str, subject: str, body: str, cc: str = "", bcc: str = "",
                        in_reply_to: str = "", attachment_paths: Optional[List[str]] = None) -> str:
        if attachment_paths:
            msg = MIMEMultipart()
            msg.attach(MIMEText(body or "", "plain", "utf-8"))
            for path in attachment_paths:
                if path and os.path.isfile(path):
                    ctype, _ = mimetypes.guess_type(path)
                    maintype, subtype = (ctype.split("/", 1) if ctype else ("application", "octet-stream"))
                    with open(path, "rb") as f:
                        part = MIMEBase(maintype, subtype)
                        part.set_payload(f.read())
                    email.encoders.encode_base64(part)
                    part.add_header("Content-Disposition", "attachment", filename=os.path.basename(path))
                    msg.attach(part)
        else:
            msg = MIMEText(body or "", "plain", "utf-8")

        msg["To"] = to.strip()
        msg["Subject"] = (subject or "").strip()
        if cc and cc.strip():
            msg["Cc"] = cc.strip()
        if bcc and bcc.strip():
            msg["Bcc"] = bcc.strip()
        if in_reply_to and in_reply_to.strip():
            msg["In-Reply-To"] = in_reply_to.strip()
            msg["References"] = in_reply_to.strip()
        return _b64url_encode(msg.as_bytes())

    def list_drafts(self, user_id: int, account_id: Optional[str] = None) -> Dict[str, Any]:
        token, acct, err = self._auth_token(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        try:
            r = requests.get(f"{GMAIL_API_BASE}/drafts", params={"maxResults": 20}, headers={"Authorization": f"Bearer {token}"}, timeout=12)
            if r.status_code != 200:
                return {"status": "error", "message": f"Gmail drafts API error (HTTP {r.status_code})"}
            drafts = []
            for dref in ((r.json() or {}).get("drafts") or [])[:15]:
                did = dref.get("id")
                dr = requests.get(f"{GMAIL_API_BASE}/drafts/{did}", headers={"Authorization": f"Bearer {token}"}, timeout=8)
                if dr.status_code == 200:
                    dd = dr.json() or {}
                    msg = dd.get("message") or {}
                    hdr = _extract_headers_map((msg.get("payload") or {}).get("headers") or [])
                    drafts.append({
                        "draft_id": dd.get("id"),
                        "message_id": msg.get("id"),
                        "to": hdr.get("to", ""),
                        "subject": hdr.get("subject", "(Draft)"),
                        "snippet": msg.get("snippet", ""),
                    })
            return {"status": "success", "account": acct, "drafts": drafts}
        except Exception as e:
            return {"status": "error", "message": f"Failed to fetch drafts: {e}"}

    def save_draft(
        self,
        user_id: int,
        to: str,
        subject: str,
        body: str,
        account_id: Optional[str] = None,
        cc: str = "",
        thread_id: Optional[str] = None,
        in_reply_to: str = "",
        attachment_paths: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        token, acct, err = self._auth_token(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}
        raw = self._build_mime_raw(to, subject, body, cc=cc, in_reply_to=in_reply_to, attachment_paths=attachment_paths)
        payload: Dict[str, Any] = {"message": {"raw": raw}}
        if thread_id:
            payload["message"]["threadId"] = thread_id
        try:
            r = requests.post(
                f"{GMAIL_API_BASE}/drafts",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
                timeout=15,
            )
            if r.status_code not in (200, 201):
                return {"status": "error", "message": f"Failed to save Gmail draft (HTTP {r.status_code}): {r.text[:200]}"}
            d = r.json() or {}
            return {"status": "success", "draft_id": d.get("id"), "account": acct, "message": "Draft saved in Gmail."}
        except Exception as e:
            return {"status": "error", "message": f"Draft save failed: {e}"}

    def send_message(
        self,
        user_id: int,
        to: str,
        subject: str,
        body: str,
        confirmed: bool = False,
        account_id: Optional[str] = None,
        cc: str = "",
        bcc: str = "",
        thread_id: Optional[str] = None,
        in_reply_to: str = "",
        attachment_paths: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        if not to or "@" not in to:
            return {"status": "error", "message": "Valid recipient email address is required."}
        token, acct, err = self._auth_token(user_id, account_id)
        if err or not token:
            return {"status": "error", "message": err}

        preview = {
            "from_account": (acct or {}).get("account_label", ""),
            "to": to.strip(),
            "cc": cc.strip(),
            "subject": (subject or "").strip(),
            "body_preview": (body or "")[:500],
            "attachments": [os.path.basename(p) for p in (attachment_paths or []) if p],
        }
        if not confirmed:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "preview": preview,
                "message": "Explicit user confirmation is required before sending email.",
            }

        raw = self._build_mime_raw(to, subject, body, cc=cc, bcc=bcc, in_reply_to=in_reply_to, attachment_paths=attachment_paths)
        payload: Dict[str, Any] = {"raw": raw}
        if thread_id:
            payload["threadId"] = thread_id
        try:
            r = requests.post(
                f"{GMAIL_API_BASE}/messages/send",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
                timeout=18,
            )
            if r.status_code not in (200, 201):
                return {"status": "error", "message": f"Gmail send rejected (HTTP {r.status_code}): {r.text[:220]}"}
            d = r.json() or {}
            return {"status": "success", "id": d.get("id"), "thread_id": d.get("threadId"), "account": acct, "message": "Email sent via Gmail."}
        except Exception as e:
            return {"status": "error", "message": f"Email send failed: {e}"}
