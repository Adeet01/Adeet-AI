/**
 * Adeet AI — Unified Voice, Chat & Agent Command Engine + Tool Registry (Netlify Serverless)
 */

const { getValidAccessToken, listUserAccounts, resolveAccountCapabilities } = require("./oauth_common");
const {
  appendHistory,
  decideApproval,
  enqueueApproval,
  getAutomations,
  listApprovals,
  listCalendar,
  redactSecrets,
  saveAutomations,
  saveCalendar,
} = require("./advanced_store");
const {
  controlDevice,
  controlRoom,
  getDevices,
  getLiveDeviceState,
  getRooms,
  getSmartConfig,
  inspectFanCompatibility,
} = require("./smart_home_common");

const UNIFIED_TOOLS = {
  instagram_get_account: { description: "Inspect connected Personal & Brand Instagram accounts and capability matrix.", risk: "low" },
  instagram_create_caption: { description: "Generate Instagram caption and hashtags using user's AI key.", risk: "low" },
  instagram_generate_content: { description: "Generate full Instagram post/Reel plan and optionally save draft.", risk: "low" },
  instagram_create_video_draft: { description: "Create a Reel/video draft in Instagram Studio calendar.", risk: "low" },
  instagram_schedule_post: { description: "Schedule a Brand Instagram post/Reel (Personal blocked cleanly).", risk: "medium" },
  instagram_publish_post: { description: "Publish an Instagram Brand post/Reel with mandatory human approval.", risk: "high" },
  instagram_get_insights: { description: "Get Instagram Business/Creator insights (blocked for Personal).", risk: "low" },
  home_get_devices: { description: "List discovered Home Assistant devices.", risk: "low" },
  home_get_device_state: { description: "Check verified live state of a device.", risk: "low" },
  home_control_device: { description: "Control a device and verify live state post-command.", risk: "low" },
  home_control_room: { description: "Control all lights/fans in a room and verify resulting states.", risk: "medium" },
  home_get_rooms: { description: "List smart home rooms.", risk: "low" },
  home_inspect_fan_compatibility: { description: "Check IR/RF/Smart compatibility for remote-controlled fans.", risk: "low" },
  automation_create: { description: "Propose an automation rule (saved awaiting approval by default).", risk: "medium" },
  automation_update: { description: "Update an automation rule.", risk: "medium" },
  automation_disable: { description: "Disable an automation rule.", risk: "low" },
  automation_get_history: { description: "Get automation rules, scheduled posts, and action history.", risk: "low" },
};

async function buildContextSnapshot(store, uid) {
  const [igP, igB, haCfg, rooms, devs, rules, approvals] = await Promise.all([
    listUserAccounts(store, uid, "instagram_personal"),
    listUserAccounts(store, uid, "instagram"),
    getSmartConfig(store, uid, "home_assistant"),
    getRooms(store, uid),
    getDevices(store, uid),
    getAutomations(store, uid),
    listApprovals(store, uid, "pending"),
  ]);
  return {
    instagram: {
      my_instagram_connected: igP.length > 0,
      brand_instagram_connected: igB.length > 0,
    },
    ha_connected: Boolean(haCfg),
    rooms: rooms.map((r) => ({ id: r.id, name: r.name })),
    devices: devs.slice(0, 40).map((d) => ({ entity_id: d.external_entity_id, name: d.name, domain: d.domain, room_name: d.room_name, available: d.available })),
    automations: rules.slice(0, 25).map((r) => ({ id: r.id, name: r.name, enabled: r.enabled })),
    pending_approvals_count: approvals.length,
  };
}

async function resolveIntent(event, store, user, text, { allowAiClassifier = true } = {}) {
  const raw = String(text || "").trim();
  if (!raw) return null;
  const low = raw.toLowerCase();
  const ctx = await buildContextSnapshot(store, user.uid);

  const cues = [
    "light", "lights", "lamp", "bulb", "fan", "fans", "pankha", "batti", "smart home", "home assistant",
    "bedroom", "living room", "kitchen", "night mode", "brightness", "instagram", "reel", "reels", "caption",
    "hashtag", "scheduled post", "schedule a post", "content calendar", "automation", "automate", "remind me to approve",
  ];
  const hasDev = ctx.devices.some((d) => d.name && d.name.length >= 3 && low.includes(d.name.toLowerCase()));
  const hasRoom = ctx.rooms.some((r) => r.name && r.name.length >= 3 && low.includes(r.name.toLowerCase()));
  if (!hasDev && !hasRoom && !cues.some((c) => low.includes(c))) return null;

  if (allowAiClassifier) {
    try {
      const [{ generateChatResponse }, { getUserKeysStore, loadUserKeyVault }] = await Promise.all([
        import("./chat_core.mjs"),
        import("./user_keys.mjs"),
      ]);
      const keysStore = await getUserKeysStore();
      const userKeys = await loadUserKeyVault(keysStore, user.uid);
      const prompt =
        'Classify if the user wants one tool below. Return ONLY JSON: {"tool":"<name or null>","args":{}}.\n' +
        `Context: ${JSON.stringify(ctx)}\n` +
        `Tools: ${JSON.stringify(UNIFIED_TOOLS)}\n` +
        `Input: ${raw}`;
      const ai = await generateChatResponse({ message: prompt, mode: "normal" }, [], { userKeys });
      if (ai && ai.reply) {
        const s = ai.reply.indexOf("{");
        const e = ai.reply.lastIndexOf("}");
        if (s !== -1 && e > s) {
          const obj = JSON.parse(ai.reply.slice(s, e + 1));
          if (obj.tool && UNIFIED_TOOLS[obj.tool]) return { tool: obj.tool, args: obj.args || {} };
        }
      }
    } catch (_) {}
  }

  if (low.includes("night mode")) {
    return {
      tool: "home_control_room",
      args: { room_name: "all", target_type: "lights", action: "turn_off" },
    };
  }
  if (low.includes("scheduled post") || low.includes("content calendar")) {
    return { tool: "automation_get_history", args: {} };
  }
  if (low.includes("instagram") || low.includes("reel") || low.includes("caption")) {
    const role = (low.includes("personal") || low.includes("my instagram")) ? "personal" : "brand";
    if (low.includes("reel")) return { tool: "instagram_create_video_draft", args: { topic: raw, account_role: role } };
    if (low.includes("caption")) return { tool: "instagram_create_caption", args: { topic: raw, account_role: role } };
    if (low.includes("insight")) return { tool: "instagram_get_insights", args: { account_role: role } };
    return { tool: "instagram_get_account", args: {} };
  }
  if (low.includes("fan") || low.includes("pankha")) {
    const fans = ctx.devices.filter((d) => d.domain === "fan");
    const target = fans.find((f) => low.includes(f.name.toLowerCase())) || fans[0];
    if (low.includes("running") || low.includes("status") || low.includes("is my fan")) {
      return { tool: "home_get_device_state", args: { device: target ? target.entity_id : "fan" } };
    }
    if (low.includes("compatib") || low.includes("remote")) {
      return { tool: "home_inspect_fan_compatibility", args: { device: target ? target.entity_id : "" } };
    }
    const act = /(off|band|stop|shut)/.test(low) ? "turn_off" : (/(on|chalu|start)/.test(low) ? "turn_on" : "");
    if (act) return { tool: "home_control_device", args: { device: target ? target.entity_id : "fan", action: act } };
  }
  if (/(light|lights|batti|lamp|bulb)/.test(low)) {
    const act = /(off|band|switch off|shut)/.test(low) ? "turn_off" : (/(on|chalu|turn on)/.test(low) ? "turn_on" : "");
    if (act && /(all lights|every light)/.test(low)) {
      return { tool: "home_control_room", args: { room_name: "all", target_type: "lights", action: act } };
    }
    const rm = ctx.rooms.find((r) => low.includes(r.name.toLowerCase()));
    if (rm && act) return { tool: "home_control_room", args: { room_name: rm.name, target_type: "lights", action: act } };
    for (const rn of ["bedroom", "living room", "kitchen", "office"]) {
      if (low.includes(rn) && act) return { tool: "home_control_room", args: { room_name: rn, target_type: "lights", action: act } };
    }
  }
  return null;
}

async function executeUnifiedTool(event, store, user, toolName, args = {}, { source = "chat", confirmed = false } = {}) {
  if (!UNIFIED_TOOLS[toolName]) return { status: "error", message: `Unknown tool: ${toolName}` };
  let res;

  if (toolName === "instagram_get_account") {
    const [p, b] = await Promise.all([listUserAccounts(store, user.uid, "instagram_personal"), listUserAccounts(store, user.uid, "instagram")]);
    res = { status: "success", my_instagram: p, brand_instagram: b };
  } else if (toolName === "instagram_create_caption" || toolName === "instagram_generate_content") {
    try {
      const [{ generateChatResponse }, { getUserKeysStore, loadUserKeyVault }] = await Promise.all([
        import("./chat_core.mjs"),
        import("./user_keys.mjs"),
      ]);
      const keysStore = await getUserKeysStore();
      const userKeys = await loadUserKeyVault(keysStore, user.uid);
      const role = args.account_role === "personal" ? "personal" : "brand";
      const ai = await generateChatResponse({
        message: `Generate an Instagram caption & 10 hashtags for ${role} account about: ${args.topic}`,
        mode: "creative",
      }, [], { userKeys });
      res = { status: "success", account_role: role, caption: ai.reply, provider: ai.provider };
    } catch (aiErr) {
      res = { status: "error", code: aiErr.code || "AI_PROVIDER_UNAVAILABLE", message: aiErr.message || "Configure your AI key in Settings." };
    }
  } else if (toolName === "instagram_create_video_draft") {
    const items = await listCalendar(store, user.uid);
    const entry = {
      id: `igc_${Date.now()}`,
      account_role: args.account_role === "personal" ? "personal" : "brand",
      platform: "instagram",
      content_kind: "REELS",
      title: String(args.topic || "Reel Draft").slice(0, 120),
      caption: String(args.caption || ""),
      publish_status: "drafted",
      created_at: new Date().toISOString(),
    };
    items.unshift(entry);
    await saveCalendar(store, user.uid, items);
    res = { status: "success", draft: entry, message: `Saved Instagram Reel draft '${entry.title}'.` };
  } else if (toolName === "instagram_schedule_post") {
    if (args.account_role === "personal") {
      res = { status: "unsupported", code: "UNSUPPORTED_FOR_PERSONAL_ACCOUNT", message: "Personal Instagram accounts cannot schedule auto-publishing via Meta API." };
    } else {
      const items = await listCalendar(store, user.uid);
      const entry = {
        id: `igc_${Date.now()}`,
        account_role: "brand",
        platform: "instagram",
        content_kind: String(args.content_kind || "REELS"),
        title: String(args.title || "Scheduled Post").slice(0, 140),
        caption: String(args.caption || ""),
        media_url: String(args.media_url || ""),
        scheduled_for: String(args.scheduled_for || ""),
        publish_status: "scheduled",
        created_at: new Date().toISOString(),
      };
      items.unshift(entry);
      await saveCalendar(store, user.uid, items);
      res = { status: "success", item: entry };
    }
  } else if (toolName === "instagram_publish_post") {
    res = { status: "confirmation_required", requires_confirmation: true, message: "Use Instagram Studio -> Approval Center to approve & publish to Meta Graph API." };
  } else if (toolName === "instagram_get_insights") {
    if (args.account_role === "personal") {
      res = { status: "unsupported", code: "UNSUPPORTED_FOR_PERSONAL_ACCOUNT", message: "Meta Insights API requires a Business/Creator account." };
    } else {
      const b = await listUserAccounts(store, user.uid, "instagram");
      if (!b.length) res = { status: "error", message: "No Brand Instagram account connected." };
      else {
        const caps = resolveAccountCapabilities("instagram", b[0].profile || {});
        if (!caps.can_read_insights) res = { status: "unsupported", message: caps.requires_professional_notice };
        else {
          const tok = await getValidAccessToken(store, user.uid, b[0].id);
          const igUid = (b[0].profile && (b[0].profile.ig_user_id || b[0].profile.external_account_id)) || "";
          const r = await fetch(`https://graph.facebook.com/v19.0/${igUid}/insights?metric=impressions,reach,profile_views&period=day&access_token=${encodeURIComponent(tok.accessToken)}`);
          const j = await r.json().catch(() => ({}));
          res = r.ok ? { status: "success", insights: j.data || [] } : { status: "error", message: (j.error && j.error.message) || "Insights fetch failed." };
        }
      }
    }
  } else if (toolName === "home_get_devices") {
    res = { status: "success", devices: await getDevices(store, user.uid) };
  } else if (toolName === "home_get_device_state") {
    res = await getLiveDeviceState(store, user.uid, args.device || "");
  } else if (toolName === "home_control_device") {
    res = await controlDevice(store, user.uid, args.device || "", args.action || "toggle", args.params || {}, source);
  } else if (toolName === "home_control_room") {
    res = await controlRoom(store, user.uid, args.room_name || "all", args.target_type || "lights", args.action || "turn_on", args.params || {}, source);
  } else if (toolName === "home_get_rooms") {
    res = { status: "success", rooms: await getRooms(store, user.uid) };
  } else if (toolName === "home_inspect_fan_compatibility") {
    res = await inspectFanCompatibility(store, user.uid, args.device || null);
  } else if (toolName === "automation_create") {
    const rules = await getAutomations(store, user.uid);
    const rule = {
      id: `aut_${Date.now()}`,
      name: String(args.name || "Proposed Automation").slice(0, 140),
      trigger_type: String(args.trigger_type || "schedule"),
      schedule: args.schedule || { time: "22:00", frequency: "daily" },
      actions: Array.isArray(args.actions) ? redactSecrets(args.actions) : [],
      requires_approval: true,
      approved_by_user: false,
      enabled: false,
      proposed_by_agent: true,
      created_at: new Date().toISOString(),
    };
    rules.unshift(rule);
    await saveAutomations(store, user.uid, rules);
    const apr = await enqueueApproval(store, user.uid, { action_type: "automation_enable", target_id: rule.id, title: `Approve Automation: ${rule.name}`, preview: rule, risk_level: "medium", requested_by: "agent" });
    res = { status: "confirmation_required", requires_confirmation: true, rule, approval: apr };
  } else if (toolName === "automation_disable") {
    const rules = await getAutomations(store, user.uid);
    const r = rules.find((x) => x.id === args.rule_id);
    if (!r) res = { status: "error", message: "Automation rule not found." };
    else { r.enabled = false; await saveAutomations(store, user.uid, rules); res = { status: "success", rule: r }; }
  } else if (toolName === "automation_get_history") {
    const [rules, calendar] = await Promise.all([getAutomations(store, user.uid), listCalendar(store, user.uid)]);
    res = { status: "success", rules, scheduled_posts: calendar };
  } else {
    res = { status: "error", message: `Unsupported tool '${toolName}'.` };
  }

  if (toolName !== "home_control_device") {
    await appendHistory(store, user.uid, {
      source,
      tool_name: toolName,
      target_type: toolName.split("_")[0],
      target_id: String(args.device || args.room_name || args.rule_id || ""),
      request: args,
      result: res,
      status: res.status || "unknown",
      verified: Boolean(res.verified || (toolName.includes("_get_") && res.status === "success")),
      error_message: res.status === "error" || res.status === "unsupported" ? (res.message || "") : "",
    });
  }
  return res;
}

module.exports = {
  UNIFIED_TOOLS,
  buildContextSnapshot,
  executeUnifiedTool,
  resolveIntent,
};
