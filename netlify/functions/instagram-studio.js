/**
 * Netlify Serverless Function: Instagram AI Manager & Studio API
 * Supports dual isolated accounts:
 *   - My Instagram (Personal: draft/caption/hashtag/Reel prep, transparent unsupported notice)
 *   - Adeet AI Instagram (Brand Professional: Meta Graph container publishing gated by approval, insights, comments, calendar)
 */

const crypto = require("crypto");
const {
  getStoreAdapter,
  getValidAccessToken,
  jsonResp,
  listUserAccounts,
  preflightResp,
  resolveAccountCapabilities,
  verifyCaller,
} = require("../lib/oauth_common");
const {
  appendHistory,
  appendIntegrationEvent,
  checkUserRateLimit,
  decideApproval,
  enqueueApproval,
  listApprovals,
  listCalendar,
  saveCalendar,
} = require("../lib/advanced_store");

const GRAPH_BASE = "https://graph.facebook.com/v19.0";

function parseStudioPath(event) {
  const raw = String((event && (event.rawUrl || event.path)) || "");
  let pathname = raw;
  try { if (raw.startsWith("http")) pathname = new URL(raw).pathname; } catch (_) {}
  pathname = pathname
    .replace(/^\/\.netlify\/functions\/instagram-studio/, "")
    .replace(/^\/api\/studio\/instagram/, "");
  return "/" + pathname.replace(/^\/+|\/+$/g, "");
}

function classifyPersonalAndBrand(accts) {
  const personal = [];
  const brand = [];
  for (const a of accts || []) {
    if (a.platform === "instagram_personal") {
      personal.push(a);
    } else if (a.platform === "instagram") {
      const caps = resolveAccountCapabilities("instagram", a.profile || {});
      if (caps.account_role === "personal") personal.push(a);
      else brand.push(a);
    }
  }
  return {
    my_instagram: {
      platform: "instagram_personal",
      title: "My Instagram (Personal)",
      connected: personal.length > 0,
      accounts: personal,
      capabilities: resolveAccountCapabilities("instagram_personal", personal[0] ? personal[0].profile : {}),
    },
    brand_instagram: {
      platform: "instagram",
      title: "Adeet AI Instagram (Brand / Professional)",
      connected: brand.length > 0,
      accounts: brand,
      capabilities: resolveAccountCapabilities("instagram", brand[0] ? brand[0].profile : { account_type: "BUSINESS_OR_CREATOR", ig_user_id: "pending" }),
    },
  };
}

async function resolveBrandToken(store, uid, accountId = null) {
  const accts = await listUserAccounts(store, uid, "instagram");
  if (!accts.length) {
    return { error: "No Adeet AI Instagram (Professional) account connected.", code: "NO_BRAND_IG_ACCOUNT", status: 400 };
  }
  const picked = accountId ? accts.find((a) => a.id === accountId) : accts[0];
  if (!picked) return { error: "Selected Instagram account not found for this user.", code: "ACCOUNT_NOT_FOUND", status: 404 };
  const caps = resolveAccountCapabilities("instagram", picked.profile || {});
  if (!caps.can_publish) {
    return {
      error: caps.requires_professional_notice || "Instagram Professional account required.",
      code: "UNSUPPORTED_FOR_PERSONAL_ACCOUNT",
      status: 403,
    };
  }
  const tok = await getValidAccessToken(store, uid, picked.id);
  if (tok.error) return { error: tok.error, code: "TOKEN_UNAVAILABLE", status: 400 };
  const igUid = (picked.profile && (picked.profile.ig_user_id || picked.profile.external_account_id)) || "";
  if (!igUid) return { error: "Instagram Business user ID missing from profile.", code: "MISSING_IG_UID", status: 400 };
  return { accessToken: tok.accessToken, account: picked, igUserId: igUid };
}

exports.handler = async (event) => {
  if (event.httpMethod === "OPTIONS") return preflightResp();
  const user = await verifyCaller(event);
  if (!user) {
    return jsonResp(401, { status: "error", code: "AUTH_REQUIRED", message: "Authentication required." });
  }

  const store = await getStoreAdapter(event);
  const route = parseStudioPath(event);
  const method = (event.httpMethod || "GET").toUpperCase();
  const qs = event.queryStringParameters || {};
  let body = {};
  try { body = JSON.parse(event.body || "{}"); } catch (_) {}

  try {
    if (method === "GET" && (route === "/overview" || route === "/")) {
      const [igPers, igBrand, calendar, approvals] = await Promise.all([
        listUserAccounts(store, user.uid, "instagram_personal"),
        listUserAccounts(store, user.uid, "instagram"),
        listCalendar(store, user.uid),
        listApprovals(store, user.uid, "pending"),
      ]);
      const dual = classifyPersonalAndBrand([...igPers, ...igBrand]);
      return jsonResp(200, {
        status: "success",
        my_instagram: dual.my_instagram,
        brand_instagram: dual.brand_instagram,
        calendar,
        pending_approvals: approvals.filter((a) => String(a.action_type || "").startsWith("instagram")),
      });
    }

    if (method === "POST" && route === "/generate") {
      const rl = await checkUserRateLimit(store, user.uid, "ig_gen", 20, 60);
      if (!rl.allowed) return jsonResp(429, { status: "error", code: "RATE_LIMITED", message: "Too many generation requests." });

      const topic = String(body.topic || "").trim();
      const kind = String(body.content_kind || "REELS").trim().toUpperCase();
      const role = String(body.account_role || "brand").toLowerCase() === "personal" ? "personal" : "brand";
      if (!topic) return jsonResp(400, { status: "error", message: "Provide a topic to generate Instagram content." });

      const [{ generateChatResponse }, { getUserKeysStore, loadUserKeyVault }] = await Promise.all([
        import("../lib/chat_core.mjs"),
        import("../lib/user_keys.mjs"),
      ]);
      const keysStore = await getUserKeysStore();
      const userKeys = await loadUserKeyVault(keysStore, user.uid);
      const prompt =
        "Return ONLY valid JSON with keys: hook, caption, hashtags (array of 8-15 tags without #), image_brief, video_script (array of {scene, visual, narration, duration_sec}), alt_text, posting_notes.\n" +
        `Account mode: ${role === "personal" ? "Personal (My Instagram - manual upload)" : "Brand (Adeet AI Professional)"}\n` +
        `Format: ${kind}\nTone: ${body.tone || "modern, authentic"}\nAudience: ${body.audience || "developers & creators"}\nCTA: ${body.cta || "Try Adeet AI"}\nTopic: ${topic}\n`;
      let aiRes;
      try {
        aiRes = await generateChatResponse({ message: prompt, mode: "creative" }, [], { userKeys });
      } catch (aiErr) {
        return jsonResp(aiErr.statusCode || 400, {
          status: "error",
          code: aiErr.code || "AI_PROVIDER_UNAVAILABLE",
          message: aiErr.message || "Configure your Gemini, Groq, or OpenAI API key in Settings to generate real Instagram content.",
        });
      }
      let generated = {};
      const txt = String(aiRes.reply || "");
      try {
        const s = txt.indexOf("{");
        const e = txt.lastIndexOf("}");
        if (s !== -1 && e > s) generated = JSON.parse(txt.slice(s, e + 1));
      } catch (_) {}
      if (!generated || !generated.caption) {
        generated = {
          hook: topic.slice(0, 100),
          caption: txt.slice(0, 2200),
          hashtags: ["AdeetAI", "AI", "Automation"],
          image_brief: `Visual editorial frame focused on ${topic}`,
          video_script: [],
          alt_text: topic.slice(0, 180),
          posting_notes: "Generated via active AI provider.",
        };
      }
      return jsonResp(200, {
        status: "success",
        provider: aiRes.provider,
        model: aiRes.model,
        account_role: role,
        content_kind: kind,
        generated,
      });
    }

    if (route === "/calendar" && method === "GET") {
      const items = await listCalendar(store, user.uid);
      const role = qs.account_role ? String(qs.account_role).toLowerCase() : null;
      return jsonResp(200, { status: "success", items: role ? items.filter((i) => i.account_role === role) : items });
    }

    if (route === "/calendar" && method === "POST") {
      const title = String(body.title || "").trim().slice(0, 180);
      if (!title) return jsonResp(400, { status: "error", message: "Title is required." });
      const role = String(body.account_role || "brand").toLowerCase() === "personal" ? "personal" : "brand";
      const items = await listCalendar(store, user.uid);
      const id = String(body.id || "").trim() || `igc_${crypto.randomBytes(6).toString("hex")}`;
      const nowIso = new Date().toISOString();
      const entry = {
        id,
        account_id: String(body.account_id || ""),
        account_role: role,
        platform: "instagram",
        content_kind: String(body.content_kind || "REELS").toUpperCase(),
        title,
        caption: String(body.caption || "").slice(0, 2200),
        hashtags: Array.isArray(body.hashtags) ? body.hashtags.map((h) => String(h).trim().replace(/^#/, "")).filter(Boolean).slice(0, 30) : [],
        media_url: String(body.media_url || "").slice(0, 800),
        media_path: String(body.media_path || "").slice(0, 500),
        calendar_date: String(body.calendar_date || "").slice(0, 20),
        scheduled_for: body.scheduled_for ? String(body.scheduled_for).slice(0, 40) : "",
        approval_id: "",
        publish_status: body.scheduled_for && role === "brand" ? "scheduled" : "drafted",
        external_post_id: "",
        error_message: role === "personal" && body.scheduled_for ? "Personal accounts require manual posting; saved as reminder draft." : "",
        updated_at: nowIso,
      };
      const idx = items.findIndex((x) => x.id === id);
      if (idx >= 0) items[idx] = Object.assign({}, items[idx], entry);
      else items.unshift(Object.assign({ created_at: nowIso }, entry));
      await saveCalendar(store, user.uid, items);
      return jsonResp(200, { status: "success", item: idx >= 0 ? items[idx] : items[0] });
    }

    const delCalMatch = route.match(/^\/calendar\/([^/]+)$/);
    if (delCalMatch && method === "DELETE") {
      const items = await listCalendar(store, user.uid);
      const next = items.filter((x) => x.id !== delCalMatch[1]);
      if (next.length === items.length) return jsonResp(404, { status: "error", message: "Item not found." });
      await saveCalendar(store, user.uid, next);
      return jsonResp(200, { status: "success", deleted: delCalMatch[1] });
    }

    const submitMatch = route.match(/^\/calendar\/([^/]+)\/submit-approval$/);
    if (submitMatch && method === "POST") {
      const items = await listCalendar(store, user.uid);
      const item = items.find((x) => x.id === submitMatch[1]);
      if (!item) return jsonResp(404, { status: "error", message: "Calendar item not found." });
      if (item.account_role === "personal") {
        item.publish_status = "unsupported";
        item.error_message = "Direct publishing is unsupported for Personal Instagram accounts by Meta policy.";
        await saveCalendar(store, user.uid, items);
        return jsonResp(403, { status: "unsupported", code: "UNSUPPORTED_FOR_PERSONAL_ACCOUNT", message: item.error_message });
      }
      const apr = await enqueueApproval(store, user.uid, {
        action_type: "instagram_publish",
        target_id: item.id,
        title: `Publish Instagram ${item.content_kind}: ${item.title}`,
        preview: { account_role: item.account_role, media_url: item.media_url, caption: item.caption.slice(0, 400), scheduled_for: item.scheduled_for },
        risk_level: "high",
        requested_by: "instagram_studio",
      });
      item.approval_id = apr.id;
      item.publish_status = "awaiting_approval";
      await saveCalendar(store, user.uid, items);
      return jsonResp(202, { status: "confirmation_required", requires_confirmation: true, approval: apr, item });
    }

    if (route === "/publish" && method === "POST") {
      const rl = await checkUserRateLimit(store, user.uid, "ig_pub", 10, 60);
      if (!rl.allowed) return jsonResp(429, { status: "error", code: "RATE_LIMITED", message: "Publishing rate limit reached." });

      const itemId = String(body.item_id || "").trim();
      const items = await listCalendar(store, user.uid);
      const item = itemId ? items.find((x) => x.id === itemId) : null;
      const role = item ? item.account_role : (String(body.account_role || "brand").toLowerCase() === "personal" ? "personal" : "brand");
      if (role === "personal") {
        if (item) { item.publish_status = "unsupported"; await saveCalendar(store, user.uid, items); }
        return jsonResp(403, {
          status: "unsupported",
          code: "UNSUPPORTED_FOR_PERSONAL_ACCOUNT",
          message: "Meta prohibits direct API publishing on Personal Instagram accounts. Connect a Brand Professional account or post manually.",
        });
      }

      let isApproved = Boolean(body.confirmed);
      if (!isApproved && item && item.approval_id) {
        const allApr = await listApprovals(store, user.uid);
        const found = allApr.find((a) => a.id === item.approval_id);
        isApproved = Boolean(found && found.status === "approved");
      }
      if (!isApproved) {
        if (item) {
          const apr = await enqueueApproval(store, user.uid, {
            action_type: "instagram_publish",
            target_id: item.id,
            title: `Publish Instagram ${item.content_kind}: ${item.title}`,
            preview: { media_url: item.media_url, caption: item.caption.slice(0, 400) },
            risk_level: "high",
          });
          item.approval_id = apr.id;
          item.publish_status = "awaiting_approval";
          await saveCalendar(store, user.uid, items);
          return jsonResp(202, { status: "confirmation_required", requires_confirmation: true, approval: apr });
        }
        return jsonResp(202, {
          status: "confirmation_required",
          requires_confirmation: true,
          preview: { media_url: body.media_url || "", caption: String(body.caption || "").slice(0, 400) },
          message: "Human approval is required before publishing to Instagram.",
        });
      }

      const mediaUrl = (item ? item.media_url : body.media_url) || "";
      if (!/^https?:\/\//i.test(mediaUrl)) {
        return jsonResp(400, { status: "error", message: "Official Instagram Graph API requires a publicly reachable HTTPS media_url." });
      }
      const brandAuth = await resolveBrandToken(store, user.uid, body.account_id || (item && item.account_id));
      if (brandAuth.error) return jsonResp(brandAuth.status || 400, { status: "error", code: brandAuth.code, message: brandAuth.error });

      const captionText = item ? `${item.caption}${item.hashtags && item.hashtags.length ? "\n\n" + item.hashtags.map((h) => "#" + h).join(" ") : ""}` : String(body.caption || "");
      const kind = ((item ? item.content_kind : body.media_kind) || "PHOTO").toUpperCase();
      const isReel = kind === "REEL" || kind === "REELS" || kind === "VIDEO";

      const cForm = new URLSearchParams({ caption: captionText.slice(0, 2200), access_token: brandAuth.accessToken });
      if (isReel) { cForm.set("media_type", "REELS"); cForm.set("video_url", mediaUrl); }
      else { cForm.set("image_url", mediaUrl); }

      const cResp = await fetch(`${GRAPH_BASE}/${brandAuth.igUserId}/media`, { method: "POST", body: cForm });
      const cJson = await cResp.json().catch(() => ({}));
      if (!cResp.ok || !cJson.id) {
        if (item) { item.publish_status = "failed"; item.error_message = JSON.stringify(cJson).slice(0, 220); await saveCalendar(store, user.uid, items); }
        await appendHistory(store, user.uid, { source: "instagram_studio", tool_name: "instagram_publish_post", target_type: "instagram_brand", target_id: itemId || brandAuth.igUserId, status: "failed", verified: false, error_message: (cJson.error && cJson.error.message) || `HTTP ${cResp.status}` });
        return jsonResp(400, { status: "error", message: (cJson.error && cJson.error.message) || `Instagram container error (${cResp.status})` });
      }

      const pForm = new URLSearchParams({ creation_id: cJson.id, access_token: brandAuth.accessToken });
      const pResp = await fetch(`${GRAPH_BASE}/${brandAuth.igUserId}/media_publish`, { method: "POST", body: pForm });
      const pJson = await pResp.json().catch(() => ({}));
      if (!pResp.ok || !pJson.id) {
        if (item) { item.publish_status = "failed"; item.error_message = (pJson.error && pJson.error.message) || `HTTP ${pResp.status}`; await saveCalendar(store, user.uid, items); }
        return jsonResp(400, { status: "error", container_id: cJson.id, message: (pJson.error && pJson.error.message) || "Instagram publish rejected." });
      }

      if (item) {
        item.publish_status = "published";
        item.external_post_id = pJson.id;
        item.error_message = "";
        await saveCalendar(store, user.uid, items);
      }
      await appendHistory(store, user.uid, { source: "instagram_studio", tool_name: "instagram_publish_post", target_type: "instagram_brand", target_id: pJson.id, status: "success", verified: true, result: { id: pJson.id, container_id: cJson.id } });
      await appendIntegrationEvent(store, user.uid, "instagram", "post_published", "info", { id: pJson.id });
      return jsonResp(200, { status: "success", id: pJson.id, container_id: cJson.id });
    }

    if (route === "/insights" && method === "GET") {
      if (qs.account_role === "personal") {
        return jsonResp(403, { status: "unsupported", code: "UNSUPPORTED_FOR_PERSONAL_ACCOUNT", message: "Instagram Insights API requires a Business or Creator Professional account." });
      }
      const brandAuth = await resolveBrandToken(store, user.uid, qs.account_id);
      if (brandAuth.error) return jsonResp(brandAuth.status || 400, { status: "error", code: brandAuth.code, message: brandAuth.error });
      const r = await fetch(`${GRAPH_BASE}/${brandAuth.igUserId}/insights?metric=impressions,reach,profile_views&period=${encodeURIComponent(qs.period || "day")}&access_token=${encodeURIComponent(brandAuth.accessToken)}`);
      const j = await r.json().catch(() => ({}));
      if (!r.ok) return jsonResp(r.status, { status: "error", message: (j.error && j.error.message) || "Instagram Insights fetch failed." });
      return jsonResp(200, { status: "success", insights: j.data || [] });
    }

    if (route === "/media" && method === "GET") {
      if (qs.account_role === "personal") {
        const accts = await listUserAccounts(store, user.uid, "instagram_personal");
        if (!accts.length) return jsonResp(400, { status: "error", message: "No Personal Instagram account connected." });
        return jsonResp(200, {
          status: "success",
          account: accts[0],
          media: [],
          note: "Official Meta Graph media publishing & full feed sync require a Business/Creator account; Personal workspace stores your local drafts and caption prep safely.",
        });
      }
      const brandAuth = await resolveBrandToken(store, user.uid, qs.account_id);
      if (brandAuth.error) return jsonResp(brandAuth.status || 400, { status: "error", code: brandAuth.code, message: brandAuth.error });
      const r = await fetch(`${GRAPH_BASE}/${brandAuth.igUserId}/media?fields=id,caption,media_type,media_url,permalink,timestamp,like_count,comments_count&limit=15&access_token=${encodeURIComponent(brandAuth.accessToken)}`);
      const j = await r.json().catch(() => ({}));
      if (!r.ok) return jsonResp(r.status, { status: "error", message: (j.error && j.error.message) || "Instagram media fetch failed." });
      return jsonResp(200, { status: "success", account: brandAuth.account, media: j.data || [] });
    }

    if (route === "/comments" && method === "GET") {
      const mediaId = String(qs.media_id || "").trim();
      if (!mediaId) return jsonResp(400, { status: "error", message: "media_id is required." });
      const brandAuth = await resolveBrandToken(store, user.uid, qs.account_id);
      if (brandAuth.error) return jsonResp(brandAuth.status || 400, { status: "error", code: brandAuth.code, message: brandAuth.error });
      const r = await fetch(`${GRAPH_BASE}/${mediaId}/comments?fields=id,text,username,timestamp,like_count&limit=25&access_token=${encodeURIComponent(brandAuth.accessToken)}`);
      const j = await r.json().catch(() => ({}));
      if (!r.ok) return jsonResp(r.status, { status: "error", message: (j.error && j.error.message) || "Comments fetch failed." });
      return jsonResp(200, { status: "success", media_id: mediaId, comments: j.data || [] });
    }

    if (route === "/comments/reply" && method === "POST") {
      if (String(body.account_role || "brand").toLowerCase() === "personal") {
        return jsonResp(403, { status: "unsupported", code: "UNSUPPORTED_FOR_PERSONAL_ACCOUNT", message: "Personal accounts cannot post live replies via API.", draft_reply: String(body.message || "") });
      }
      if (!body.confirmed) {
        return jsonResp(202, { status: "confirmation_required", requires_confirmation: true, preview: { comment_id: body.comment_id, reply: String(body.message || "").slice(0, 300) }, message: "Confirm comment reply." });
      }
      const brandAuth = await resolveBrandToken(store, user.uid, body.account_id);
      if (brandAuth.error) return jsonResp(brandAuth.status || 400, { status: "error", code: brandAuth.code, message: brandAuth.error });
      const form = new URLSearchParams({ message: String(body.message || "").slice(0, 2200), access_token: brandAuth.accessToken });
      const r = await fetch(`${GRAPH_BASE}/${encodeURIComponent(body.comment_id || "")}/replies`, { method: "POST", body: form });
      const j = await r.json().catch(() => ({}));
      if (!r.ok || !j.id) return jsonResp(r.status, { status: "error", message: (j.error && j.error.message) || "Reply failed." });
      await appendHistory(store, user.uid, { source: "instagram_studio", tool_name: "instagram_reply_comment", target_type: "comment", target_id: body.comment_id, status: "success", verified: true });
      return jsonResp(200, { status: "success", id: j.id });
    }

    if (route === "/approvals/decide" && method === "POST") {
      const apr = await decideApproval(store, user.uid, body.approval_id, Boolean(body.approve), body.note || "");
      if (!apr) return jsonResp(404, { status: "error", message: "Approval item not found." });
      return jsonResp(200, { status: "success", approval: apr });
    }

    return jsonResp(404, { status: "error", message: `Unknown Instagram Studio route: ${route}` });
  } catch (e) {
    return jsonResp(500, { status: "error", message: e.message || "Instagram Studio server error." });
  }
};
