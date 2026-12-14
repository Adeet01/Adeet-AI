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

export const PROVIDER_ORDER = ["gemini", "groq", "openai"];

const DEFAULT_GEMINI_MODELS = [
  "gemini-2.5-flash",
  "gemini-flash-latest",
  "gemini-3-flash-preview",
  "gemini-flash-lite-latest",
];
const DEFAULT_GROQ_MODELS = [
  "llama-3.3-70b-versatile",
  "llama-3.1-8b-instant",
];
const DEFAULT_OPENAI_MODELS = [
  "gpt-4o-mini",
  "gpt-5.4-nano",
  "gpt-5.4-mini",
];

function parseModelList(overrideEnv, defaults) {
  const custom = String(overrideEnv || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  return Array.from(new Set([...custom, ...defaults]));
}

export function resolveProviderTimeoutMs() {
  const n = Number(process.env.ADEET_PROVIDER_TIMEOUT_MS || 18000);
  if (!Number.isFinite(n)) return 18000;
  const minMs = (process.env.ADEET_LOCAL_TEST_STORE_DIR || "").trim() ? 100 : 3000;
  return Math.max(minMs, Math.min(25000, Math.floor(n)));
}

export function isGeminiConfigured() {
  if (String(process.env.ADEET_DISABLE_GEMINI || "").toLowerCase() === "true") return false;
  return Boolean(
    process.env.GEMINI_API_KEY ||
    process.env.GOOGLE_GEMINI_BASE_URL ||
    process.env.GOOGLE_API_KEY
  );
}

export function isGroqConfigured() {
  if (String(process.env.ADEET_DISABLE_GROQ || "").toLowerCase() === "true") return false;
  return Boolean(process.env.GROQ_API_KEY);
}

export function isOpenAIConfigured() {
  if (String(process.env.ADEET_DISABLE_OPENAI || "").toLowerCase() === "true") return false;
  return Boolean(process.env.OPENAI_API_KEY || process.env.OPENAI_BASE_URL);
}

export function getSafeProviderStatus() {
  const geminiModels = parseModelList(process.env.ADEET_GEMINI_MODEL, DEFAULT_GEMINI_MODELS);
  const groqModels = parseModelList(process.env.ADEET_GROQ_MODEL, DEFAULT_GROQ_MODELS);
  const openaiModels = parseModelList(process.env.ADEET_OPENAI_MODEL, DEFAULT_OPENAI_MODELS);
  return {
    order: [...PROVIDER_ORDER],
    primary: "gemini",
    fallback_1: "groq",
    fallback_2: "openai",
    timeout_ms: resolveProviderTimeoutMs(),
    providers: {
      gemini: { configured: isGeminiConfigured(), default_model: geminiModels[0], models: geminiModels },
      groq: { configured: isGroqConfigured(), default_model: groqModels[0], models: groqModels },
      openai: { configured: isOpenAIConfigured(), default_model: openaiModels[0], models: openaiModels },
    },
  };
}

export function sanitizeErrorMessage(raw, extraSecrets = []) {
  let s = String(raw || "provider_error");
  for (const secret of (Array.isArray(extraSecrets) ? extraSecrets : [])) {
    const clean = String(secret || "").trim();
    if (clean.length >= 6) {
      s = s.split(clean).join("[REDACTED]");
    }
  }
  s = s.replace(/Bearer\s+[A-Za-z0-9._-]+/gi, "Bearer [REDACTED]");
  s = s.replace(/\b(AIza[A-Za-z0-9_-]{12,}|sk-[A-Za-z0-9_-]{10,}|gsk_[A-Za-z0-9_-]{10,})\b/g, "[REDACTED]");
  s = s.replace(/([?&]key=)[^&\s]+/gi, "$1[REDACTED]");
  return s.replace(/\s+/g, " ").trim().slice(0, 120);
}

function classifyProviderFailure(err, statusCode = 0, extraSecrets = []) {
  const st = Number(statusCode || (err && (err.status || err.statusCode)) || 0);
  const msg = sanitizeErrorMessage(err && err.message ? err.message : err, extraSecrets);
  const name = String((err && err.name) || "");
  if (name === "TimeoutError" || name === "AbortError" || /timeout|aborted|ETIMEDOUT/i.test(msg)) {
    return { status: 504, outcome: "timeout", detail: msg || "request_timeout" };
  }
  if (st === 429 || /rate.?limit|quota|too many requests|429/i.test(msg)) {
    return { status: 429, outcome: "rate_limited", detail: msg || "rate_limited" };
  }
  if (st === 401 || st === 403 || /api.?key|unauthorized|forbidden|permission/i.test(msg)) {
    return { status: st || 401, outcome: "auth_failed", detail: msg || "auth_failed" };
  }
  if (st === 404 || /not found|unsupported model/i.test(msg)) {
    return { status: 404, outcome: "model_unavailable", detail: msg || "model_unavailable" };
  }
  return { status: st || 502, outcome: "upstream_error", detail: msg || "upstream_error" };
}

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

function buildOpenAIMessages(systemPrompt, history, userText, images = []) {
  const msgs = [{ role: "system", content: systemPrompt }];
  for (const h of history) msgs.push({ role: h.role, content: h.content });
  if (Array.isArray(images) && images.length) {
    const parts = [{ type: "text", text: userText }];
    for (const im of images.slice(0, 4)) {
      if (im && im.data) {
        const mime = im.mime_type || "image/png";
        parts.push({ type: "image_url", image_url: { url: `data:${mime};base64,${im.data}` } });
      }
    }
    msgs.push({ role: "user", content: parts });
  } else {
    msgs.push({ role: "user", content: userText });
  }
  return msgs;
}

function logSafeProviderDiag(diag) {
  try {
    console.info(JSON.stringify(Object.assign({ event: "adeet_chat_provider_diag" }, diag)));
  } catch (_) {}
}

function createLinkedAbort(timeoutMs, clientSignal) {
  const ac = new AbortController();
  const timer = setTimeout(() => ac.abort(new Error("timeout")), timeoutMs);
  const onClientAbort = () => ac.abort(new Error("client_disconnected"));
  if (clientSignal) {
    if (clientSignal.aborted) {
      ac.abort(new Error("client_disconnected"));
    } else if (typeof clientSignal.addEventListener === "function") {
      clientSignal.addEventListener("abort", onClientAbort, { once: true });
    }
  }
  return {
    signal: ac.signal,
    cleanup() {
      clearTimeout(timer);
      if (clientSignal && typeof clientSignal.removeEventListener === "function") {
        clientSignal.removeEventListener("abort", onClientAbort);
      }
    },
  };
}

function normalizeProviderOrderForRequest(vaultOrder, requestedProvider) {
  const seen = new Set();
  const out = [];
  const reqP = String(requestedProvider || "").trim().toLowerCase();
  if (PROVIDER_ORDER.includes(reqP)) {
    seen.add(reqP);
    out.push(reqP);
  }
  if (Array.isArray(vaultOrder)) {
    for (const item of vaultOrder) {
      const p = String(item || "").trim().toLowerCase();
      if (PROVIDER_ORDER.includes(p) && !seen.has(p)) {
        seen.add(p);
        out.push(p);
      }
    }
  }
  for (const p of PROVIDER_ORDER) {
    if (!seen.has(p)) {
      seen.add(p);
      out.push(p);
    }
  }
  return out;
}

function resolveUserProviderConfigs(userKeys, body = {}) {
  const srcKeys = userKeys && typeof userKeys.keys === "object" && userKeys.keys ? userKeys.keys : {};
  const disabled = userKeys && typeof userKeys.disabled === "object" && userKeys.disabled ? userKeys.disabled : {};
  const geminiModels = parseModelList(
    (srcKeys.gemini && srcKeys.gemini.model) || process.env.ADEET_GEMINI_MODEL,
    DEFAULT_GEMINI_MODELS
  );
  const groqModels = parseModelList(
    (srcKeys.groq && srcKeys.groq.model) || process.env.ADEET_GROQ_MODEL,
    DEFAULT_GROQ_MODELS
  );
  const openaiModels = parseModelList(
    (srcKeys.openai && srcKeys.openai.model) || process.env.ADEET_OPENAI_MODEL,
    DEFAULT_OPENAI_MODELS
  );

  const geminiKey = String((srcKeys.gemini && srcKeys.gemini.api_key) || "").trim();
  const groqKey = String((srcKeys.groq && srcKeys.groq.api_key) || "").trim();
  const openaiKey = String((srcKeys.openai && srcKeys.openai.api_key) || "").trim();

  const geminiEnabled =
    Boolean(geminiKey) &&
    !disabled.gemini &&
    String(process.env.ADEET_DISABLE_GEMINI || "").toLowerCase() !== "true";
  const groqEnabled =
    Boolean(groqKey) &&
    !disabled.groq &&
    String(process.env.ADEET_DISABLE_GROQ || "").toLowerCase() !== "true";
  const openaiEnabled =
    Boolean(openaiKey) &&
    !disabled.openai &&
    String(process.env.ADEET_DISABLE_OPENAI || "").toLowerCase() !== "true";

  return {
    order: normalizeProviderOrderForRequest(userKeys && userKeys.provider_order, body && (body.provider || body.preferred_provider)),
    secrets: [geminiKey, groqKey, openaiKey].filter(Boolean),
    providers: {
      gemini: { configured: geminiEnabled, apiKey: geminiKey, models: geminiModels },
      groq: { configured: groqEnabled, apiKey: groqKey, models: groqModels },
      openai: { configured: openaiEnabled, apiKey: openaiKey, models: openaiModels },
    },
  };
}

async function runGeminiAttempt(model, contents, sys, timeoutMs, stream, onDelta, clientSignal, apiKey, secretList = []) {
  const httpOptions = { timeout: timeoutMs };
  if (process.env.GOOGLE_GEMINI_BASE_URL) {
    httpOptions.baseUrl = process.env.GOOGLE_GEMINI_BASE_URL;
  }
  const ai = new GoogleGenAI({ apiKey, httpOptions });
  const { signal, cleanup } = createLinkedAbort(timeoutMs, clientSignal);
  let emitted = 0;
  try {
    if (stream) {
      const s = await ai.models.generateContentStream({
        model,
        contents,
        config: { systemInstruction: sys, abortSignal: signal },
      });
      let full = "";
      for await (const chunk of s) {
        if (signal.aborted) throw Object.assign(new Error(String(signal.reason || "aborted")), { name: "AbortError" });
        const piece = (chunk && chunk.text) || "";
        if (piece) {
          full += piece;
          emitted += 1;
          if (onDelta) onDelta(piece);
        }
      }
      if (!full.trim()) throw Object.assign(new Error("empty_response"), { status: 502 });
      return full;
    }
    const res = await ai.models.generateContent({
      model,
      contents,
      config: { systemInstruction: sys, abortSignal: signal },
    });
    const reply = String((res && res.text) || "").trim();
    if (!reply) throw Object.assign(new Error("empty_response"), { status: 502 });
    return reply;
  } catch (e) {
    e._emittedChunks = emitted;
    throw e;
  } finally {
    cleanup();
  }
}

async function runGroqAttempt(model, messages, timeoutMs, stream, onDelta, clientSignal, apiKey, secretList = []) {
  const baseUrl = String(process.env.GROQ_BASE_URL || "https://api.groq.com/openai/v1").replace(/\/+$/, "");
  const { signal, cleanup } = createLinkedAbort(timeoutMs, clientSignal);
  let emitted = 0;
  try {
    const r = await fetch(`${baseUrl}/chat/completions`, {
      method: "POST",
      signal,
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${apiKey}`,
      },
      body: JSON.stringify({ model, messages, stream: Boolean(stream) }),
    });
    if (!r.ok) {
      const errBody = await r.text().catch(() => "");
      throw Object.assign(new Error(`http_${r.status}: ${sanitizeErrorMessage(errBody, secretList)}`), { status: r.status });
    }
    const ctype = (r.headers && r.headers.get("content-type")) || "";
    if (stream && r.body && (ctype.includes("event-stream") || typeof r.body.getReader === "function")) {
      const reader = r.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let pending = "";
      let full = "";
      while (true) {
        if (signal.aborted) throw Object.assign(new Error(String(signal.reason || "aborted")), { name: "AbortError" });
        const { done, value } = await reader.read();
        if (done) break;
        pending += decoder.decode(value, { stream: true });
        const lines = pending.split(/\r?\n/);
        pending = lines.pop() || "";
        for (const line of lines) {
          const t = line.trim();
          if (!t.startsWith("data:")) continue;
          const payloadStr = t.slice(5).trim();
          if (!payloadStr || payloadStr === "[DONE]") continue;
          try {
            const parsed = JSON.parse(payloadStr);
            const piece = (((parsed.choices || [])[0] || {}).delta || {}).content || "";
            if (piece) {
              full += piece;
              emitted += 1;
              if (onDelta) onDelta(piece);
            }
          } catch (_) {}
        }
      }
      pending += decoder.decode();
      if (pending.trim().startsWith("data:")) {
        const payloadStr = pending.trim().slice(5).trim();
        if (payloadStr && payloadStr !== "[DONE]") {
          try {
            const parsed = JSON.parse(payloadStr);
            const piece = (((parsed.choices || [])[0] || {}).delta || {}).content || "";
            if (piece) {
              full += piece;
              emitted += 1;
              if (onDelta) onDelta(piece);
            }
          } catch (_) {}
        }
      }
      if (full.trim()) return full;
      throw Object.assign(new Error("empty_stream"), { status: 502 });
    }
    const d = await r.json();
    const reply = String((((d.choices || [])[0] || {}).message || {}).content || "").trim();
    if (!reply) throw Object.assign(new Error("empty_response"), { status: 502 });
    if (stream && onDelta) onDelta(reply);
    return reply;
  } catch (e) {
    e._emittedChunks = emitted;
    throw e;
  } finally {
    cleanup();
  }
}

async function runOpenAIAttempt(model, messages, timeoutMs, stream, onDelta, clientSignal, apiKey, secretList = []) {
  const opts = { apiKey, maxRetries: 0, timeout: timeoutMs };
  if (process.env.OPENAI_BASE_URL) {
    opts.baseURL = process.env.OPENAI_BASE_URL;
  }
  const client = new OpenAI(opts);
  const { signal, cleanup } = createLinkedAbort(timeoutMs, clientSignal);
  let emitted = 0;
  try {
    if (stream) {
      const s = await client.chat.completions.create({ model, messages, stream: true }, { signal });
      let full = "";
      for await (const chunk of s) {
        if (signal.aborted) throw Object.assign(new Error(String(signal.reason || "aborted")), { name: "AbortError" });
        const piece = (((chunk.choices || [])[0] || {}).delta || {}).content || "";
        if (piece) {
          full += piece;
          emitted += 1;
          if (onDelta) onDelta(piece);
        }
      }
      if (!full.trim()) throw Object.assign(new Error("empty_response"), { status: 502 });
      return full;
    }
    const res = await client.chat.completions.create({ model, messages }, { signal });
    const reply = String((((res && res.choices) || [])[0] || {}).message?.content || "").trim();
    if (!reply) throw Object.assign(new Error("empty_response"), { status: 502 });
    return reply;
  } catch (e) {
    e._emittedChunks = emitted;
    throw e;
  } finally {
    cleanup();
  }
}

async function executeProviderPipeline(body, historyFromStore = [], { stream = false, onDelta = null, signal = null, userKeys = null } = {}) {
  const userText = buildPromptText(body);
  if (!userText) throw Object.assign(new Error("Message cannot be empty."), { statusCode: 400 });
  const images = Array.isArray(body && body.images) ? body.images : [];
  const history = normalizeHistory((body && Array.isArray(body.history) && body.history.length) ? body.history : historyFromStore);
  const researchSources = (body && (body.web_search_enabled || body.research_required) && !images.length)
    ? await runLiveResearch(body.message || userText)
    : [];
  const sys = buildSystemPrompt(body && body.mode, researchSources);

  const timeoutMs = resolveProviderTimeoutMs();
  const providerCfg = resolveUserProviderConfigs(userKeys, body);
  const attempts = [];
  let hasAnyConfigured = false;
  let partialStreamInterrupted = false;
  const primaryProvider = providerCfg.order[0] || "gemini";

  // Sequential per-user provider pipeline (never falls back to owner environment keys)
  for (const provider of providerCfg.order) {
    const pInfo = providerCfg.providers[provider];
    if (!pInfo || !pInfo.configured || !pInfo.apiKey) continue;

    hasAnyConfigured = true;
    const models = pInfo.models;

    for (const model of models) {
      if (signal && signal.aborted) break;
      const startedAt = Date.now();
      try {
        let reply = "";
        if (provider === "gemini") {
          const contents = buildGeminiContents(history, userText, images);
          reply = await runGeminiAttempt(model, contents, sys, timeoutMs, stream, onDelta, signal, pInfo.apiKey, providerCfg.secrets);
        } else if (provider === "groq") {
          const groqPrompt = images.length
            ? `${userText}\n\n[Note: Image attachment omitted because text-only fallback provider Groq handled this turn.]`
            : userText;
          const messages = buildOpenAIMessages(sys, history, groqPrompt);
          reply = await runGroqAttempt(model, messages, timeoutMs, stream, onDelta, signal, pInfo.apiKey, providerCfg.secrets);
        } else {
          const messages = buildOpenAIMessages(sys, history, userText, images);
          reply = await runOpenAIAttempt(model, messages, timeoutMs, stream, onDelta, signal, pInfo.apiKey, providerCfg.secrets);
        }

        const latencyMs = Date.now() - startedAt;
        const attemptRecord = { provider, model, outcome: "success", status: 200, latency_ms: latencyMs };
        attempts.push(attemptRecord);
        const fallbackUsed = provider !== primaryProvider || attempts.length > 1;
        logSafeProviderDiag({
          streaming: stream,
          provider,
          model,
          fallback_used: fallbackUsed,
          fallback_count: attempts.length - 1,
          attempts,
          research_count: researchSources.length,
        });
        return {
          reply,
          provider,
          model,
          fallback_used: fallbackUsed,
          provider_attempts: attempts,
          research_sources: researchSources,
        };
      } catch (e) {
        const latencyMs = Date.now() - startedAt;
        if (signal && signal.aborted) {
          attempts.push({
            provider,
            model,
            outcome: "client_disconnected",
            status: 499,
            latency_ms: latencyMs,
          });
          break;
        }
        const classified = classifyProviderFailure(e, 0, providerCfg.secrets);
        attempts.push({
          provider,
          model,
          outcome: classified.outcome,
          status: classified.status,
          latency_ms: latencyMs,
        });
        if (e && e._emittedChunks > 0) {
          partialStreamInterrupted = true;
          break;
        }
        // Fail fast to next provider on timeout, invalid auth, or account-wide rate limit
        if (
          classified.outcome === "timeout" ||
          classified.outcome === "auth_failed" ||
          classified.outcome === "rate_limited"
        ) {
          break;
        }
      }
    }
    if (partialStreamInterrupted || (signal && signal.aborted)) break;
  }

  logSafeProviderDiag({
    streaming: stream,
    provider: null,
    model: null,
    fallback_used: attempts.length > 0,
    fallback_count: attempts.length,
    attempts,
    research_count: researchSources.length,
  });

  if (signal && signal.aborted) {
    throw Object.assign(
      new Error("Client disconnected before completion."),
      { statusCode: 499, code: "CLIENT_DISCONNECTED", provider_attempts: attempts }
    );
  }

  if (partialStreamInterrupted) {
    throw Object.assign(
      new Error("AI response stream interrupted before completion."),
      { statusCode: 502, code: "AI_STREAM_INTERRUPTED", provider_attempts: attempts }
    );
  }

  if (!hasAnyConfigured) {
    throw Object.assign(
      new Error("No AI provider API key is configured for your account. Open Settings and add your Google Gemini, Groq, or OpenAI API key to start chatting."),
      {
        statusCode: 400,
        code: "USER_API_KEY_REQUIRED",
        setup_required: true,
        provider_attempts: attempts,
      }
    );
  }

  const allRateLimited = attempts.length > 0 && attempts.every((a) => a.outcome === "rate_limited");
  const allAuthFailed = attempts.length > 0 && attempts.every((a) => a.outcome === "auth_failed");
  const detail = `All configured AI providers failed (${attempts.map((a) => `${a.provider}/${a.model}:${a.outcome}`).slice(0, 5).join(", ")}).`;

  throw Object.assign(
    new Error(sanitizeErrorMessage(detail, providerCfg.secrets)),
    {
      statusCode: allRateLimited ? 429 : (allAuthFailed ? 401 : 503),
      code: allRateLimited ? "AI_RATE_LIMITED" : (allAuthFailed ? "USER_API_KEY_INVALID" : "AI_PROVIDER_UNAVAILABLE"),
      provider_attempts: attempts,
    }
  );
}

export async function generateChatResponse(body, historyFromStore = [], options = {}) {
  return executeProviderPipeline(body, historyFromStore, {
    stream: false,
    userKeys: options && options.userKeys ? options.userKeys : null,
  });
}

export async function streamChatResponse(body, historyFromStore = [], onDelta, options = {}) {
  return executeProviderPipeline(body, historyFromStore, {
    stream: true,
    onDelta,
    signal: options && options.signal,
    userKeys: options && options.userKeys ? options.userKeys : null,
  });
}
