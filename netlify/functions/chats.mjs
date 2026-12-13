/**
 * Netlify Serverless Function v2: Conversation History & Sync API (/api/chats*)
 */

import {
  getChatsStore,
  jsonResponse,
  loadUserChats,
  preflightResponse,
  saveUserChats,
  verifyWebCaller,
} from "../lib/chat_core.mjs";

function parseChatsSubpath(req) {
  const url = new URL(req.url);
  let p = url.pathname;
  p = p.replace(/^\/\.netlify\/functions\/chats/, "").replace(/^\/api\/chats/, "");
  return "/" + p.replace(/^\/+|\/+$/g, "");
}

export default async (req) => {
  if (req.method === "OPTIONS") return preflightResponse();

  const user = await verifyWebCaller(req);
  if (!user) {
    return jsonResponse(401, { status: "error", code: "AUTH_REQUIRED", message: "Authentication required." });
  }

  const route = parseChatsSubpath(req);
  const method = req.method.toUpperCase();
  const url = new URL(req.url);
  const store = await getChatsStore();
  let chats = await loadUserChats(store, user.uid);

  let body = {};
  if (method === "POST" || method === "PATCH" || method === "PUT") {
    try {
      body = await req.json();
    } catch (_) {}
  }

  if (route === "/") {
    if (method === "GET") {
      const includeArchived = ["true", "1"].includes((url.searchParams.get("archived") || "").toLowerCase());
      const search = (url.searchParams.get("search") || "").trim().toLowerCase();
      let list = chats.filter((c) => !c.deleted_at && (includeArchived || !c.archived));
      if (search) {
        list = list.filter((c) => String(c.title || "").toLowerCase().includes(search));
      }
      return jsonResponse(200, {
        status: "success",
        chats: list.map(({ messages, ...meta }) => meta),
      });
    }
    if (method === "POST") {
      const nowIso = new Date().toISOString();
      const cid = String(body.id || "").trim() || `conv_${Date.now()}`;
      let conv = chats.find((c) => c.id === cid && !c.deleted_at);
      if (!conv) {
        conv = {
          id: cid,
          title: String(body.title || "New chat").slice(0, 80),
          created_at: nowIso,
          updated_at: nowIso,
          archived: false,
          deleted_at: null,
          messages: [],
        };
        chats.unshift(conv);
        await saveUserChats(store, user.uid, chats);
      }
      return jsonResponse(201, { status: "success", chat: conv });
    }
    if (method === "DELETE") {
      const nowIso = new Date().toISOString();
      chats = chats.map((c) => Object.assign({}, c, { deleted_at: c.deleted_at || nowIso }));
      await saveUserChats(store, user.uid, chats);
      return jsonResponse(200, { status: "success", message: "All conversations cleared" });
    }
  }

  if (route === "/last_active" && method === "GET") {
    const active = chats.find((c) => !c.deleted_at && !c.archived) || null;
    return jsonResponse(200, { status: "success", chat: active });
  }

  const msgMatch = route.match(/^\/([^/]+)\/messages$/);
  if (msgMatch) {
    const cid = decodeURIComponent(msgMatch[1]);
    const conv = chats.find((c) => c.id === cid && !c.deleted_at);
    if (!conv) return jsonResponse(404, { status: "error", message: "Conversation not found or unauthorized" });
    if (method === "GET") {
      return jsonResponse(200, { status: "success", messages: conv.messages || [] });
    }
    if (method === "POST") {
      const content = String(body.content || "").trim();
      if (!content) return jsonResponse(400, { status: "error", message: "Message content cannot be empty" });
      const msg = {
        id: body.id || `msg_${Date.now()}`,
        role: body.role === "assistant" ? "assistant" : "user",
        content,
        metadata: body.metadata || null,
        created_at: new Date().toISOString(),
      };
      conv.messages = [...(conv.messages || []), msg].slice(-80);
      conv.updated_at = msg.created_at;
      await saveUserChats(store, user.uid, chats);
      return jsonResponse(201, { status: "success", message: msg });
    }
  }

  const idMatch = route.match(/^\/([^/]+)$/);
  if (idMatch) {
    const cid = decodeURIComponent(idMatch[1]);
    const conv = chats.find((c) => c.id === cid && !c.deleted_at);
    if (!conv) return jsonResponse(404, { status: "error", message: "Conversation not found or unauthorized" });
    if (method === "GET") {
      return jsonResponse(200, { status: "success", chat: conv });
    }
    if (method === "PATCH") {
      if (body.title != null) conv.title = String(body.title).trim().slice(0, 80) || conv.title;
      if (typeof body.archived === "boolean") conv.archived = body.archived;
      conv.updated_at = new Date().toISOString();
      await saveUserChats(store, user.uid, chats);
      return jsonResponse(200, { status: "success", chat: conv });
    }
    if (method === "DELETE") {
      conv.deleted_at = new Date().toISOString();
      await saveUserChats(store, user.uid, chats);
      return jsonResponse(200, { status: "success", message: "Conversation deleted successfully" });
    }
  }

  return jsonResponse(404, { status: "error", message: `Unknown chats route: ${route}` });
};
