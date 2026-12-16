/**
 * Pure CommonJS AI Bridge for CJS Netlify Functions (instagram-studio.js, command_tools.js).
 * Eliminates dynamic ESM imports so static bundlers package every dependency reliably.
 * Reads the exact same per-user AES-256-GCM vault (`adeet-ai-keys-vault`) with zero owner fallback.
 */

const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { decryptJson } = require("./oauth_common");

const PROVIDER_ORDER = ["gemini", "groq", "openai"];

function hashUid(uid) {
  return crypto.createHash("sha256").update(String(uid || ""), "utf8").digest("hex");
}

async function getKeysStoreCjs() {
  const testDir = (process.env.ADEET_LOCAL_TEST_STORE_DIR || "").trim();
  if (testDir || (!process.env.NETLIFY && !process.env.NETLIFY_BLOBS_CONTEXT)) {
    const baseDir = testDir || path.join(os.tmpdir(), "adeet_netlify_user_keys_dev");
    fs.mkdirSync(baseDir, { recursive: true });
    const fileFor = (k) => path.join(baseDir, crypto.createHash("sha256").update(k).digest("hex") + ".json");
    return {
      async get(key, opts) {
        const fp = fileFor(key);
        if (!fs.existsSync(fp)) return null;
        const raw = fs.readFileSync(fp, "utf8");
        return opts && opts.type === "json" ? JSON.parse(raw) : raw;
      },
    };
  }
  const { getStore } = require("@netlify/blobs");
  const store = getStore("adeet-ai-keys-vault");
  return { get: (k, opts) => store.get(k, opts) };
}

async function loadDecryptedUserKeys(uid) {
  const empty = { order: [...PROVIDER_ORDER], disabled: {}, keys: {} };
  if (!uid) return empty;
  const store = await getKeysStoreCjs();
  const ownerSha = hashUid(uid);
  const raw = await store.get(`user_ai_keys:${ownerSha}`, { type: "json" });
  if (!raw || !raw.enc) return empty;
  if (raw.owner_sha && raw.owner_sha !== ownerSha) return empty;
  let decrypted = null;
  try {
    decrypted = decryptJson(raw.enc);
  } catch (_) {
    return empty;
  }
  if (!decrypted || (decrypted.owner_sha && decrypted.owner_sha !== ownerSha)) return empty;
  const keys = {};
  const srcKeys = decrypted.keys && typeof decrypted.keys === "object" ? decrypted.keys : {};
  for (const p of PROVIDER_ORDER) {
    const entry = srcKeys[p];
    if (entry && typeof entry.api_key === "string" && entry.api_key.trim()) {
      keys[p] = entry.api_key.trim();
    }
  }
  const order = Array.isArray(decrypted.provider_order) && decrypted.provider_order.length
    ? decrypted.provider_order
    : [...PROVIDER_ORDER];
  return { order, disabled: decrypted.disabled || {}, keys };
}

async function generateWithUserAiCjs(uid, prompt, mode = "normal") {
  const cfg = await loadDecryptedUserKeys(uid);
  const avail = cfg.order.filter((p) => cfg.keys[p] && !cfg.disabled[p]);
  if (!avail.length) {
    return {
      status: "error",
      httpStatus: 400,
      code: "USER_API_KEY_REQUIRED",
      message: "No AI provider API key is configured for your account. Open Settings -> AI Provider & API Keys and add your Gemini, Groq, or OpenAI key.",
    };
  }

  let lastErr = "AI provider failed.";
  for (const prov of avail) {
    const key = cfg.keys[prov];
    try {
      if (prov === "gemini") {
        const model = "gemini-2.5-flash";
        const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "x-goog-api-key": key },
          body: JSON.stringify({ contents: [{ role: "user", parts: [{ text: String(prompt || "") }] }] }),
        });
        const j = await r.json().catch(() => ({}));
        const txt = j?.candidates?.[0]?.content?.parts?.map((p) => p.text || "").join("") || "";
        if (r.ok && txt) return { status: "success", provider: "gemini", model, reply: txt };
        lastErr = (j.error && j.error.message) || `Gemini HTTP ${r.status}`;
      } else if (prov === "groq" || prov === "openai") {
        const url = prov === "groq" ? "https://api.groq.com/openai/v1/chat/completions" : "https://api.openai.com/v1/chat/completions";
        const model = prov === "groq" ? "llama-3.3-70b-versatile" : "gpt-4o-mini";
        const r = await fetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
          body: JSON.stringify({
            model,
            messages: [
              { role: "system", content: `You are Adeet AI operating in ${mode} mode.` },
              { role: "user", content: String(prompt || "") },
            ],
          }),
        });
        const j = await r.json().catch(() => ({}));
        const txt = j?.choices?.[0]?.message?.content || "";
        if (r.ok && txt) return { status: "success", provider: prov, model, reply: txt };
        lastErr = (j.error && j.error.message) || `${prov} HTTP ${r.status}`;
      }
    } catch (e) {
      lastErr = e.message || `${prov} error`;
    }
  }
  return { status: "error", httpStatus: 502, code: "ALL_PROVIDERS_FAILED", message: lastErr };
}

module.exports = {
  generateWithUserAiCjs,
  loadDecryptedUserKeys,
};
