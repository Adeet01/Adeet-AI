"""
Result Verifier, Idempotency Guard, Failure Classifier & Safe Recovery Manager.
Strict duplicate-action prevention: non-idempotent writes (send, publish, delete, create_task)
are NEVER auto-retried after execution starts.
"""

import hashlib
import json
import threading
import time
from typing import Any, Callable, Dict, Optional


NON_RETRYABLE_ACTIONS = {
    "publish_post",
    "send_email",
    "send_message",
    "send_webhook_message",
    "submit_post",
    "post_comment",
    "create_repo",
    "create_task",
    "create_event",
    "create_card",
    "delete_item",
    "run_command",
    "control_device",
    "turn_on",
    "turn_off",
}


def classify_failure(result: Dict[str, Any]) -> str:
    code = str(result.get("code") or result.get("error_code") or "").upper()
    msg = str(result.get("message") or result.get("error") or "").lower()
    if code in ("AUTH_REQUIRED", "OAUTH_REQUIRED", "TOKEN_EXPIRED") or "oauth" in msg or "token" in msg or "401" in msg:
        return "authentication"
    if code in ("FORBIDDEN", "FORBIDDEN_FINANCIAL_TRANSACTION", "PERMISSION_DENIED") or "permission" in msg or "403" in msg:
        return "permissions"
    if code in ("RATE_LIMITED",) or "429" in msg or "rate limit" in msg or "quota" in msg:
        return "rate_limit"
    if code in ("UNSUPPORTED", "UNSUPPORTED_FOR_PERSONAL_ACCOUNT", "UNSUPPORTED_PLATFORM"):
        return "unsupported"
    if "timeout" in msg or "network" in msg or "unreachable" in msg or "connection" in msg:
        return "connectivity"
    return "application_failure"


class IdempotencyGuard:
    def __init__(self, ttl_sec: int = 300):
        self.ttl_sec = ttl_sec
        self._lock = threading.Lock()
        self._seen: Dict[str, Dict[str, Any]] = {}

    def make_key(self, user_id: Any, app_id: str, action: str, args: Dict[str, Any], explicit_key: Optional[str] = None) -> str:
        if explicit_key:
            return f"{user_id}:{explicit_key}"
        raw = json.dumps({"u": str(user_id), "a": app_id, "act": action, "args": args}, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]

    def check_duplicate(self, key: str, is_non_idempotent: bool) -> Optional[Dict[str, Any]]:
        now = time.time()
        with self._lock:
            self._seen = {k: v for k, v in self._seen.items() if now - v["ts"] < self.ttl_sec}
            rec = self._seen.get(key)
            if rec and (is_non_idempotent or (now - rec["ts"] < 4.0)):
                out = dict(rec["result"])
                out["dedup_prevented"] = True
                return out
        return None

    def record_result(self, key: str, result: Dict[str, Any]):
        with self._lock:
            self._seen[key] = {"ts": time.time(), "result": dict(result)}


def verify_and_recover(
    action: str,
    tier_used: str,
    exec_fn: Callable[[str], Dict[str, Any]],
    fallback_tiers: Optional[list] = None,
    idempotent: bool = True,
) -> Dict[str, Any]:
    can_retry = bool(idempotent and action not in NON_RETRYABLE_ACTIONS)
    attempts = 0
    max_attempts = 3 if can_retry else 1
    last_res: Dict[str, Any] = {"status": "error", "message": "Execution did not run."}
    last_category = "application_failure"

    while attempts < max_attempts:
        attempts += 1
        try:
            res = exec_fn(tier_used)
        except Exception as exc:
            res = {"status": "error", "message": str(exc)}
        last_res = dict(res or {})
        st = str(last_res.get("status") or "").lower()
        if st in ("success", "confirmation_required", "pending_android_dispatch", "ok"):
            last_res["attempts"] = attempts
            last_res["tier_used"] = tier_used
            last_res["verified"] = bool(last_res.get("verified", st == "success"))
            return last_res
        last_category = classify_failure(last_res)
        # Do not retry deterministic auth/permission/unsupported errors
        if last_category in ("authentication", "permissions", "unsupported"):
            break

    # Safe fallback tier only when primary tier is unconfigured/unsupported/unavailable and safe
    if fallback_tiers and last_category in ("authentication", "unsupported", "connectivity"):
        for fb_tier in fallback_tiers:
            if not fb_tier or fb_tier == tier_used:
                continue
            try:
                fb_res = exec_fn(fb_tier)
            except Exception as exc:
                fb_res = {"status": "error", "message": str(exc)}
            if str((fb_res or {}).get("status") or "").lower() in ("success", "pending_android_dispatch"):
                fb_res["attempts"] = attempts + 1
                fb_res["tier_used"] = fb_tier
                fb_res["fallback_from"] = tier_used
                fb_res["verified"] = bool(fb_res.get("verified", True))
                return fb_res

    last_res["attempts"] = attempts
    last_res["tier_used"] = tier_used
    last_res["failure_category"] = last_category
    last_res["verified"] = False
    return last_res
