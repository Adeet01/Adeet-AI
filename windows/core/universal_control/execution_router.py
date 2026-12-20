"""
Universal 10-Step Command Execution Router & Multi-Step Planner for Adeet AI.
Pipeline:
  1. UNDERSTAND  2. DECOMPOSE  3. DISCOVER  4. CHECK  5. PLAN
  6. PREVIEW     7. EXECUTE    8. VERIFY    9. RECOVER 10. REPORT
Works uniformly across Normal Chat, Agent Mode, Voice Mode, Grok Abuse Mode,
all AI providers (Ollama, Gemini, Groq, OpenAI), Windows Desktop, Android, and Website.
"""

from concurrent.futures import ThreadPoolExecutor
import json
import re
import secrets
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from core.universal_control.app_discovery import search_apps
from core.universal_control.capability_resolver import CapabilityResolver
from core.universal_control.registry_manager import RegistryManager
from core.universal_control.schema_loader import SchemaLoader
from core.universal_control.security import (
    AuditLogger,
    ConfirmationService,
    PermissionManager,
    is_financial_request,
    sanitize_untrusted_text,
)
from core.universal_control.recovery import IdempotencyGuard, NON_RETRYABLE_ACTIONS, verify_and_recover


def _select_safest_tier(app_spec: Dict[str, Any], action: str, resolver_state: Dict[str, Any], platform: str) -> str:
    ready = resolver_state.get("ready_tiers") or []
    pref_order = ["tier_1_api", "tier_2_browser", "tier_3_desktop", "tier_4_android"]
    # For explicit open_app on Windows when local CLI/URI exists and no API open makes sense
    if action in ("open_app", "open_project", "open_folder", "open_settings_page") and platform == "windows":
        if "tier_3_desktop" in ready:
            return "tier_3_desktop"
    if action in ("open_app", "set_alarm") and platform == "android" and "tier_4_android" in ready:
        return "tier_4_android"
    for tier in pref_order:
        if tier in ready:
            return tier
    return str(app_spec.get("control_tier") or "tier_2_browser")


_ACTION_CUE_RE = re.compile(
    r"\b(open|launch|start|run|find|search|check|summarize|summary|create|add|make|prepare|draft|compose|write|send|post|publish|turn\s+on|turn\s+off|switch\s+on|switch\s+off|play|pause|read|copy|capture|screenshot|navigate|list|inspect|remind|schedule|set|connect)\b",
    re.IGNORECASE,
)

_META_CHAT_QUESTION_RE = re.compile(
    r"^\s*(what\s+did\s+i|which\s+.*\bdid\s+i|do\s+you\s+remember|explain|why\s+does|how\s+does|"
    r"(write|create|build|implement|generate|fix|debug|refactor|complete)\s+.*?\b(python|javascript|typescript|rust|swift|java|c\+\+|html|css|sql|code|function|class|script|program|solution|unittest|test_\w+|sentences?)\b|"
    r"write\s+(?:a\s+|five\s+|two\s+|three\s+|\d+\s+).*?sentences?)\b",
    re.IGNORECASE,
)

_EXPLICIT_DESKTOP_LAUNCH_RE = re.compile(
    r"^\s*(?:open|launch|start|close)\s+(?:vs\s*code|vscode|visual\s+studio\s+code|pycharm|notepad|calculator|terminal|explorer|chrome|edge)\b",
    re.IGNORECASE,
)


class UniversalExecutionRouter:
    def __init__(
        self,
        registry: RegistryManager,
        schema_loader: SchemaLoader,
        resolver: CapabilityResolver,
        permission_mgr: PermissionManager,
        confirmation_svc: ConfirmationService,
        audit_logger: AuditLogger,
        api_executor,
        browser_executor,
        desktop_executor,
        android_executor,
        memory_engine=None,
    ):
        self.registry = registry
        self.schema_loader = schema_loader
        self.resolver = resolver
        self.perms = permission_mgr
        self.confirm = confirmation_svc
        self.audit = audit_logger
        self.api_exec = api_executor
        self.browser_exec = browser_executor
        self.desktop_exec = desktop_executor
        self.android_exec = android_executor
        self.memory = memory_engine
        self.idempotency = IdempotencyGuard()
        self._cancel_lock = threading.Lock()
        self._cancelled_tasks: Dict[str, float] = {}

    def cancel_task(self, task_id: str) -> Dict[str, Any]:
        clean = str(task_id or "").strip()
        if not clean:
            return {"status": "error", "message": "task_id is required."}
        with self._cancel_lock:
            self._cancelled_tasks[clean] = time.time()
        return {"status": "success", "task_id": clean, "cancelled": True}

    def is_cancelled(self, task_id: str) -> bool:
        with self._cancel_lock:
            return task_id in self._cancelled_tasks

    def _dispatch_tier(
        self,
        tier: str,
        user_id: Any,
        app_id: str,
        action: str,
        args: Dict[str, Any],
        ai_generator_fn=None,
    ) -> Dict[str, Any]:
        if tier == "tier_1_api":
            return self.api_exec.execute(user_id, app_id, action, args, ai_generator_fn=ai_generator_fn)
        if tier == "tier_2_browser":
            return self.browser_exec.execute(user_id, app_id, action, args)
        if tier == "tier_3_desktop":
            return self.desktop_exec.execute(user_id, app_id, action, args)
        if tier == "tier_4_android":
            return self.android_exec.execute(user_id, app_id, action, args)
        return {"status": "error", "code": "UNSUPPORTED", "message": f"Unknown control tier: {tier}"}

    def decompose_natural_request(
        self,
        user_id: Any,
        text: str,
        platform: str = "windows",
        ai_generator_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """
        1. UNDERSTAND & 2. DECOMPOSE:
        Discovers ONLY the top 1-3 relevant apps via `search_apps`, lazy-loads only their action
        schemas, and produces validated step specs (deterministic rules + optional AI planner).
        """
        raw = str(text or "").strip()
        low = raw.lower()
        if not raw:
            return []
        if is_financial_request(raw):
            return [{"app_id": "amazon", "action": "checkout", "args": {"query": raw}, "clause": raw}]
        if not _EXPLICIT_DESKTOP_LAUNCH_RE.search(low) and (_META_CHAT_QUESTION_RE.search(low) or not _ACTION_CUE_RE.search(low)):
            return []

        # Multi-step natural decomposition first when conjunctions connect distinct intents
        sub_clauses = [c.strip() for c in re.split(r"\b(?:and\s+then|then|and)\b", raw, flags=re.IGNORECASE) if c.strip()]
        if len(sub_clauses) > 1:
            # Verify each clause actually resolves to a concrete discovered app before splitting
            candidate_steps = []
            for cl in sub_clauses[:4]:
                st = self._resolve_single_clause(user_id, cl, platform=platform)
                if st:
                    candidate_steps.append(st)
            if len(candidate_steps) >= 2:
                return candidate_steps

        # AI-assisted planner using ONLY lazy-loaded schemas of top-3 strongly matched apps
        top_apps = search_apps(raw, self.registry, resolver=self.resolver, user_id=user_id, platform=platform, limit=3)
        if ai_generator_fn is not None and top_apps and float(top_apps[0].get("_match_score") or 0.0) >= 24.0:
            compact_ctx = []
            for a in top_apps:
                sch = self.schema_loader.load_schema(a["app_id"]) or {"actions": {}}
                compact_ctx.append({
                    "app_id": a["app_id"],
                    "app_name": a["app_name"],
                    "availability": a.get("availability"),
                    "actions": {k: v.get("desc", "") for k, v in (sch.get("actions") or {}).items()},
                })
            prompt = (
                "You are Adeet AI's Universal App Command Planner. Map the user request to 1-3 steps using ONLY the listed apps/actions.\n"
                "Respond STRICTLY with JSON: {\"steps\":[{\"app_id\":\"...\",\"action\":\"...\",\"args\":{}}]}.\n"
                f"Candidate apps (top 3): {json.dumps(compact_ctx)}\n"
                f"User command: {raw}"
            )
            try:
                ai_res = ai_generator_fn(prompt)
                if isinstance(ai_res, dict) and ai_res.get("reply"):
                    txt = str(ai_res["reply"])
                    s, e = txt.find("{"), txt.rfind("}")
                    if s != -1 and e > s:
                        parsed = json.loads(txt[s : e + 1])
                        steps = parsed.get("steps") if isinstance(parsed, dict) else None
                        if isinstance(steps, list) and steps:
                            valid = []
                            for st in steps[:4]:
                                aid = str((st or {}).get("app_id") or "").lower()
                                act = str((st or {}).get("action") or "").lower()
                                if self.registry.get_app(aid):
                                    valid.append({"app_id": aid, "action": act, "args": (st or {}).get("args") or {}, "clause": raw})
                            if valid:
                                return valid
            except Exception:
                pass

        single = self._resolve_single_clause(user_id, raw, platform=platform)
        return [single] if single else []

    def _resolve_single_clause(self, user_id: Any, clause: str, platform: str = "windows") -> Optional[Dict[str, Any]]:
        low = str(clause or "").strip().lower()
        # Check financial hard-block early cleanly
        if is_financial_request(clause):
            return {"app_id": "amazon", "action": "checkout", "args": {"query": clause}, "clause": clause}

        if not _EXPLICIT_DESKTOP_LAUNCH_RE.search(low) and (_META_CHAT_QUESTION_RE.search(low) or not _ACTION_CUE_RE.search(low)):
            return None

        matches = search_apps(clause, self.registry, resolver=self.resolver, user_id=user_id, platform=platform, limit=3)
        if not matches:
            return None
        # Require explicit app_name / app_id / strong alias match (>= 24.0) so incidental
        # generic words in normal AI chat do not hijack LLM conversations.
        if float(matches[0].get("_match_score") or 0.0) < 24.0:
            return None
        app = matches[0]
        app_id = app["app_id"]
        sch = self.schema_loader.load_schema(app_id) or {"actions": {}}
        actions = list((sch.get("actions") or {}).keys())

        chosen_action = actions[0] if actions else "open_app"
        args: Dict[str, Any] = {"query": clause}

        if app_id == "gmail":
            if any(k in low for k in ("send email", "send mail", "email to")):
                chosen_action = "send_email"
                args = {"subject": "Message via Adeet AI", "body": clause}
            elif any(k in low for k in ("draft", "compose")):
                chosen_action = "save_draft"
                args = {"subject": "Draft", "body": clause}
            else:
                chosen_action = "search_emails"
                m_from = re.search(r"from\s+([a-z0-9_.@-]+)", low)
                args = {"query": m_from.group(1) if m_from else ""}
        elif app_id == "google_tasks":
            if any(k in low for k in ("list", "show", "check")):
                chosen_action = "list_tasks"
            elif "reminder" in low:
                chosen_action = "create_reminder"
                args = {"title": clause}
            else:
                chosen_action = "create_task"
                args = {"title": clause}
        elif app_id == "notion":
            if any(k in low for k in ("create", "add", "task", "new")):
                chosen_action = "create_task"
                args = {"title": clause}
            else:
                chosen_action = "search_pages"
        elif app_id == "instagram":
            if "publish" in low:
                chosen_action = "publish_post"
            elif "insight" in low or "analytics" in low:
                chosen_action = "get_insights"
            elif "reel" in low:
                chosen_action = "create_reel_draft"
                args = {"content": clause}
            elif "caption" in low or "prepare" in low:
                chosen_action = "prepare_caption"
                args = {"content": clause}
            else:
                chosen_action = "get_account"
        elif app_id == "youtube":
            if any(k in low for k in ("stat", "channel", "subscriber", "analytics")):
                chosen_action = "get_channel_stats"
                args = {"query": ""}
            elif any(k in low for k in ("open youtube", "launch youtube")):
                chosen_action = "open_app"
            else:
                chosen_action = "search_videos"
        elif app_id == "github":
            if "commit" in low or "summarize" in low:
                chosen_action = "summarize_commits"
            elif "create" in low:
                chosen_action = "create_repo"
            else:
                chosen_action = "list_repos"
        elif app_id == "spotify":
            if "pause" in low:
                chosen_action = "pause_playback"
            elif "play" in low or "playlist" in low:
                chosen_action = "play_playlist"
            else:
                chosen_action = "open_app"
        elif app_id == "vscode":
            chosen_action = "open_project" if ("project" in low or "inspect" in low) else "open_app"
            args = {}
        elif app_id == "google_calendar":
            chosen_action = "create_event" if any(k in low for k in ("create", "add", "schedule", "book")) else "list_events"
        elif app_id in ("smart_lights", "smart_fans", "smart_plugs"):
            chosen_action = "turn_off" if any(k in low for k in ("off", "stop", "shut", "band")) else "turn_on"
            for rm in ("bedroom", "living room", "kitchen", "bathroom", "hall", "office"):
                if rm in low:
                    args["room"] = rm
                    break

        return {"app_id": app_id, "action": chosen_action, "args": args, "clause": clause}

    def execute_step(
        self,
        user_id: Any,
        app_id: str,
        action: str,
        args: Optional[Dict[str, Any]] = None,
        source: str = "chat",
        mode: str = "normal",
        platform: str = "windows",
        confirmed: bool = False,
        ai_generator_fn=None,
        raw_text: str = "",
        idempotency_key: Optional[str] = None,
        task_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        args = dict(args or {})
        tid = task_id or f"utask_{secrets.token_hex(6)}"
        if self.is_cancelled(tid):
            return {"status": "cancelled", "task_id": tid, "verified": False, "message": "Task was cancelled by user."}

        if not self.perms.check_rate_limit(user_id):
            return {"status": "error", "code": "RATE_LIMITED", "message": "Universal controller rate limit exceeded. Wait before retrying.", "verified": False}

        spec = self.registry.get_app(app_id)
        if not spec:
            return {"status": "error", "code": "NOT_FOUND", "message": f"Integration '{app_id}' is not registered.", "verified": False}

        # 3 & 4. CHECK capability, risk & financial guard
        state = self.resolver.resolve_app_state(spec, user_id=user_id, platform=platform)
        action_schema = self.schema_loader.get_action_schema(app_id, action)
        risk = self.perms.classify_risk(spec, action, action_schema=action_schema, args=args, raw_text=raw_text)

        if risk == "blocked_financial":
            self.audit.log_event(
                user_id, app_id, action, "blocked", "blocked_financial", "blocked", "blocked", False,
                error_info="Financial transactions cannot be autonomously executed.", metadata=args, source=source,
            )
            return {
                "status": "error",
                "code": "FORBIDDEN_FINANCIAL_TRANSACTION",
                "risk_level": "blocked_financial",
                "verified": False,
                "message": "Payments, purchases, and financial transfers are strictly blocked and never stored or executed by Adeet AI.",
            }

        # Prevent duplicate non-idempotent execution
        idem_key = self.idempotency.make_key(user_id, app_id, action, args, explicit_key=idempotency_key)
        is_non_idem = action in NON_RETRYABLE_ACTIONS
        dup = self.idempotency.check_duplicate(idem_key, is_non_idem)
        if dup:
            return dup

        # 5. PLAN safest tier
        tier = _select_safest_tier(spec, action, state, platform=platform)
        fallback_tiers = [t for t in (state.get("ready_tiers") or []) if t != tier]

        # 6. PREVIEW & Confirmation gate for Medium/High actions when not confirmed
        needs_confirm = self.perms.requires_explicit_confirmation(risk, action, args)
        if needs_confirm and not confirmed:
            apr_bundle = self.confirm.request_approval(
                user_id=user_id,
                app_id=app_id,
                app_name=spec["app_name"],
                action=action,
                risk_level=risk,
                preview_details={"action": action, "arguments": args, "tier": tier, "mode": mode},
                source=source,
            )
            self.audit.log_event(
                user_id, app_id, action, tier, risk, "awaiting_approval", "waiting_for_approval", False,
                metadata={"approval_id": apr_bundle["approval"]["id"]}, source=source,
            )
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "risk_level": risk,
                "app_id": app_id,
                "app_name": spec["app_name"],
                "action": action,
                "tier_planned": tier,
                "approval": apr_bundle["approval"],
                "confirmation_prompt": apr_bundle["confirmation_prompt"],
                "verified": False,
                "message": apr_bundle["confirmation_prompt"],
            }

        # 7, 8, 9. EXECUTE -> VERIFY -> RECOVER
        args_with_conf = dict(args)
        if confirmed:
            args_with_conf["confirmed"] = True

        res = verify_and_recover(
            action=action,
            tier_used=tier,
            exec_fn=lambda chosen_tier: self._dispatch_tier(
                chosen_tier, user_id, app_id, action, args_with_conf, ai_generator_fn=ai_generator_fn
            ),
            fallback_tiers=fallback_tiers,
            idempotent=bool(action_schema.get("idempotent", True)) if action_schema else (action not in NON_RETRYABLE_ACTIONS),
        )

        # Sanitize any returned untrusted text payloads against prompt injection
        if isinstance(res.get("messages"), list):
            for m in res["messages"]:
                if isinstance(m, dict):
                    for k in ("subject", "snippet", "from"):
                        if k in m:
                            m[k] = sanitize_untrusted_text(m[k], 400)

        st = str(res.get("status") or "error")
        verified = bool(res.get("verified"))
        if st in ("success", "pending_android_dispatch"):
            self.idempotency.record_result(idem_key, res)

        self.audit.log_event(
            user_id,
            app_id,
            action,
            res.get("tier_used") or tier,
            risk,
            "approved" if confirmed else ("auto_low_risk" if not needs_confirm else "pending"),
            st,
            verified,
            error_info="" if st == "success" else str(res.get("message") or ""),
            metadata={"mode": mode, "attempts": res.get("attempts", 1)},
            source=source,
        )

        res["app_id"] = app_id
        res["app_name"] = spec["app_name"]
        res["action"] = action
        res["risk_level"] = risk
        return res

    def run_command(
        self,
        user_id: Any,
        text: str,
        source: str = "chat",
        mode: str = "normal",
        platform: str = "windows",
        confirmed: bool = False,
        ai_generator_fn=None,
        parallel_reads: bool = True,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Full 10-step Universal Pipeline producing structured verification & report."""
        raw = str(text or "").strip()
        task_id = f"utask_{secrets.token_hex(6)}"
        steps = self.decompose_natural_request(user_id, raw, platform=platform, ai_generator_fn=ai_generator_fn)
        if not steps:
            return {
                "status": "unmatched",
                "handled": False,
                "task_id": task_id,
                "message": "No registered application integration matched this request.",
            }

        all_read_only = (
            parallel_reads
            and len(steps) > 1
            and all(self.perms.classify_risk(self.registry.get_app(s["app_id"]) or {}, s["action"], raw_text=s.get("clause", "")) == "low" for s in steps)
        )

        results: List[Dict[str, Any]] = []
        apps_used: List[str] = []
        pending_reqs: List[str] = []
        awaiting_approval_item = None

        if all_read_only:
            with ThreadPoolExecutor(max_workers=min(3, len(steps))) as pool:
                futs = [
                    pool.submit(
                        self.execute_step,
                        user_id,
                        st["app_id"],
                        st["action"],
                        st.get("args"),
                        source,
                        mode,
                        platform,
                        confirmed,
                        ai_generator_fn,
                        st.get("clause", raw),
                        f"{idempotency_key}_{idx}" if idempotency_key else None,
                        task_id,
                    )
                    for idx, st in enumerate(steps)
                ]
                results = [f.result() for f in futs]
        else:
            prev_context: Dict[str, Any] = {}
            for idx, st in enumerate(steps):
                step_args = dict(st.get("args") or {})
                # Pass context forward safely across dependent sequential steps (e.g. email -> task)
                if prev_context.get("email_summary") and st["app_id"] in ("google_tasks", "notion") and st["action"] in ("create_task", "create_reminder"):
                    step_args["title"] = step_args.get("title") or prev_context["email_summary"]
                    step_args["content"] = prev_context["email_summary"]

                r = self.execute_step(
                    user_id=user_id,
                    app_id=st["app_id"],
                    action=st["action"],
                    args=step_args,
                    source=source,
                    mode=mode,
                    platform=platform,
                    confirmed=confirmed,
                    ai_generator_fn=ai_generator_fn,
                    raw_text=st.get("clause", raw),
                    idempotency_key=f"{idempotency_key}_{idx}" if idempotency_key else None,
                    task_id=task_id,
                )
                results.append(r)

                if r.get("status") == "confirmation_required":
                    awaiting_approval_item = r
                    break
                if r.get("status") == "success" and st["app_id"] == "gmail" and isinstance(r.get("messages"), list) and r["messages"]:
                    first = r["messages"][0]
                    prev_context["email_summary"] = sanitize_untrusted_text(f"Follow up: {first.get('subject', 'Email')} ({first.get('from', '')})", 220)

        for r in results:
            aname = r.get("app_name") or r.get("app_id")
            if aname and aname not in apps_used:
                apps_used.append(aname)
            if r.get("code") in ("OAUTH_REQUIRED", "AUTH_REQUIRED", "PERMISSION_DENIED"):
                pending_reqs.append(str(r.get("message") or r.get("code")))

        # Retrieval-based persistent memory recording (non-weight-training!)
        if self.memory is not None and apps_used:
            try:
                fact_txt = f"User workflow command used {', '.join(apps_used)} in {mode} mode."
                if hasattr(self.memory, "add_memory"):
                    self.memory.add_memory(
                        user_id,
                        content=fact_txt,
                        layer="procedural",
                        category="workflow",
                        source_type=f"universal_{source}",
                        pinned=False,
                        bypass_learning_pause=False,
                    )
                elif hasattr(self.memory, "learn_fact"):
                    self.memory.learn_fact(
                        user_id=user_id,
                        fact_text=fact_txt,
                        layer="procedural",
                        source=f"universal_{source}",
                    )
            except Exception:
                pass

        if awaiting_approval_item:
            overall_status = "Waiting for approval"
            ret_status = "confirmation_required"
        elif all(r.get("status") in ("success", "pending_android_dispatch") for r in results):
            overall_status = "Success"
            ret_status = "success"
        elif any(r.get("status") in ("success", "pending_android_dispatch") for r in results):
            overall_status = "Partially completed"
            ret_status = "partial"
        else:
            overall_status = "Error"
            ret_status = "error"

        completed_desc = [
            f"{r.get('app_name', r.get('app_id'))}.{r.get('action')}: {r.get('status')}"
            for r in results
            if r.get("status") in ("success", "pending_android_dispatch")
        ]

        return {
            "status": ret_status,
            "handled": True,
            "task_id": task_id,
            "requires_confirmation": bool(awaiting_approval_item),
            "approval": awaiting_approval_item.get("approval") if awaiting_approval_item else None,
            "confirmation_prompt": awaiting_approval_item.get("confirmation_prompt") if awaiting_approval_item else "",
            "steps": results,
            "report": {
                "Apps Used": apps_used,
                "Actions Completed": completed_desc,
                "Status": overall_status,
                "Verification": [bool(r.get("verified")) for r in results],
                "Pending Requirements": pending_reqs,
                "Security": (awaiting_approval_item.get("confirmation_prompt") if awaiting_approval_item else "Permission & risk policy enforced"),
            },
            "reply": awaiting_approval_item.get("confirmation_prompt") if awaiting_approval_item else (
                results[-1].get("message") or f"{overall_status}: {', '.join(completed_desc) or (results[-1].get('message', 'Stopped'))}"
            ),
        }
