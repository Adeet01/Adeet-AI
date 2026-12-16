/**
 * Netlify Serverless Function: Unified Voice & Chat Command Engine + Tool Registry
 */

const { getStoreAdapter, jsonResp, preflightResp, verifyCaller } = require("../lib/oauth_common");
const { checkUserRateLimit } = require("../lib/advanced_store");
const { UNIFIED_TOOLS, executeUnifiedTool, resolveIntent } = require("../lib/command_tools");

exports.handler = async (event) => {
  if (event.httpMethod === "OPTIONS") return preflightResp();
  const user = await verifyCaller(event);
  if (!user) return jsonResp(401, { status: "error", code: "AUTH_REQUIRED", message: "Authentication required." });

  const store = await getStoreAdapter(event);
  const method = (event.httpMethod || "GET").toUpperCase();
  if (method === "GET") {
    return jsonResp(200, { status: "success", tools: UNIFIED_TOOLS });
  }
  if (method !== "POST") return jsonResp(405, { status: "error", message: "Method not allowed." });

  const rl = await checkUserRateLimit(store, user.uid, "cmd", 40, 60);
  if (!rl.allowed) return jsonResp(429, { status: "error", code: "RATE_LIMITED", message: "Command rate limit exceeded." });

  let body = {};
  try { body = JSON.parse(event.body || "{}"); } catch (_) {}

  if (body.tool_name) {
    const res = await executeUnifiedTool(event, store, user, body.tool_name, body.arguments || body.args || {}, {
      source: body.source || "agent",
      confirmed: Boolean(body.confirmed),
    });
    return jsonResp(res.requires_confirmation ? 202 : (res.status === "unsupported" ? 403 : (res.status === "error" ? 400 : 200)), res);
  }

  const text = String(body.text || body.message || "").trim();
  if (!text) return jsonResp(400, { status: "error", message: "Provide text or tool_name." });
  const intent = await resolveIntent(event, store, user, text, { allowAiClassifier: body.use_ai_classifier !== false });
  if (!intent) return jsonResp(200, { status: "success", handled: false });

  const res = await executeUnifiedTool(event, store, user, intent.tool, intent.args || {}, {
    source: body.source || "chat",
    confirmed: Boolean(body.confirmed),
  });
  return jsonResp(res.requires_confirmation ? 202 : (res.status === "unsupported" ? 403 : 200), {
    status: res.status || "success",
    handled: true,
    tool_name: intent.tool,
    arguments: intent.args,
    result: res,
    requires_confirmation: Boolean(res.requires_confirmation),
    approval: res.approval || null,
    verified: Boolean(res.verified),
    reply: res.message || res.caption || `${intent.tool}: ${res.status}`,
  });
};
