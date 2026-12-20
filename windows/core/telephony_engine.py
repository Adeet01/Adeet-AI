"""
Cloud Telephony Call Answering Engine for Adeet AI.
Supports conditional SIM call forwarding -> Twilio / Telnyx / Vonage voice webhooks,
disclosure & consent gating, Groq->Gemini conversational replies, follow-up extraction,
caller privacy controls, and carrier setup instructions.
"""

import json
import os
import re
import sqlite3
import threading
import time
import urllib.parse
import xml.sax.saxutils as xml_escape
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


JIO_FORWARDING_GUIDE = {
    "carrier": "Reliance Jio (India)",
    "carrier_note": "Standard Jio VoLTE/5G SIM forwarding uses *40x / *413 USSD codes (plus MyJio App -> Profile -> Mobile Settings -> Service Settings -> Call Forwarding).",
    "activation": [
        {"condition": "When Unanswered (No Answer)", "code": "*403*<10-digit virtual number>", "deactivation": "*404"},
        {"condition": "When Busy", "code": "*405*<10-digit virtual number>", "deactivation": "*406"},
        {"condition": "When Not Reachable / Switched Off", "code": "*409*<10-digit virtual number>", "deactivation": "*410"},
        {"condition": "All Calls (Unconditional)", "code": "*401*<10-digit virtual number>", "deactivation": "*402"},
    ],
    "deactivate_all": "*413",
    "requirements_and_costs": [
        "1. Paid Cloud Telephony Account: Twilio (recommended), Telnyx, or Vonage account with billing enabled (trial credits cannot forward arbitrary external callers reliably or play custom caller disclosures without trial banners).",
        "2. Virtual Voice Phone Number: ~US $1.15–$5/month depending on country availability (Indian local/toll-free DID or US/UK voice number; regulatory KYC applies for Indian +91 DIDs on Twilio/Telnyx).",
        "3. Public HTTPS Webhook URL: Your Adeet backend must be reachable over HTTPS (e.g., reverse proxy / ngrok / cloud host) at /api/telephony/twilio/voice (or /telnyx/voice, /vonage/answer).",
        "4. Per-Minute Voice, STT & TTS Charges: Cloud inbound voice + speech recognition typically costs ~US $0.013–$0.035/min on Twilio/Telnyx/Vonage, plus any carrier domestic call-forwarding minute charges on your Jio plan.",
        "5. AI API Usage: Groq / Gemini API usage according to your configured API tier."
    ],
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _mask_number(num: str, mask_numbers: bool = False) -> str:
    raw = str(num or "").strip()
    if not raw or raw.lower() in ("unknown", "private", "anonymous"):
        return "Unknown Caller"
    if not mask_numbers:
        return raw
    digits = re.sub(r"\D", "", raw)
    if len(digits) <= 4:
        return "****"
    return f"{raw[:3]}****{digits[-4:]}"


class TelephonyEngine:
    """Manages cloud telephony configuration, call turns, consent, logs, and follow-ups."""

    def __init__(self, db_path: str, ai_engine: Any = None, config_loader=None):
        self.db_path = db_path
        self.ai_engine = ai_engine
        self.config_loader = config_loader
        self._lock = threading.RLock()
        self._active_turns: Dict[str, List[Dict[str, str]]] = {}
        self._active_consent: Dict[str, bool] = {}
        self._pending_notifications: List[Dict[str, Any]] = []
        self._init_tables()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=15)
        con.row_factory = sqlite3.Row
        return con

    def _init_tables(self) -> None:
        with self._lock:
            with self._connect() as con:
                con.execute(
                    """
                    CREATE TABLE IF NOT EXISTS telephony_settings (
                        id INTEGER PRIMARY KEY CHECK (id = 1),
                        enabled INTEGER NOT NULL DEFAULT 0,
                        provider TEXT NOT NULL DEFAULT 'twilio',
                        virtual_number TEXT NOT NULL DEFAULT '',
                        account_sid TEXT NOT NULL DEFAULT '',
                        auth_token_set INTEGER NOT NULL DEFAULT 0,
                        webhook_base_url TEXT NOT NULL DEFAULT '',
                        greeting TEXT NOT NULL DEFAULT 'Hi, this is Adeet''s assistant. An AI assistant is handling this call and may take a message or help right away. How can I help?',
                        language TEXT NOT NULL DEFAULT 'auto',
                        voice_name TEXT NOT NULL DEFAULT 'Polly.Aditi',
                        allow_recording_transcripts INTEGER NOT NULL DEFAULT 1,
                        require_caller_consent INTEGER NOT NULL DEFAULT 1,
                        mask_caller_numbers INTEGER NOT NULL DEFAULT 0,
                        silence_timeout_sec INTEGER NOT NULL DEFAULT 5,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                con.execute(
                    """
                    CREATE TABLE IF NOT EXISTS phone_calls (
                        call_sid TEXT PRIMARY KEY,
                        provider TEXT NOT NULL DEFAULT 'twilio',
                        caller_number TEXT NOT NULL DEFAULT '',
                        caller_display TEXT NOT NULL DEFAULT '',
                        started_at TEXT NOT NULL,
                        ended_at TEXT NOT NULL DEFAULT '',
                        duration_sec INTEGER NOT NULL DEFAULT 0,
                        status TEXT NOT NULL DEFAULT 'in_progress',
                        language TEXT NOT NULL DEFAULT 'auto',
                        consent_obtained INTEGER NOT NULL DEFAULT 0,
                        storage_disabled INTEGER NOT NULL DEFAULT 0,
                        transcript_json TEXT NOT NULL DEFAULT '[]',
                        summary TEXT NOT NULL DEFAULT '',
                        followups_json TEXT NOT NULL DEFAULT '[]'
                    )
                    """
                )
                con.execute(
                    """
                    CREATE TABLE IF NOT EXISTS call_followups (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        call_sid TEXT NOT NULL,
                        task_text TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'open',
                        created_at TEXT NOT NULL
                    )
                    """
                )
                row = con.execute("SELECT id FROM telephony_settings WHERE id = 1").fetchone()
                if not row:
                    con.execute(
                        "INSERT INTO telephony_settings (id, updated_at) VALUES (1, ?)",
                        (_now_iso(),),
                    )
                con.commit()

    def get_settings(self) -> Dict[str, Any]:
        with self._lock:
            with self._connect() as con:
                row = con.execute("SELECT * FROM telephony_settings WHERE id = 1").fetchone()
                data = dict(row) if row else {}
            cfg = self.config_loader() if callable(self.config_loader) else {}
            tel_cfg = (cfg or {}).get("telephony", {}) if isinstance(cfg, dict) else {}
            has_token = bool(
                (tel_cfg.get("auth_token") or "").strip()
                or os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
                or os.environ.get("TELNYX_API_KEY", "").strip()
                or os.environ.get("VONAGE_API_SECRET", "").strip()
                or data.get("auth_token_set")
            )
            data["enabled"] = bool(data.get("enabled"))
            data["allow_recording_transcripts"] = bool(data.get("allow_recording_transcripts", 1))
            data["require_caller_consent"] = bool(data.get("require_caller_consent", 1))
            data["mask_caller_numbers"] = bool(data.get("mask_caller_numbers", 0))
            data["has_auth_secret"] = has_token
            data["guide"] = JIO_FORWARDING_GUIDE
            data["ready_for_live_calls"] = bool(
                data["enabled"]
                and (data.get("virtual_number") or "").strip()
                and (data.get("webhook_base_url") or "").strip().startswith("https://")
                and has_token
            )
            return data

    def update_settings(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        cur = self.get_settings()
        provider = str(payload.get("provider", cur.get("provider", "twilio")) or "twilio").strip().lower()
        if provider not in ("twilio", "telnyx", "vonage"):
            provider = "twilio"
        enabled = 1 if payload.get("enabled", cur.get("enabled", False)) else 0
        virtual_number = str(payload.get("virtual_number", cur.get("virtual_number", "")) or "").strip()[:32]
        account_sid = str(payload.get("account_sid", cur.get("account_sid", "")) or "").strip()[:80]
        webhook_base_url = str(payload.get("webhook_base_url", cur.get("webhook_base_url", "")) or "").strip().rstrip("/")[:200]
        greeting = str(payload.get("greeting", cur.get("greeting", "")) or "").strip()[:450]
        if not greeting:
            greeting = "Hi, this is Adeet's assistant. I'm an AI assistant helping answer Adeet's call. How can I help?"
        language = str(payload.get("language", cur.get("language", "auto")) or "auto").strip().lower()
        if language not in ("auto", "en", "hi", "hinglish"):
            language = "auto"
        voice_name = str(payload.get("voice_name", cur.get("voice_name", "Polly.Aditi")) or "Polly.Aditi").strip()[:64]
        allow_rec = 1 if payload.get("allow_recording_transcripts", cur.get("allow_recording_transcripts", True)) else 0
        req_consent = 1 if payload.get("require_caller_consent", cur.get("require_caller_consent", True)) else 0
        mask_nums = 1 if payload.get("mask_caller_numbers", cur.get("mask_caller_numbers", False)) else 0
        try:
            silence_timeout = max(3, min(15, int(payload.get("silence_timeout_sec", cur.get("silence_timeout_sec", 5)))))
        except Exception:
            silence_timeout = 5
        auth_token_set = 1 if (cur.get("has_auth_secret") or bool((payload.get("auth_secret") or "").strip())) else 0

        with self._lock:
            with self._connect() as con:
                con.execute(
                    """
                    UPDATE telephony_settings
                    SET enabled=?, provider=?, virtual_number=?, account_sid=?, auth_token_set=?,
                        webhook_base_url=?, greeting=?, language=?, voice_name=?,
                        allow_recording_transcripts=?, require_caller_consent=?, mask_caller_numbers=?,
                        silence_timeout_sec=?, updated_at=?
                    WHERE id = 1
                    """,
                    (
                        enabled, provider, virtual_number, account_sid, auth_token_set,
                        webhook_base_url, greeting, language, voice_name,
                        allow_rec, req_consent, mask_nums, silence_timeout, _now_iso(),
                    ),
                )
                con.commit()
        return self.get_settings()

    def _speech_lang_code(self, lang: str) -> str:
        if lang == "hi":
            return "hi-IN"
        return "en-IN"

    def _xml_escape(self, text: str) -> str:
        return xml_escape.escape(str(text or "").strip())

    def build_twilio_entry_twiml(self, call_sid: str, caller: str) -> str:
        cfg = self.get_settings()
        base = (cfg.get("webhook_base_url") or "").rstrip("/")
        turn_action = f"{base}/api/telephony/twilio/turn" if base else "/api/telephony/twilio/turn"
        voice = self._xml_escape(cfg.get("voice_name") or "Polly.Aditi")
        lang_attr = self._speech_lang_code(cfg.get("language", "auto"))
        timeout = int(cfg.get("silence_timeout_sec", 5))

        with self._lock:
            self._active_turns[call_sid] = []
            masked = _mask_number(caller, bool(cfg.get("mask_caller_numbers")))
            storage_disabled = 0 if cfg.get("allow_recording_transcripts") else 1
            consent_ok = 0 if cfg.get("require_caller_consent") else 1
            self._active_consent[call_sid] = bool(consent_ok)
            with self._connect() as con:
                con.execute(
                    """
                    INSERT OR REPLACE INTO phone_calls
                    (call_sid, provider, caller_number, caller_display, started_at, status, language, consent_obtained, storage_disabled)
                    VALUES (?, 'twilio', ?, ?, ?, 'in_progress', ?, ?, ?)
                    """,
                    (
                        call_sid,
                        masked if storage_disabled or cfg.get("mask_caller_numbers") else str(caller or ""),
                        masked,
                        _now_iso(),
                        cfg.get("language", "auto"),
                        consent_ok,
                        storage_disabled,
                    ),
                )
                con.commit()

        disclosure = str(cfg.get("greeting") or "Hi, this is Adeet's assistant. How can I help?").strip()
        if cfg.get("allow_recording_transcripts") and cfg.get("require_caller_consent"):
            disclosure += " Note: this call may be transcribed for Adeet unless you ask me not to store a transcript."
        if "ai assistant" not in disclosure.lower():
            disclosure = "Hi, this is Adeet's AI assistant. " + disclosure

        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            f'<Gather input="speech" language="{lang_attr}" speechTimeout="auto" timeout="{timeout}" bargeIn="true" action="{self._xml_escape(turn_action)}" method="POST">'
            f'<Say voice="{voice}" language="{lang_attr}">{self._xml_escape(disclosure)}</Say>'
            "</Gather>"
            f'<Say voice="{voice}" language="{lang_attr}">I did not catch anything. Goodbye.</Say>'
            "<Hangup/>"
            "</Response>"
        )

    def handle_twilio_turn(self, call_sid: str, caller: str, speech_text: str) -> str:
        cfg = self.get_settings()
        base = (cfg.get("webhook_base_url") or "").rstrip("/")
        turn_action = f"{base}/api/telephony/twilio/turn" if base else "/api/telephony/twilio/turn"
        voice = self._xml_escape(cfg.get("voice_name") or "Polly.Aditi")
        lang_pref = cfg.get("language", "auto")
        lang_attr = self._speech_lang_code(lang_pref)
        timeout = int(cfg.get("silence_timeout_sec", 5))

        utterance = str(speech_text or "").strip()
        if not utterance:
            return (
                '<?xml version="1.0" encoding="UTF-8"?>'
                "<Response>"
                f'<Gather input="speech" language="{lang_attr}" speechTimeout="auto" timeout="{timeout}" bargeIn="true" action="{self._xml_escape(turn_action)}" method="POST">'
                f'<Say voice="{voice}" language="{lang_attr}">Are you still there? Please go ahead.</Say>'
                "</Gather>"
                "<Hangup/>"
                "</Response>"
            )

        low = utterance.lower()
        opt_out = any(k in low for k in ["don't record", "do not record", "no recording", "don't store", "do not store", "privacy", "mat record"])
        should_hangup = any(k in low for k in ["goodbye", "bye", "hang up", "cut the call", "bas itna hi", "alvida", "thank you bye"])

        turns = self._active_turns.setdefault(call_sid, [])
        turns.append({"speaker": "Caller", "text": utterance})

        # Reply via Groq-first -> Gemini AI Engine
        ai_reply = self._generate_phone_reply(utterance, turns, lang_pref, opt_out=opt_out)
        turns.append({"speaker": "Adeet AI", "text": ai_reply})

        with self._lock:
            store_ok = bool(cfg.get("allow_recording_transcripts")) and (not opt_out)
            with self._connect() as con:
                con.execute(
                    """
                    UPDATE phone_calls
                    SET storage_disabled = CASE WHEN ? = 0 THEN 1 ELSE storage_disabled END,
                        consent_obtained = CASE WHEN ? = 0 THEN 0 ELSE 1 END,
                        transcript_json = CASE WHEN ? = 1 THEN ? ELSE '[]' END
                    WHERE call_sid = ?
                    """,
                    (
                        1 if store_ok else 0,
                        1 if store_ok else 0,
                        1 if store_ok else 0,
                        json.dumps(turns if store_ok else []),
                        call_sid,
                    ),
                )
                con.commit()

        if should_hangup:
            self.finalize_call(call_sid, duration_sec=max(10, len(turns) * 8))
            return (
                '<?xml version="1.0" encoding="UTF-8"?>'
                "<Response>"
                f'<Say voice="{voice}" language="{lang_attr}">{self._xml_escape(ai_reply)}</Say>'
                "<Hangup/>"
                "</Response>"
            )

        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            f'<Gather input="speech" language="{lang_attr}" speechTimeout="auto" timeout="{timeout}" bargeIn="true" action="{self._xml_escape(turn_action)}" method="POST">'
            f'<Say voice="{voice}" language="{lang_attr}">{self._xml_escape(ai_reply)}</Say>'
            "</Gather>"
            f'<Say voice="{voice}" language="{lang_attr}">Thanks for calling. Goodbye.</Say>'
            "<Hangup/>"
            "</Response>"
        )

    def _generate_phone_reply(self, utterance: str, turns: List[Dict[str, str]], lang_pref: str, opt_out: bool = False) -> str:
        if opt_out:
            return "Understood. I have disabled transcript and recording storage for this call. How can I still help you pass a message to Adeet?"
        if self.ai_engine is None:
            return "Thanks for calling Adeet. I am currently running in local configuration mode; please leave your message and I will notify Adeet."
        history = []
        for t in turns[:-1][-8:]:
            history.append({
                "role": "user" if t["speaker"] == "Caller" else "assistant",
                "content": t["text"],
            })
        lang_hint = {
            "hi": "Reply naturally in concise spoken Hindi (1-2 sentences).",
            "en": "Reply naturally in concise spoken English (1-2 sentences).",
            "hinglish": "Reply naturally in concise spoken Hinglish (1-2 sentences).",
        }.get(lang_pref, "Match the caller's language (English, Hindi, or Hinglish) in 1-2 short spoken sentences.")
        prompt = (
            "[LIVE PHONE CALL TURN — Speak cleanly without Markdown, links, emojis, or bullet lists. "
            "Confirm if caller wants Adeet to follow up/call back.] "
            f"{lang_hint}\nCaller said: {utterance}"
        )
        try:
            res = self.ai_engine.generate_response(prompt, history=history, mode="normal", web_search_enabled=False)
            raw = (res.get("reply") or "").strip()
            clean = re.sub(r"[*_`#>\[\]]+", "", raw).replace("\n", " ").strip()
            return clean[:420] or "Got it. I will let Adeet know right away."
        except Exception:
            return "I heard you clearly and will make sure Adeet receives your message."

    def finalize_call(self, call_sid: str, duration_sec: int = 0) -> Dict[str, Any]:
        cfg = self.get_settings()
        with self._lock:
            turns = self._active_turns.pop(call_sid, None)
            with self._connect() as con:
                row = con.execute("SELECT * FROM phone_calls WHERE call_sid = ?", (call_sid,)).fetchone()
                if not row:
                    return {}
                row_d = dict(row)
                if turns is None:
                    try:
                        turns = json.loads(row_d.get("transcript_json") or "[]")
                    except Exception:
                        turns = []
                storage_disabled = bool(row_d.get("storage_disabled")) or not bool(cfg.get("allow_recording_transcripts"))
                caller_disp = row_d.get("caller_display") or _mask_number(row_d.get("caller_number", ""), bool(cfg.get("mask_caller_numbers")))

                summary = "Call handled; transcript storage disabled by privacy setting."
                followups: List[str] = []
                if turns and not storage_disabled:
                    caller_lines = [t["text"] for t in turns if t.get("speaker") == "Caller"]
                    summary = f"Caller ({caller_disp}) discussed: " + (" | ".join(caller_lines)[:260] or "General inquiry.")
                    for line in caller_lines:
                        low = line.lower()
                        if any(k in low for k in ["call back", "call me back", "callback", "remind", "send", "schedule", "follow up", "meet", "bata dena", "bol dena"]) or re.search(r"call\b.{0,12}\bback", low):
                            followups.append(line.strip()[:180])
                    if self.ai_engine is not None and caller_lines:
                        try:
                            conv_txt = "\n".join(f"{t['speaker']}: {t['text']}" for t in turns[-10:])
                            sres = self.ai_engine.generate_response(
                                "Summarize this handled phone call in 1-2 plain sentences and list any follow-up action items.\n\n" + conv_txt,
                                mode="normal",
                                web_search_enabled=False,
                            )
                            sreply = (sres.get("reply") or "").strip()
                            if sreply:
                                summary = sreply[:400]
                        except Exception:
                            pass

                dur = max(int(duration_sec or 0), int(row_d.get("duration_sec") or 0))
                con.execute(
                    """
                    UPDATE phone_calls
                    SET ended_at = ?, duration_sec = ?, status = 'completed',
                        transcript_json = ?, summary = ?, followups_json = ?
                    WHERE call_sid = ?
                    """,
                    (
                        _now_iso(),
                        dur,
                        "[]" if storage_disabled else json.dumps(turns),
                        summary,
                        json.dumps(followups),
                        call_sid,
                    ),
                )
                for task in followups:
                    con.execute(
                        "INSERT INTO call_followups (call_sid, task_text, status, created_at) VALUES (?, ?, 'open', ?)",
                        (call_sid, task, _now_iso()),
                    )
                con.commit()

                event = {
                    "call_sid": call_sid,
                    "caller": caller_disp,
                    "summary": summary,
                    "followups": followups,
                    "duration_sec": dur,
                    "timestamp": _now_iso(),
                }
                self._pending_notifications.append(event)
                if len(self._pending_notifications) > 25:
                    self._pending_notifications = self._pending_notifications[-25:]
                return event

    def list_calls(self, limit: int = 50) -> List[Dict[str, Any]]:
        cfg = self.get_settings()
        mask_nums = bool(cfg.get("mask_caller_numbers"))
        with self._lock:
            with self._connect() as con:
                rows = con.execute(
                    "SELECT * FROM phone_calls ORDER BY started_at DESC LIMIT ?",
                    (max(1, min(200, int(limit))),),
                ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["transcript"] = json.loads(d.pop("transcript_json", "[]") or "[]")
            except Exception:
                d["transcript"] = []
            try:
                d["followups"] = json.loads(d.pop("followups_json", "[]") or "[]")
            except Exception:
                d["followups"] = []
            d["caller_display"] = _mask_number(d.get("caller_number") or d.get("caller_display") or "", mask_nums)
            if mask_nums:
                d["caller_number"] = d["caller_display"]
            out.append(d)
        return out

    def pop_notifications(self) -> List[Dict[str, Any]]:
        with self._lock:
            items = list(self._pending_notifications)
            self._pending_notifications.clear()
            return items
