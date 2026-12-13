/**
 * Adeet AI — Shared Serverless Chat, Streaming SSE, Web Research & Chat History Core
 * Uses Netlify AI Gateway (Google Gemini + OpenAI SDKs) and optional configured env keys.
 * Persists per-user conversation history in Netlify Blobs isolated by SHA-256(uid).
 */

import crypto from "crypto";
import fs from "fs";
import os from "os";
import path from "path";
import { GoogleGenAI } from "@google/genai";
import OpenAI from "openai";
import oauthCommon from "./oauth_common.js";

const GEMINI_MODELS = [
  "gemini-flash-latest",
  "gemini-3-flash-preview",
  "gemini-3.5-flash",
  "gemini-flash-lite-latest",
];
const OPENAI_MODELS = ["gpt-5.4-nano", "gpt-5.4-mini", "gpt-4o-mini"];

export function corsInit(status = 200, extraHeaders = {}) {
  return {
    status,
    headers: Object.assign(oauthCommon.corsHeaders(), extraHeaders),
  };
}

export function jsonResponse(status, payload) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: oauthCommon.corsHeaders({ "Content-Type": "application/json; charset=utf-8" }),
  });
}

export function preflightResponse() {
  return new Response(null, { status: 204, headers: oauthCommon.corsHeaders() });
}

export async function verifyWebCaller(req) {
  const auth = req.headers.get("authorization") || req.headers.get("Authorization") || "";
  return oauthCommon.verifyCaller({ headers: { authorization: auth } });
}

export async function getChatsStore() {
  const testDir = (process.env.ADEET_LOCAL_TEST_STORE_DIR || "").trim();
  if (testDir || (!process.env.NETLIFY && !process.env.NETLIFY_BLOBS_CONTEXT)) {
    const baseDir = testDir || path.join(os.tmpdir(), "adeet_netlify_chats_dev");
    fs.mkdirSync(baseDir, { recursive: true });
    const fileFor = (k) => path.join(baseDir, crypto.createHash("sha256").update(k).digest("hex") + ".json");
    return {
      async get(key, opts) {
        const fp = fileFor(key);
        if (!fs.existsSync(fp)) return null;
        const raw = fs.readFileSync(fp, "utf8");
        return opts && opts.type === "json" ? JSON.parse(raw) : raw;
      },
      async setJSON(key, val) {
        fs.writeFileSync(fileFor(key), JSON.stringify(val), "utf8");
      },
    };
  }
  const { getStore } = await import("@netlify/blobs");
  const store = getStore("adeet-chats-vault");
  return {
    get: (k, opts) => store.get(k, opts),
    setJSON: (k, v) => store.setJSON(k, v),
  };
}

function userChatsKey(uid) {
  return "user_chats:" + crypto.createHash("sha256").update(String(uid)).digest("hex");
}

export async function loadUserChats(store, uid) {
  const data = await store.get(userChatsKey(uid), { type: "json" });
  return Array.isArray(data && data.chats) ? data.chats : [];
}

export async function saveUserChats(store, uid, chats) {
  await store.setJSON(userChatsKey(uid), { chats: (chats || []).slice(0, 60) });
}

export async function upsertChatTurn(store, uid, chatId, titleHint, userText, assistantText, meta = {}) {
  const chats = await loadUserChats(store, uid);
  const cid = String(chatId || "").trim() || `conv_${Date.now()}`;
  const nowIso = new Date().toISOString();
  let chat = chats.find((c) => c.id === cid && !c.deleted_at);
  if (!chat) {
    chat = {
      id: cid,
      title: String(titleHint || userText || "New chat").slice(0, 60),
      created_at: nowIso,
      updated_at: nowIso,
      archived: false,
      deleted_at: null,
      messages: [],
    };
    chats.unshift(chat);
  }
  const msgs = Array.isArray(chat.messages) ? chat.messages : [];
  if (userText && (!meta.client_msg_id || !msgs.some((m) => m.client_msg_id === meta.client_msg_id && m.role === "user"))) {
    msgs.push({
      id: `msg_u_${Date.now()}`,
      role: "user",
      content: userText,
      client_msg_id: meta.client_msg_id || null,
      created_at: nowIso,
    });
  }
  if (assistantText) {
    msgs.push({
      id: `msg_a_${Date.now()}`,
      role: "assistant",
      content: assistantText,
      mode: meta.mode || "normal",
      provider: meta.provider || "",
      model: meta.model || "",
      created_at: nowIso,
    });
  }
  chat.messages = msgs.slice(-80);
  chat.updated_at = nowIso;
  // Keep most recently updated first
  const rest = chats.filter((c) => c.id !== cid);
  await saveUserChats(store, uid, [chat, ...rest]);
  return chat;
}

export async function runLiveResearch(query) {
  const q = String(query || "").trim();
  if (!q) return [];
  const sources = [];
  try {
    const r = await fetch(`https://api.duckduckgo.com/?q=${encodeURIComponent(q)}&format=json&no_html=1&skip_disambig=1`);
    if (r.ok) {
      const d = await r.json();
      if (d.AbstractText) {
        sources.push({
          title: d.Heading || q,
          url: d.AbstractURL || `https://duckduckgo.com/?q=${encodeURIComponent(q)}`,
          snippet: d.AbstractText,
        });
      }
      if (Array.isArray(d.RelatedTopics)) {
        for (const t of d.RelatedTopics.slice(0, 3)) {
          if (t && t.Text && t.FirstURL) {
            sources.push({ title: t.Text.split(" - ")[0].slice(0, 90), url: t.FirstURL, snippet: t.Text });
          }
        }
      }
    }
  } catch (_) {}
  try {
    const wr = await fetch(`https://en.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(q)}`);
    if (wr.ok) {
      const w = await wr.json();
      if (w.extract) {
        sources.push({
          title: w.title || q,
          url: (w.content_urls && w.content_urls.desktop && w.content_urls.desktop.page) || "",
          snippet: w.extract,
        });
      }
    }
  } catch (_) {}
  return sources.slice(0, 5);
}

export function buildSystemPrompt(mode = "normal", researchSources = []) {
  const modeHint =
    mode === "code"
      ? "Provide clean, accurate code and concise technical reasoning."
      : mode === "fast"
        ? "Keep answers concise and direct."
        : "Be clear, thorough, and genuinely helpful.";
  let sys =
    `You are Adeet AI, a helpful intelligent assistant engineered by Adeet. ` +
    `Reply naturally in the exact same language or style as the user's message (English, Hindi, Hinglish, Tamil, etc.) while preserving technical terms cleanly. ` +
    `${modeHint}`;
  if (researchSources.length) {
    const context = researchSources.map((s, i) => `[${i + 1}] ${s.title} (${s.url}): ${s.snippet}`).join("\n");
    sys += `\n\nUse these verified live sources when relevant and include source URLs:\n${context}`;
  }
  return sys;
}

export function buildPromptText(body) {
  let msg = String((body && body.message) || "").trim();
  const images = Array.isArray(body && body.images) ? body.images : [];
  if (!msg && images.length) msg = "Please analyze this image and describe what you see.";
  const files = Array.isArray(body && body.files) ? body.files : [];
  if (files.length) {
    msg += "\n\n" + files.slice(0, 6).map((f) => `[File: ${f.name || "attachment"}]\n${String(f.content || "").slice(0, 8000)}`).join("\n\n");
  }
  return msg;
}

function normalizeHistory(hist) {
  if (!Array.isArray(hist)) return [];
  return hist
    .slice(-14)
    .filter((m) => m && typeof m.content === "string" && m.content.trim())
    .map((m) => ({ role: m.role === "user" ? "user" : "assistant", content: m.content.trim() }));
}

function buildGeminiContents(history, userText, images) {
  const contents = history.map((m) => ({
    role: m.role === "user" ? "user" : "model",
    parts: [{ text: m.content }],
  }));
  const parts = [];
  for (const im of (images || []).slice(0, 4)) {
    if (im && im.data) {
      parts.push({ inlineData: { mimeType: im.mime_type || "image/png", data: im.data } });
    }
  }
  parts.push({ text: userText });
  contents.push({ role: "user", parts });
  return contents;
}

function buildOpenAIMessages(systemPrompt, history, userText) {
  const msgs = [{ role: "system", content: systemPrompt }];
  for (const h of history) msgs.push({ role: h.role, content: h.content });
  msgs.push({ role: "user", content: userText });
  return msgs;
}

export async function generateChatResponse(body, historyFromStore = []) {
  const userText = buildPromptText(body);
  if (!userText) throw Object.assign(new Error("Message cannot be empty."), { statusCode: 400 });
  const images = Array.isArray(body && body.images) ? body.images : [];
  const history = normalizeHistory((body && Array.isArray(body.history) && body.history.length) ? body.history : historyFromStore);
  const researchSources = (body && (body.web_search_enabled || body.research_required) && !images.length)
    ? await runLiveResearch(body.message || userText)
    : [];
  const sys = buildSystemPrompt(body && body.mode, researchSources);
  const providerErrors = [];

  // 1) Try Netlify AI Gateway / configured Gemini
  if (process.env.GEMINI_API_KEY || process.env.GOOGLE_GEMINI_BASE_URL || process.env.GOOGLE_API_KEY) {
    const ai = new GoogleGenAI({});
    const contents = buildGeminiContents(history, userText, images);
    for (const model of GEMINI_MODELS) {
      try {
        const res = await ai.models.generateContent({
          model,
          contents,
          config: { systemInstruction: sys },
        });
        const reply = String((res && res.text) || "").trim();
        if (reply) return { reply, provider: "gemini", model, research_sources: researchSources };
      } catch (e) {
        providerErrors.push(`gemini/${model}:${String((e && (e.status || e.message)) || "err").slice(0, 60)}`);
      }
    }
  }

  // 2) Try OpenAI via Netlify AI Gateway / configured OpenAI key
  if (process.env.OPENAI_API_KEY || process.env.OPENAI_BASE_URL) {
    const client = new OpenAI();
    const messages = buildOpenAIMessages(sys, history, userText);
    for (const model of OPENAI_MODELS) {
      try {
        const res = await client.chat.completions.create({ model, messages });
        const reply = String((res && res.choices && res.choices[0] && res.choices[0].message && res.choices[0].message.content) || "").trim();
        if (reply) return { reply, provider: "openai", model, research_sources: researchSources };
      } catch (e) {
        providerErrors.push(`openai/${model}:${String((e && (e.status || e.message)) || "err").slice(0, 60)}`);
      }
    }
  }

  // 3) Optional Groq env fallback if configured
  if (process.env.GROQ_API_KEY) {
    try {
      const r = await fetch("https://api.groq.com/openai/v1/chat/completions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${process.env.GROQ_API_KEY}`,
        },
        body: JSON.stringify({
          model: "llama-3.3-70b-versatile",
          messages: buildOpenAIMessages(sys, history, userText),
        }),
      });
      if (r.ok) {
        const d = await r.json();
        const reply = String((((d.choices || [])[0] || {}).message || {}).content || "").trim();
        if (reply) return { reply, provider: "groq", model: "llama-3.3-70b-versatile", research_sources: researchSources };
      } else {
        providerErrors.push(`groq:http_${r.status}`);
      }
    } catch (e) {
      providerErrors.push(`groq:${String((e && e.message) || "err").slice(0, 60)}`);
    }
  }

  const hasAnyEnv = Boolean(
    process.env.GEMINI_API_KEY ||
    process.env.GOOGLE_GEMINI_BASE_URL ||
    process.env.GOOGLE_API_KEY ||
    process.env.OPENAI_API_KEY ||
    process.env.OPENAI_BASE_URL ||
    process.env.GROQ_API_KEY
  );
  const detail = !hasAnyEnv
    ? "No AI provider credentials active in serverless runtime (configure GEMINI_API_KEY, OPENAI_API_KEY, or GROQ_API_KEY in Netlify site environment variables, or enable Netlify AI Gateway)."
    : `Configured AI providers failed (${providerErrors.slice(0, 3).join("; ")}).`;

  throw Object.assign(
    new Error(detail),
    { statusCode: 503, code: "AI_PROVIDER_UNAVAILABLE" }
  );
}

export async function streamChatResponse(body, historyFromStore = [], onDelta) {
  const userText = buildPromptText(body);
  if (!userText) throw Object.assign(new Error("Message cannot be empty."), { statusCode: 400 });
  const images = Array.isArray(body && body.images) ? body.images : [];
  const history = normalizeHistory((body && Array.isArray(body.history) && body.history.length) ? body.history : historyFromStore);
  const researchSources = (body && (body.web_search_enabled || body.research_required) && !images.length)
    ? await runLiveResearch(body.message || userText)
    : [];
  const sys = buildSystemPrompt(body && body.mode, researchSources);

  // 1) Stream via Google Gemini
  if (process.env.GEMINI_API_KEY || process.env.GOOGLE_GEMINI_BASE_URL || process.env.GOOGLE_API_KEY) {
    const ai = new GoogleGenAI({});
    const contents = buildGeminiContents(history, userText, images);
    for (const model of GEMINI_MODELS) {
      try {
        const stream = await ai.models.generateContentStream({
          model,
          contents,
          config: { systemInstruction: sys },
        });
        let full = "";
        for await (const chunk of stream) {
          const piece = (chunk && chunk.text) || "";
          if (piece) {
            full += piece;
            if (onDelta) onDelta(piece);
          }
        }
        if (full.trim()) return { reply: full, provider: "gemini", model, research_sources: researchSources };
      } catch (_) {}
    }
  }

  // 2) Fallback stream via OpenAI
  if (process.env.OPENAI_API_KEY || process.env.OPENAI_BASE_URL) {
    const client = new OpenAI();
    const messages = buildOpenAIMessages(sys, history, userText);
    for (const model of OPENAI_MODELS) {
      try {
        const stream = await client.chat.completions.create({ model, messages, stream: true });
        let full = "";
        for await (const chunk of stream) {
          const piece = (((chunk.choices || [])[0] || {}).delta || {}).content || "";
          if (piece) {
            full += piece;
            if (onDelta) onDelta(piece);
          }
        }
        if (full.trim()) return { reply: full, provider: "openai", model, research_sources: researchSources };
      } catch (_) {}
    }
  }

  // 3) Final fallback to non-streaming call (including optional Groq)
  const fallback = await generateChatResponse(body, historyFromStore);
  if (fallback.reply && onDelta) onDelta(fallback.reply);
  return fallback;
}
