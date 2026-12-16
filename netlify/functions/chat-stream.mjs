/**
 * Netlify Serverless Function v2: Streaming SSE Chat API (/api/chat/stream)
 */

import {
  corsInit,
  getChatsStore,
  jsonResponse,
  loadUserChats,
  preflightResponse,
  streamChatResponse,
  upsertChatTurn,
  verifyWebCaller,
} from "../lib/chat_core.mjs";
import { getUserKeysStore, loadUserKeyVault } from "../lib/user_keys.mjs";

export default async (req) => {
  if (req.method === "OPTIONS") return preflightResponse();
  if (req.method !== "POST") {
    return jsonResponse(405, { status: "error", message: "Method not allowed. Use POST /api/chat/stream." });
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

  if (!String(body.message || "").trim() && !(Array.isArray(body.images) && body.images.length)) {
    return jsonResponse(400, { status: "error", message: "No message provided" });
  }

  const chatId = String(body.chat_id || body.conversation_id || "").trim() || `conv_${Date.now()}`;
  let store;
  let historyFromStore = [];
  let userKeys;
  try {
    store = await getChatsStore();
    const existingChats = await loadUserChats(store, user.uid);
    const existingConv = existingChats.find((c) => c.id === chatId && !c.deleted_at);
    historyFromStore = existingConv && Array.isArray(existingConv.messages) ? existingConv.messages : [];

    const keysStore = await getUserKeysStore();
    userKeys = await loadUserKeyVault(keysStore, user.uid);
    const hasEnabledUserKey = ["gemini", "groq", "openai"].some(
      (p) => userKeys.keys && userKeys.keys[p] && userKeys.keys[p].api_key && !(userKeys.disabled && userKeys.disabled[p])
    );
    if (!hasEnabledUserKey) {
      return jsonResponse(400, {
        status: "error",
        code: "USER_API_KEY_REQUIRED",
        setup_required: true,
        message: "No AI provider API key is configured for your account. Open Settings and add your Google Gemini, Groq, or OpenAI API key to start chatting.",
        provider_attempts: [],
      });
    }
  } catch (e) {
    return jsonResponse(e.statusCode || 500, {
      status: "error",
      code: e.code || "KEY_VAULT_ERROR",
      message: e.message || "Failed to load user AI configuration.",
    });
  }

  const encoder = new TextEncoder();
  const disconnectAc = new AbortController();
  const onReqAbort = () => disconnectAc.abort();
  if (req.signal) {
    if (req.signal.aborted) {
      disconnectAc.abort();
    } else if (typeof req.signal.addEventListener === "function") {
      req.signal.addEventListener("abort", onReqAbort, { once: true });
    }
  }
  let streamClosed = false;

  const stream = new ReadableStream({
    async start(controller) {
      const sendEvent = (obj) => {
        if (streamClosed || disconnectAc.signal.aborted) return;
        try {
          controller.enqueue(encoder.encode(`data: ${JSON.stringify(obj)}\n\n`));
        } catch (_) {
          streamClosed = true;
        }
      };
      try {
        if (body.enable_commands !== false) {
          const [{ default: oauthCommon }, { default: cmdTools }] = await Promise.all([
            import("../lib/oauth_common.js"),
            import("../lib/command_tools.js"),
          ]);
          const advStore = await oauthCommon.getStoreAdapter({});
          const intent = await cmdTools.resolveIntent(req, advStore, user, body.message || "", { allowAiClassifier: false });
          if (intent) {
            const cmdRes = await cmdTools.executeUnifiedTool(req, advStore, user, intent.tool, intent.args || {}, { source: body.source || "chat", confirmed: Boolean(body.confirmed) });
            const cmdReply = cmdRes.message || cmdRes.caption || `${intent.tool}: ${cmdRes.status}`;
            sendEvent({ event: "response_delta", data: { delta: cmdReply } });
            const saved = await upsertChatTurn(store, user.uid, chatId, String(body.message || "").slice(0, 48), String(body.message || ""), cmdReply, { client_msg_id: body.client_msg_id || null, mode: body.mode || "normal", provider: "Unified Command Engine", model: intent.tool });
            sendEvent({
              event: "response_completed",
              data: {
                reply: cmdReply,
                provider: "Unified Command Engine",
                model: intent.tool,
                chat_id: saved.id,
                conversation_id: saved.id,
                command_result: cmdRes,
                requires_confirmation: Boolean(cmdRes.requires_confirmation),
                approval: cmdRes.approval || null,
              },
            });
            return;
          }
        }
        const res = await streamChatResponse(
          body,
          historyFromStore,
          (delta) => {
            sendEvent({ event: "response_delta", data: { delta } });
          },
          { signal: disconnectAc.signal, userKeys }
        );
        if (disconnectAc.signal.aborted || streamClosed) return;
        const saved = await upsertChatTurn(
          store,
          user.uid,
          chatId,
          String(body.message || "").slice(0, 48),
          String(body.message || ""),
          res.reply,
          {
            client_msg_id: body.client_msg_id || null,
            mode: body.mode || "normal",
            provider: res.provider,
            model: res.model,
          }
        );
        sendEvent({
          event: "response_completed",
          data: {
            reply: res.reply,
            provider: res.provider,
            model: res.model,
            fallback_used: Boolean(res.fallback_used),
            provider_attempts: res.provider_attempts || [],
            chat_id: saved.id,
            conversation_id: saved.id,
            research_sources: res.research_sources || [],
          },
        });
      } catch (e) {
        sendEvent({
          event: "error",
          data: {
            code: e.code || "STREAM_ERROR",
            setup_required: Boolean(e.setup_required),
            message: e.message || "Streaming error",
            provider_attempts: e.provider_attempts || [],
          },
        });
      } finally {
        if (req.signal && typeof req.signal.removeEventListener === "function") {
          req.signal.removeEventListener("abort", onReqAbort);
        }
        if (!streamClosed) {
          streamClosed = true;
          try {
            controller.close();
          } catch (_) {}
        }
      }
    },
    cancel() {
      streamClosed = true;
      disconnectAc.abort();
    },
  });

  return new Response(
    stream,
    corsInit(200, {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache",
      "X-Accel-Buffering": "no",
    })
  );
};
