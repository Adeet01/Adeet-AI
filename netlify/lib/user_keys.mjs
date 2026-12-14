/**
 * Adeet AI — Per-User Encrypted AI Provider Key Vault (Netlify Blobs + AES-256-GCM)
 * Strict user isolation: records are keyed and bound by SHA-256(uid) and encrypted
 * with AES-256-GCM via oauth_common.encryptJson / decryptJson.
 * Raw API keys are NEVER returned in summaries, logs, or error messages.
 */

import crypto from "crypto";
import fs from "fs";
import os from "os";
import path from "path";
import oauthCommon from "./oauth_common.js";

export const VALID_PROVIDERS = ["gemini", "groq", "openai"];

export function hashUid(uid) {
  return crypto.createHash("sha256").update(String(uid || ""), "utf8").digest("hex");
}

function userVaultRecordKey(uid) {
  return `user_ai_keys:${hashUid(uid)}`;
}

export async function getUserKeysStore() {
  const testDir = (process.env.ADEET_LOCAL_TEST_STORE_DIR || "").trim();
  if (testDir || (!process.env.NETLIFY && !process.env.NETLIFY_BLOBS_CONTEXT)) {
    const baseDir = testDir || path.join(os.tmpdir(), "adeet_netlify_user_keys_dev");
    fs.mkdirSync(baseDir, { recursive: true });
    const fileFor = (k) => path.join(baseDir, crypto.createHash("sha256").update(k).digest("hex") + ".json");
    return {
      mode: "local_dev_fs",
      async get(key, opts) {
        const fp = fileFor(key);
        if (!fs.existsSync(fp)) return null;
        const raw = fs.readFileSync(fp, "utf8");
        return opts && opts.type === "json" ? JSON.parse(raw) : raw;
      },
      async setJSON(key, val) {
        fs.writeFileSync(fileFor(key), JSON.stringify(val), "utf8");
      },
      async delete(key) {
        const fp = fileFor(key);
        if (fs.existsSync(fp)) fs.unlinkSync(fp);
      },
    };
  }
  const { getStore } = await import("@netlify/blobs");
  const store = getStore("adeet-ai-keys-vault");
  return {
    mode: "netlify-blobs",
    get: (k, opts) => store.get(k, opts),
    setJSON: (k, v) => store.setJSON(k, v),
    delete: (k) => store.delete(k),
  };
}

export function normalizeProviderOrder(order, primary = "") {
  const seen = new Set();
  const out = [];
  const pref = String(primary || "").trim().toLowerCase();
  if (VALID_PROVIDERS.includes(pref)) {
    seen.add(pref);
    out.push(pref);
  }
  if (Array.isArray(order)) {
    for (const item of order) {
      const p = String(item || "").trim().toLowerCase();
      if (VALID_PROVIDERS.includes(p) && !seen.has(p)) {
        seen.add(p);
        out.push(p);
      }
    }
  }
  for (const p of VALID_PROVIDERS) {
    if (!seen.has(p)) {
      seen.add(p);
      out.push(p);
    }
  }
  return out;
}

export function maskApiKey(rawKey) {
  const s = String(rawKey || "").trim();
  if (!s) return "";
  if (s.length <= 8) return "****";
  return `${s.slice(0, 4)}...${s.slice(-4)}`;
}

export function validateApiKeyInput(provider, rawKey) {
  const p = String(provider || "").trim().toLowerCase();
  if (!VALID_PROVIDERS.includes(p)) {
    return { ok: false, message: "Unsupported AI provider. Supported: gemini, groq, openai." };
  }
  const clean = String(rawKey || "").trim();
  if (!clean) {
    return { ok: false, message: `API key for ${p} cannot be empty.` };
  }
  if (clean.includes("...") || clean.includes("****") || clean.includes("\u2022") || /\[REDACTED\]/i.test(clean)) {
    return { ok: false, message: `Provide a full unmasked API key for ${p}.` };
  }
  if (clean.length < 12 || clean.length > 512) {
    return { ok: false, message: `API key for ${p} has an invalid length.` };
  }
  if (/\s/.test(clean)) {
    return { ok: false, message: `API key for ${p} must not contain spaces or newlines.` };
  }
  return { ok: true, provider: p, api_key: clean };
}

function emptyVault(uid) {
  return {
    owner_sha: hashUid(uid),
    provider_order: [...VALID_PROVIDERS],
    disabled: { gemini: false, groq: false, openai: false },
    keys: {},
  };
}

export async function loadUserKeyVault(store, uid) {
  if (!store || !uid) throw Object.assign(new Error("Missing user store context."), { statusCode: 400 });
  const ownerSha = hashUid(uid);
  const raw = await store.get(userVaultRecordKey(uid), { type: "json" });
  if (!raw || !raw.enc) return emptyVault(uid);
  if (raw.owner_sha && raw.owner_sha !== ownerSha) {
    throw Object.assign(new Error("Key vault ownership mismatch."), { statusCode: 403, code: "FORBIDDEN" });
  }
  const decrypted = oauthCommon.decryptJson(raw.enc);
  if (!decrypted || decrypted.owner_sha !== ownerSha) {
    throw Object.assign(new Error("Decrypted key vault ownership mismatch."), { statusCode: 403, code: "FORBIDDEN" });
  }
  const cleanKeys = {};
  const srcKeys = decrypted.keys && typeof decrypted.keys === "object" ? decrypted.keys : {};
  for (const p of VALID_PROVIDERS) {
    const entry = srcKeys[p];
    if (entry && typeof entry.api_key === "string" && entry.api_key.trim()) {
      cleanKeys[p] = {
        api_key: entry.api_key.trim(),
        model: typeof entry.model === "string" && entry.model.trim() ? entry.model.trim().slice(0, 80) : null,
        updated_at: Number(entry.updated_at || raw.updated_at || Date.now()),
      };
    }
  }
  const srcDisabled = decrypted.disabled && typeof decrypted.disabled === "object" ? decrypted.disabled : {};
  return {
    owner_sha: ownerSha,
    provider_order: normalizeProviderOrder(decrypted.provider_order),
    disabled: {
      gemini: Boolean(srcDisabled.gemini),
      groq: Boolean(srcDisabled.groq),
      openai: Boolean(srcDisabled.openai),
    },
    keys: cleanKeys,
  };
}

export async function saveUserKeyVault(store, uid, vault) {
  const ownerSha = hashUid(uid);
  const payload = {
    owner_sha: ownerSha,
    provider_order: normalizeProviderOrder(vault && vault.provider_order),
    disabled: {
      gemini: Boolean(vault && vault.disabled && vault.disabled.gemini),
      groq: Boolean(vault && vault.disabled && vault.disabled.groq),
      openai: Boolean(vault && vault.disabled && vault.disabled.openai),
    },
    keys: {},
  };
  for (const p of VALID_PROVIDERS) {
    const entry = vault && vault.keys && vault.keys[p];
    if (entry && typeof entry.api_key === "string" && entry.api_key.trim()) {
      payload.keys[p] = {
        api_key: entry.api_key.trim(),
        model: typeof entry.model === "string" && entry.model.trim() ? entry.model.trim().slice(0, 80) : null,
        updated_at: Number(entry.updated_at || Date.now()),
      };
    }
  }
  const now = Date.now();
  const enc = oauthCommon.encryptJson(payload);
  await store.setJSON(userVaultRecordKey(uid), {
    v: 1,
    alg: "aes-256-gcm",
    owner_sha: ownerSha,
    updated_at: now,
    enc,
  });
  return payload;
}

export async function setUserProviderKey(store, uid, provider, rawKey, opts = {}) {
  const checked = validateApiKeyInput(provider, rawKey);
  if (!checked.ok) {
    throw Object.assign(new Error(checked.message), { statusCode: 400, code: "INVALID_API_KEY" });
  }
  const vault = await loadUserKeyVault(store, uid);
  const modelClean = typeof opts.model === "string" && opts.model.trim() ? opts.model.trim().slice(0, 80) : null;
  const prev = vault.keys[checked.provider] || {};
  vault.keys[checked.provider] = {
    api_key: checked.api_key,
    model: modelClean !== null ? modelClean : (prev.model || null),
    updated_at: Date.now(),
  };
  if (typeof opts.enabled === "boolean") {
    vault.disabled[checked.provider] = !opts.enabled;
  } else {
    vault.disabled[checked.provider] = false;
  }
  if (opts.provider_order || opts.primary) {
    vault.provider_order = normalizeProviderOrder(opts.provider_order || vault.provider_order, opts.primary);
  }
  return saveUserKeyVault(store, uid, vault);
}

export async function updateUserKeyPreferences(store, uid, { provider_order, primary, disabled, models } = {}) {
  const vault = await loadUserKeyVault(store, uid);
  if (provider_order || primary) {
    vault.provider_order = normalizeProviderOrder(provider_order || vault.provider_order, primary);
  }
  if (disabled && typeof disabled === "object") {
    for (const p of VALID_PROVIDERS) {
      if (Object.prototype.hasOwnProperty.call(disabled, p)) {
        vault.disabled[p] = Boolean(disabled[p]);
      }
    }
  }
  if (models && typeof models === "object") {
    for (const p of VALID_PROVIDERS) {
      if (Object.prototype.hasOwnProperty.call(models, p) && vault.keys[p]) {
        const m = String(models[p] || "").trim().slice(0, 80);
        vault.keys[p].model = m || null;
      }
    }
  }
  return saveUserKeyVault(store, uid, vault);
}

export async function deleteUserProviderKey(store, uid, provider) {
  const p = String(provider || "").trim().toLowerCase();
  if (!VALID_PROVIDERS.includes(p)) {
    throw Object.assign(new Error("Unsupported AI provider. Supported: gemini, groq, openai."), {
      statusCode: 400,
      code: "INVALID_PROVIDER",
    });
  }
  const vault = await loadUserKeyVault(store, uid);
  const existed = Boolean(vault.keys[p]);
  delete vault.keys[p];
  const saved = await saveUserKeyVault(store, uid, vault);
  return { existed, vault: saved };
}

export async function deleteAllUserKeys(store, uid) {
  const key = userVaultRecordKey(uid);
  if (typeof store.delete === "function") {
    await store.delete(key);
    return emptyVault(uid);
  }
  return saveUserKeyVault(store, uid, emptyVault(uid));
}

export function toSafeKeySummary(vault) {
  const providers = {};
  let configuredCount = 0;
  for (const p of VALID_PROVIDERS) {
    const entry = vault && vault.keys && vault.keys[p];
    const configured = Boolean(entry && entry.api_key);
    if (configured) configuredCount += 1;
    providers[p] = {
      configured,
      masked: configured ? maskApiKey(entry.api_key) : "",
      enabled: !(vault && vault.disabled && vault.disabled[p]),
      model: configured ? (entry.model || null) : null,
      updated_at: configured ? (entry.updated_at || null) : null,
    };
  }
  return {
    encryption: "AES-256-GCM",
    storage: "netlify-blobs-per-user-vault",
    provider_order: normalizeProviderOrder(vault && vault.provider_order),
    configured_count: configuredCount,
    providers,
  };
}
