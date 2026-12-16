/**
 * Netlify Serverless Function v2: Chat Completion API (/api/chat)
 */

import {
  generateChatResponse,
  getChatsStore,
  jsonResponse,
  loadUserChats,
  preflightResponse,
  upsertChatTurn,
  verifyWebCaller,
} from "../lib/chat_core.mjs";
import { getUserKeysStore, loadUserKeyVault } from "../lib/user_keys.mjs";

export default async (req) => {
  if (req.method === "OPTIONS") return preflightResponse();
  if (req.method !== "POST") {
    return jsonResponse(405, { status: "error", message: "Method not allowed. Use POST /api/chat." });
  }

  const user = await verifyWebCaller(req);
  if (!user) {
    return jsonResponse(401, { status: "error", code: "AUTH_REQUIRED", message: "Authentication required." });
  }

  let body = {};
  try {
    body = await req.json();
  } catch (_) {
    return jsonResponse(400, { status: "error", message: "Invalid JSON request body." });
  }

  const chatId = String(body.chat_id || body.conversation_id || "").trim() || `conv_${Date.now()}`;

  try {
    const store = await getChatsStore();
    const existingChats = await loadUserChats(store, user.uid);
    const existingConv = existingChats.find((c) => c.id === chatId && !c.deleted_at);
    const historyFromStore = existingConv && Array.isArray(existingConv.messages) ? existingConv.messages : [];

    const keysStore = await getUserKeysStore();
    const userKeys = await loadUserKeyVault(keysStore, user.uid);
    const hasKey = ["gemini", "groq", "openai"].some((p) => userKeys.keys && userKeys.keys[p] && userKeys.keys[p].api_key && !(userKeys.disabled && userKeys.disabled[p]));
    if (hasKey && body.enable_commands !== false) {
      try {
        const [{ default: oauthCommon }, { default: cmdTools }] = await Promise.all([
          import("../lib/oauth_common.js"),
          import("../lib/command_tools.js"),
        ]);
        const advStore = await oauthCommon.getStoreAdapter({});
        const intent = await cmdTools.resolveIntent(req, advStore, user, body.message || "", { allowAiClassifier: false });
        if (intent) {
          const cmdRes = await cmdTools.executeUnifiedTool(req, advStore, user, intent.tool, intent.args || {}, { source: body.source || "chat", confirmed: Boolean(body.confirmed) });
          const cmdReply = cmdRes.message || cmdRes.caption || `${intent.tool}: ${cmdRes.status}`;
          const saved = await upsertChatTurn(store, user.uid, chatId, String(body.message || "").slice(0, 48), String(body.message || ""), cmdReply, { mode: body.mode || "normal", provider: "Unified Command Engine", model: intent.tool });
          return jsonResponse(cmdRes.requires_confirmation ? 202 : 200, {
            status: "success",
            reply: cmdReply,
            provider: "Unified Command Engine",
            model: intent.tool,
            command_result: cmdRes,
            requires_confirmation: Boolean(cmdRes.requires_confirmation),
            approval: cmdRes.approval || null,
            chat_id: saved.id,
            conversation_id: saved.id,
          });
        }
      } catch (_) {}
    }
    const aiRes = await generateChatResponse(body, historyFromStore, { userKeys });
    const saved = await upsertChatTurn(
      store,
      user.uid,
      chatId,
      String(body.message || "").slice(0, 48),
      String(body.message || ""),
      aiRes.reply,
      {
        client_msg_id: body.client_msg_id || null,
        mode: body.mode || "normal",
        provider: aiRes.provider,
        model: aiRes.model,
      }
    );

    return jsonResponse(200, {
      status: "success",
      reply: aiRes.reply,
      provider: aiRes.provider,
      model: aiRes.model,
      fallback_used: Boolean(aiRes.fallback_used),
      provider_attempts: aiRes.provider_attempts || [],
      chat_id: saved.id,
      conversation_id: saved.id,
      research_sources: aiRes.research_sources || [],
    });
  } catch (e) {
    const status = e.statusCode || 500;
    return jsonResponse(status, {
      status: "error",
      code: e.code || "CHAT_ERROR",
      setup_required: Boolean(e.setup_required),
      message: e.message || "Unable to complete chat request.",
      provider_attempts: e.provider_attempts || [],
    });
  }
};
