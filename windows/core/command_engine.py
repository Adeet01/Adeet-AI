"""
Adeet AI — Unified Voice, Chat & Agent Command Engine + Tool Registry
Shared across ALL Adeet AI modes and ALL supported AI providers (Ollama, Gemini, Groq, OpenAI).
Enforces 10-step verified execution:
  1. Voice/Chat input  2. Structured tool/intent resolution  3. Device/Account lookup
  4. Permission check  5. Preview  6. User confirmation gate  7. Real backend execution
  8. State verification  9. Truthful grounded response  10. Audit ledger in action_history
"""

import json
import re
from typing import Any, Callable, Dict, List, Optional

from core.platform_store import PlatformStore, redact_secrets
from core.smart_home_engine import SmartHomeEngine
from core.instagram_engine import InstagramEngine
from core.automation_engine import AutomationEngine


UNIFIED_TOOLS: Dict[str, Dict[str, Any]] = {
    "instagram_get_account": {
        "description": "Inspect user's connected My Instagram (Personal) and Adeet AI Instagram (Brand Professional) accounts and supported API capabilities.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "properties": {"role": {"type": "string", "enum": ["all", "personal", "brand"]}}},
    },
    "instagram_create_caption": {
        "description": "Generate an Instagram caption & hashtags for a topic using the user's configured AI provider.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "required": ["topic"], "properties": {"topic": {"type": "string"}, "account_role": {"type": "string"}, "tone": {"type": "string"}}},
    },
    "instagram_generate_content": {
        "description": "Generate full Instagram post/Reel plan (hook, caption, hashtags, visual brief, video script) and optionally save to calendar.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "required": ["topic"], "properties": {"topic": {"type": "string"}, "content_kind": {"type": "string"}, "account_role": {"type": "string"}, "save_draft": {"type": "boolean"}}},
    },
    "instagram_create_video_draft": {
        "description": "Create an Instagram Reel/Video draft in the Instagram Studio calendar.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "required": ["topic"], "properties": {"topic": {"type": "string"}, "account_role": {"type": "string"}, "caption": {"type": "string"}}},
    },
    "instagram_schedule_post": {
        "description": "Schedule an Instagram Brand post/Reel in the Publishing Queue & Content Calendar (Personal accounts are blocked cleanly).",
        "risk": "medium",
        "requires_confirmation": False,
        "schema": {"type": "object", "required": ["title", "scheduled_for"], "properties": {"title": {"type": "string"}, "caption": {"type": "string"}, "media_url": {"type": "string"}, "scheduled_for": {"type": "string"}, "content_kind": {"type": "string"}, "account_role": {"type": "string"}}},
    },
    "instagram_publish_post": {
        "description": "Publish a prepared Instagram Brand post/Reel via Meta Graph API Container flow. Requires human confirmation by default.",
        "risk": "high",
        "requires_confirmation": True,
        "schema": {"type": "object", "required": ["item_id"], "properties": {"item_id": {"type": "string"}, "confirmed": {"type": "boolean"}, "account_id": {"type": "string"}}},
    },
    "instagram_get_insights": {
        "description": "Retrieve Instagram Insights (impressions, reach, profile_views) for an authorized Brand Professional account.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "properties": {"period": {"type": "string"}, "account_role": {"type": "string"}}},
    },
    "home_get_devices": {
        "description": "List authorized Smart Home devices discovered via Home Assistant for the current user.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "properties": {"domain": {"type": "string"}, "room": {"type": "string"}}},
    },
    "home_get_device_state": {
        "description": "Verify the live state of a specific smart device (fan, light, switch, bridge) from Home Assistant.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "required": ["device"], "properties": {"device": {"type": "string"}}},
    },
    "home_control_device": {
        "description": "Control a specific authorized Home Assistant device (turn on/off, fan speed, light brightness/color) and verify post-command state.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "required": ["device", "action"], "properties": {"device": {"type": "string"}, "action": {"type": "string"}, "params": {"type": "object"}}},
    },
    "home_control_room": {
        "description": "Control all authorized lights or fans in a specific room (or 'all' rooms) and verify every device's resulting state.",
        "risk": "medium",
        "requires_confirmation": False,
        "schema": {"type": "object", "required": ["room_name", "action"], "properties": {"room_name": {"type": "string"}, "target_type": {"type": "string"}, "action": {"type": "string"}, "params": {"type": "object"}}},
    },
    "home_get_rooms": {
        "description": "List configured Smart Home rooms and assigned device counts.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "properties": {}},
    },
    "home_inspect_fan_compatibility": {
        "description": "Inspect remote-controlled fan compatibility (IR, RF, proprietary, or smart integration) and bridges.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "properties": {"device": {"type": "string"}}},
    },
    "automation_create": {
        "description": "Propose/create an automation rule (scheduled action, Night Mode, daily Instagram draft, device unavailable alert). Awaits approval before activation.",
        "risk": "medium",
        "requires_confirmation": True,
        "schema": {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}, "trigger_type": {"type": "string"}, "schedule": {"type": "object"}, "actions": {"type": "array"}, "proposed_by_agent": {"type": "boolean"}}},
    },
    "automation_update": {
        "description": "Update an existing automation rule owned by the user.",
        "risk": "medium",
        "requires_confirmation": False,
        "schema": {"type": "object", "required": ["rule_id"], "properties": {"rule_id": {"type": "string"}, "patch": {"type": "object"}}},
    },
    "automation_disable": {
        "description": "Disable an active automation rule owned by the user.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "required": ["rule_id"], "properties": {"rule_id": {"type": "string"}}},
    },
    "automation_get_history": {
        "description": "List automation rules, scheduled posts, and recent verified action execution history.",
        "risk": "low",
        "requires_confirmation": False,
        "schema": {"type": "object", "properties": {"limit": {"type": "integer"}}},
    },
}


class UnifiedCommandEngine:
    def __init__(
        self,
        store: PlatformStore,
        smart_home: SmartHomeEngine,
        instagram: InstagramEngine,
        automation: AutomationEngine,
        universal_controller=None,
        computer_use=None,
    ):
        self.store = store
        self.smart_home = smart_home
        self.instagram = instagram
        self.automation = automation
        self.universal = universal_controller
        self.computer_use = computer_use

    def get_tool_catalog(self) -> List[Dict[str, Any]]:
        return [{"name": k, **v} for k, v in UNIFIED_TOOLS.items()]

    def build_context_snapshot(self, user_id: int) -> Dict[str, Any]:
        ig = self.instagram.list_dual_accounts(user_id)
        rooms = self.smart_home.list_rooms(user_id)
        devices = self.smart_home.list_devices(user_id)
        rules = self.automation.list_rules(user_id)
        approvals = self.store.list_approvals(user_id, status="pending", limit=20)
        return {
            "instagram": {
                "my_instagram_connected": ig["my_instagram"]["connected"],
                "brand_instagram_connected": ig["brand_instagram"]["connected"],
            },
            "ha_connected": self.smart_home.get_connection_status(user_id).get("connected", False),
            "rooms": [{"id": r["id"], "name": r["name"]} for r in rooms],
            "devices": [
                {"entity_id": d["external_entity_id"], "name": d["name"], "domain": d["domain"], "room_name": d["room_name"], "available": d["available"]}
                for d in devices[:40]
            ],
            "automations": [{"id": r["id"], "name": r["name"], "enabled": r["enabled"]} for r in rules[:25]],
            "pending_approvals_count": len(approvals),
        }

    def resolve_intent(
        self,
        user_id: int,
        text: str,
        ai_generator_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Detects whether natural-language voice/chat input requests an actionable Smart Home,
        Instagram, or Automation tool call. Uses the active AI provider when available AND
        grounds entity matching in the user's real connected devices/rooms/accounts.
        """
        raw = str(text or "").strip()
        if not raw:
            return None
        low = raw.lower()
        ctx = self.build_context_snapshot(user_id)

        # 1. Explicit [[ADEET_TOOL:{...}]] tag if provided
        m_tag = re.search(r'\[\[ADEET_TOOL:([\s\S]*?)\]\]', raw)
        if m_tag:
            try:
                parsed = json.loads(m_tag.group(1))
                if isinstance(parsed, dict) and parsed.get("tool") in UNIFIED_TOOLS:
                    return {"tool": parsed["tool"], "args": parsed.get("args") or {}}
            except Exception:
                pass

        # 2. Signal check: only invoke AI intent router when domain intent is plausible OR AI classifier is explicitly active
        domain_cues = (
            "light", "lights", "lamp", "bulb", "fan", "fans", "pankha", "batti", "smart home", "home assistant",
            "bedroom", "living room", "kitchen", "night mode", "brightness", "instagram", "reel", "reels", "caption",
            "hashtag", "scheduled post", "schedule a post", "content calendar", "automation", "automate", "remind me to approve",
        )
        has_device_name = any(d["name"].lower() in low for d in ctx["devices"] if len(d["name"]) >= 3)
        has_room_name = any(r["name"].lower() in low for r in ctx["rooms"] if len(r["name"]) >= 3)
        looks_actionable = has_device_name or has_room_name or any(cue in low for cue in domain_cues)
        if not looks_actionable:
            return None

        if ai_generator_fn is not None:
            tool_prompt = (
                "You are Adeet AI's Unified Command Router. Analyze the user's message and decide if it maps to ONE tool below.\n"
                "Respond ONLY with JSON: {\"tool\": \"<tool_name or null>\", \"args\": { ... }}.\n"
                f"User's connected context: {json.dumps(ctx)}\n"
                f"Available tools: {json.dumps({k: {'desc': v['description'], 'schema': v['schema']} for k, v in UNIFIED_TOOLS.items()})}\n"
                f"User input: {raw}"
            )
            try:
                ai_res = ai_generator_fn(tool_prompt)
                if isinstance(ai_res, dict) and ai_res.get("reply"):
                    txt = str(ai_res["reply"])
                    s, e = txt.find("{"), txt.rfind("}")
                    if s != -1 and e > s:
                        obj = json.loads(txt[s : e + 1])
                        tname = obj.get("tool")
                        if tname in UNIFIED_TOOLS:
                            return {"tool": tname, "args": obj.get("args") or {}}
            except Exception:
                pass

        # 3. Dynamic context-aware fallback grounded in the user's real DB entities
        return self._dynamic_fallback_intent(raw, low, ctx)

    def _dynamic_fallback_intent(self, raw: str, low: str, ctx: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        # Night mode automation / scene activation
        if "night mode" in low:
            if any(w in low for w in ("create", "schedule", "every night", "automate")):
                return {
                    "tool": "automation_create",
                    "args": {
                        "name": "Night Mode",
                        "trigger_type": "schedule",
                        "schedule": {"time": "23:00", "frequency": "daily"},
                        "actions": [{"tool": "home_control_room", "args": {"room_name": "all", "target_type": "lights", "action": "turn_off"}}],
                        "proposed_by_agent": True,
                    },
                }
            # Direct activation: turn off lights if any automation or room lights exist
            rules = [r for r in ctx["automations"] if "night mode" in r["name"].lower() and r["enabled"]]
            if rules:
                return {"tool": "automation_update", "args": {"_run_rule_id": rules[0]["id"]}}
            return {"tool": "home_control_room", "args": {"room_name": "all", "target_type": "lights", "action": "turn_off"}}

        # Instagram workflows
        if any(k in low for k in ("scheduled post", "scheduled posts", "content calendar", "upcoming posts")):
            return {"tool": "automation_get_history", "args": {"include_calendar": True}}
        if "instagram" in low or "reel" in low or "caption" in low:
            if any(k in low for k in ("publish post", "publish my instagram")):
                return {"tool": "instagram_publish_post", "args": {"item_id": ""}}
            if "insight" in low or "analytics" in low:
                return {"tool": "instagram_get_insights", "args": {"period": "day"}}
            if "account" in low or "connected" in low:
                return {"tool": "instagram_get_account", "args": {"role": "all"}}
            if "reel" in low or "video" in low:
                return {"tool": "instagram_create_video_draft", "args": {"topic": raw, "account_role": "personal" if "personal" in low or "my instagram" in low else "brand"}}
            if "caption" in low or "hashtag" in low:
                return {"tool": "instagram_create_caption", "args": {"topic": raw, "account_role": "personal" if "personal" in low or "my instagram" in low else "brand"}}
            return {"tool": "instagram_generate_content", "args": {"topic": raw, "save_draft": True}}

        # Automation / reminder proposals
        if any(k in low for k in ("remind me to approve", "daily instagram", "automation", "notify me when", "unavailable")):
            return {
                "tool": "automation_create",
                "args": {
                    "name": raw[:80],
                    "trigger_type": "device_unavailable" if "unavailable" in low else "schedule",
                    "schedule": {"time": "09:00", "frequency": "daily"},
                    "actions": [{"tool": "instagram_create_daily_draft" if "instagram" in low or "draft" in low else ("device_availability_check" if "unavailable" in low else "reminder_notify"), "args": {"note": raw}}],
                    "proposed_by_agent": True,
                },
            }

        # Fan status / compatibility / control
        if "fan" in low or "pankha" in low:
            fans = [d for d in ctx["devices"] if d["domain"] == "fan"]
            matched_fan = next((f for f in fans if f["name"].lower() in low), fans[0] if fans else None)
            if any(k in low for k in ("is my fan", "fan running", "fan status", "check fan", "fan state")):
                return {"tool": "home_get_device_state", "args": {"device": matched_fan["entity_id"] if matched_fan else "fan"}}
            if any(k in low for k in ("compatib", "ir ", "rf ", "remote")):
                return {"tool": "home_inspect_fan_compatibility", "args": {"device": matched_fan["entity_id"] if matched_fan else ""}}
            act = "turn_off" if any(k in low for k in ("off", "band", "stop", "shut")) else ("turn_on" if any(k in low for k in ("on", "chalu", "start")) else "")
            if act:
                return {"tool": "home_control_device", "args": {"device": matched_fan["entity_id"] if matched_fan else "fan", "action": act}}

        # Light / room control
        if "light" in low or "lights" in low or "batti" in low or "lamp" in low or "bulb" in low:
            act = "turn_off" if any(k in low for k in ("off", "band", "switch off", "shut")) else ("turn_on" if any(k in low for k in ("on", "chalu", "turn on", "open")) else "")
            if any(k in low for k in ("all lights", "every light", "saari light")):
                return {"tool": "home_control_room", "args": {"room_name": "all", "target_type": "lights", "action": act or "turn_off"}}
            matched_room = next((r for r in ctx["rooms"] if r["name"].lower() in low), None)
            if matched_room and act:
                return {"tool": "home_control_room", "args": {"room_name": matched_room["name"], "target_type": "lights", "action": act}}
            # Also check spoken room names like bedroom/kitchen/living room
            for rn in ("bedroom", "living room", "kitchen", "bathroom", "hall", "office", "balcony"):
                if rn in low and act:
                    return {"tool": "home_control_room", "args": {"room_name": rn, "target_type": "lights", "action": act}}
            matched_dev = next((d for d in ctx["devices"] if d["name"].lower() in low), None)
            if matched_dev and act:
                return {"tool": "home_control_device", "args": {"device": matched_dev["entity_id"], "action": act}}

        # Explicit device name match
        for d in ctx["devices"]:
            if len(d["name"]) >= 3 and d["name"].lower() in low:
                act = "turn_off" if any(k in low for k in ("off", "band", "stop")) else ("turn_on" if any(k in low for k in ("on", "start")) else "")
                if act:
                    return {"tool": "home_control_device", "args": {"device": d["entity_id"], "action": act}}
                return {"tool": "home_get_device_state", "args": {"device": d["entity_id"]}}
        return None

    def execute_tool(
        self,
        user_id: int,
        tool_name: str,
        args: Optional[Dict[str, Any]] = None,
        source: str = "chat",
        confirmed: bool = False,
        ai_generator_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        a = dict(args or {})
        t = str(tool_name or "").strip()
        if t not in UNIFIED_TOOLS:
            return {"status": "error", "message": f"Unknown tool '{t}'."}

        res: Dict[str, Any]
        if t == "instagram_get_account":
            res = {"status": "success", **self.instagram.list_dual_accounts(user_id)}
        elif t in ("instagram_create_caption", "instagram_generate_content"):
            gen = self.instagram.generate_studio_content(
                user_id=user_id,
                topic=a.get("topic", ""),
                content_kind=a.get("content_kind", "POST" if t == "instagram_create_caption" else "REELS"),
                account_role=a.get("account_role", "brand"),
                tone=a.get("tone", "modern, engaging"),
                ai_generator_fn=ai_generator_fn,
            )
            if gen.get("status") == "success" and a.get("save_draft"):
                g = gen["generated"]
                saved = self.instagram.save_calendar_item(
                    user_id=user_id,
                    title=g.get("hook") or str(a.get("topic"))[:80],
                    caption=g.get("caption") or "",
                    hashtags=g.get("hashtags") or [],
                    content_kind=a.get("content_kind", "REELS"),
                    account_role=a.get("account_role", "brand"),
                )
                gen["saved_draft"] = saved
            res = gen
        elif t == "instagram_create_video_draft":
            gen = self.instagram.generate_studio_content(
                user_id=user_id,
                topic=a.get("topic", ""),
                content_kind="REELS",
                account_role=a.get("account_role", "brand"),
                ai_generator_fn=ai_generator_fn,
            )
            if gen.get("status") == "success":
                g = gen["generated"]
                saved = self.instagram.save_calendar_item(
                    user_id=user_id,
                    title=g.get("hook") or str(a.get("topic"))[:80],
                    caption=a.get("caption") or g.get("caption") or "",
                    hashtags=g.get("hashtags") or [],
                    content_kind="REELS",
                    account_role=a.get("account_role", "brand"),
                    metadata={"video_script": g.get("video_script", []), "image_brief": g.get("image_brief", "")},
                )
                res = {"status": "success", "draft": saved, "generated": g}
            else:
                res = self.instagram.save_calendar_item(
                    user_id=user_id,
                    title=str(a.get("topic") or "Instagram Reel Draft")[:120],
                    caption=a.get("caption") or "",
                    content_kind="REELS",
                    account_role=a.get("account_role", "brand"),
                )
        elif t == "instagram_schedule_post":
            if str(a.get("account_role") or "").lower() == "personal":
                res = {
                    "status": "unsupported",
                    "code": "UNSUPPORTED_FOR_PERSONAL_ACCOUNT",
                    "message": "Personal Instagram accounts cannot auto-publish or schedule via Meta APIs. Save as draft for manual upload instead.",
                }
            else:
                res = self.instagram.save_calendar_item(
                    user_id=user_id,
                    title=a.get("title") or "Scheduled Instagram Post",
                    caption=a.get("caption") or "",
                    media_url=a.get("media_url") or "",
                    content_kind=a.get("content_kind", "REELS"),
                    account_role="brand",
                    scheduled_for=a.get("scheduled_for"),
                )
        elif t == "instagram_publish_post":
            item_id = str(a.get("item_id") or "").strip()
            if not item_id:
                items = [i for i in self.instagram.list_calendar_items(user_id) if i["publish_status"] in ("drafted", "scheduled", "awaiting_approval")]
                if not items:
                    res = {"status": "error", "message": "No prepared Instagram draft or scheduled item found to publish."}
                else:
                    res = self.instagram.publish_calendar_item(user_id, items[0]["id"], confirmed=confirmed or bool(a.get("confirmed")), account_id=a.get("account_id"))
            else:
                res = self.instagram.publish_calendar_item(user_id, item_id, confirmed=confirmed or bool(a.get("confirmed")), account_id=a.get("account_id"))
        elif t == "instagram_get_insights":
            if str(a.get("account_role") or "").lower() == "personal":
                res = {"status": "unsupported", "code": "UNSUPPORTED_FOR_PERSONAL_ACCOUNT", "message": "Meta Insights API requires an Instagram Business/Creator Professional account."}
            else:
                res = self.instagram.get_insights(user_id, period=a.get("period", "day"))
        elif t == "home_get_devices":
            res = {"status": "success", "devices": self.smart_home.list_devices(user_id, domain=a.get("domain"))}
        elif t == "home_get_device_state":
            res = self.smart_home.get_live_device_state(user_id, a.get("device", ""))
        elif t == "home_control_device":
            res = self.smart_home.control_device(user_id, a.get("device", ""), a.get("action", "toggle"), params=a.get("params"), source=source)
        elif t == "home_control_room":
            res = self.smart_home.control_room(user_id, a.get("room_name", "all"), target_type=a.get("target_type", "lights"), action=a.get("action", "turn_on"), params=a.get("params"), source=source)
        elif t == "home_get_rooms":
            res = {"status": "success", "rooms": self.smart_home.list_rooms(user_id)}
        elif t == "home_inspect_fan_compatibility":
            res = self.smart_home.inspect_fan_compatibility(user_id, fan_ref=a.get("device"))
        elif t == "automation_create":
            res = self.automation.create_rule(
                user_id=user_id,
                name=a.get("name", "Assistant Automation"),
                trigger_type=a.get("trigger_type", "schedule"),
                schedule=a.get("schedule"),
                actions=a.get("actions") or [],
                proposed_by_agent=bool(a.get("proposed_by_agent", True)),
            )
        elif t == "automation_update":
            if a.get("_run_rule_id"):
                res = self.automation.execute_rule(user_id, a["_run_rule_id"], ai_generator_fn=ai_generator_fn)
            else:
                res = self.automation.update_rule(user_id, a.get("rule_id", ""), a.get("patch") or {})
        elif t == "automation_disable":
            res = self.automation.update_rule(user_id, a.get("rule_id", ""), {"enabled": False})
        elif t == "automation_get_history":
            res = {
                "status": "success",
                "rules": self.automation.list_rules(user_id),
                "scheduled_posts": self.instagram.list_calendar_items(user_id),
                "history": self.store.list_action_history(user_id, limit=int(a.get("limit", 25))),
            }
        else:
            res = {"status": "error", "message": f"Unhandled tool '{t}'."}

        verified = bool(res.get("verified") or (t.startswith(("home_get", "instagram_get", "automation_get")) and res.get("status") == "success"))
        if t not in ("home_control_device", "instagram_publish_post"):
            self.store.log_action(
                user_id=user_id,
                source=source,
                tool_name=t,
                target_type=t.split("_", 1)[0],
                target_id=str(a.get("device") or a.get("room_name") or a.get("item_id") or a.get("rule_id") or ""),
                request_payload=a,
                result_payload=res,
                status=str(res.get("status") or "unknown"),
                verified=verified,
                error_message=str(res.get("message") or "") if res.get("status") in ("error", "failed", "unsupported") else "",
            )
        return res

    def handle_natural_command(
        self,
        user_id: int,
        text: str,
        source: str = "chat",
        mode: str = "normal",
        confirmed: bool = False,
        ai_generator_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Main unified entry for BOTH voice & chat across all modes and providers."""
        # Handle explicit Computer Use commands directly across Voice, Chat, Control Bar & Agent
        if self.computer_use is not None and source in ("chat", "voice", "control_bar", "agent"):
            low = str(text or "").strip().lower()
            cu_direct = bool(
                re.match(
                    r"^(?:show\s+(?:the\s+)?numbers|hide\s+(?:the\s+)?numbers|clear\s+numbers|click\s+(?:number\s+)?\d{1,2}|(?:open|launch|start)\s+(?:my\s+)?(?!https?://|www\.)[a-z0-9 ._+\-]{2,48}|(?:find|locate|point\s+to|highlight|show\s+me\s+where)\s+(?:the\s+)?[a-z0-9 _\-]+|scroll\s+(?:up|down)|stop\s+what\s+you(?:'| a)?re\s+doing)$",
                    low,
                )
            )
            if cu_direct and not any(tok in low for tok in (" and ", " in browser", " website", " url")):
                cu_res = self.computer_use.execute_command(
                    user_id=user_id,
                    command_text=text,
                    source=source,
                    confirmed=confirmed,
                )
                if cu_res.get("status") != "unsupported":
                    return {
                        "handled": True,
                        "source": source,
                        "mode": mode,
                        "tool_name": "computer_use_" + str(cu_res.get("action") or "command"),
                        "arguments": {"command": text},
                        "result": cu_res,
                        "status": cu_res.get("status", "unknown"),
                        "requires_confirmation": bool(cu_res.get("requires_confirmation")),
                        "verified": bool(cu_res.get("verified") or cu_res.get("status") in ("success", "preview", "stopped")),
                        "reply": cu_res.get("message") or cu_res.get("error") or f"Computer Use: {cu_res.get('status')}",
                    }

        intent = self.resolve_intent(user_id, text, ai_generator_fn=ai_generator_fn)
        if not intent:
            if self.universal is not None:
                u_out = self.universal.router.run_command(
                    user_id=user_id,
                    text=text,
                    source=source,
                    mode=mode,
                    confirmed=confirmed,
                    ai_generator_fn=ai_generator_fn,
                )
                if u_out.get("handled"):
                    return u_out
            return {"handled": False}
        t = intent["tool"]
        args = intent.get("args") or {}
        res = self.execute_tool(user_id, t, args, source=source, confirmed=confirmed, ai_generator_fn=ai_generator_fn)
        return {
            "handled": True,
            "source": source,
            "mode": mode,
            "tool_name": t,
            "arguments": redact_secrets(args),
            "result": res,
            "status": res.get("status", "unknown"),
            "requires_confirmation": bool(res.get("requires_confirmation")),
            "approval": res.get("approval"),
            "verified": bool(res.get("verified")),
            "reply": self._format_grounded_reply(t, res),
        }

    def _format_grounded_reply(self, tool_name: str, res: Dict[str, Any]) -> str:
        st = str(res.get("status") or "")
        if res.get("requires_confirmation"):
            apr = res.get("approval") or {}
            return f"Approval required before executing `{tool_name}`: {apr.get('title') or res.get('message')}. Open the Approval Center to approve or cancel."
        if st == "unsupported":
            return f"{res.get('message')}"
        if st in ("error", "failed"):
            return f"Action could not be completed ({tool_name}): {res.get('message') or 'Unknown error.'}"
        if tool_name == "home_get_device_state" and res.get("device"):
            d = res["device"]
            return f"{d['name']} ({d['external_entity_id']}) is currently **{res.get('verified_state')}** (available: {res.get('available')})."
        if tool_name == "instagram_create_caption" or tool_name == "instagram_generate_content":
            g = res.get("generated") or {}
            tags = " ".join("#" + str(x).lstrip("#") for x in (g.get("hashtags") or []))
            return f"**Instagram {res.get('content_kind', 'Content')} Draft ({res.get('account_role', 'brand')})**\n\n**Hook:** {g.get('hook', '')}\n\n**Caption:**\n{g.get('caption', '')}\n\n**Hashtags:** {tags}".strip()
        if tool_name == "automation_get_history":
            posts = res.get("scheduled_posts") or []
            sched = [p for p in posts if p.get("publish_status") in ("scheduled", "awaiting_approval")]
            if not sched:
                return "You have no scheduled Instagram posts right now. Create a draft or schedule one in Instagram Studio."
            lines = [f"- **{p['title']}** ({p['content_kind']}, {p['account_role']}) — Status: `{p['publish_status']}` · Scheduled: {p.get('scheduled_for') or p.get('calendar_date') or 'Unscheduled'}" for p in sched[:10]]
            return "**Scheduled & Pending Instagram Posts:**\n" + "\n".join(lines)
        return str(res.get("message") or f"{tool_name} completed ({st}).")
