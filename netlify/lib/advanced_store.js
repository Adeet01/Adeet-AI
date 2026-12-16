/**
 * Adeet AI — Encrypted Per-User Serverless Store for Advanced Capabilities
 * Uses Netlify Blobs (with local test store adapter fallback via oauth_common.js).
 * Strictly isolates every entity by verified caller uid and encrypts credentials with AES-256-GCM.
 */

const crypto = require("crypto");
const { decryptJson, encryptJson } = require("./oauth_common");

const SECRET_PATTERNS = [
  /Bearer\s+[A-Za-z0-9._\-~+/=]+/gi,
  /\b(AIza[A-Za-z0-9_\-]{12,}|sk-[A-Za-z0-9_\-]{10,}|gsk_[A-Za-z0-9_\-]{10,})\b/g,
  /\beyJ[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{10,}\b/g,
];

function uidHash(uid) {
  return crypto.createHash("sha256").update(String(uid || "")).digest("hex").slice(0, 32);
}

function keyFor(uid, ns) {
  return `adv:${ns}:${uidHash(uid)}`;
}

function redactSecrets(val, depth = 0) {
  if (depth > 6) return "[TRUNCATED]";
  if (typeof val === "string") {
    let s = val;
    for (const re of SECRET_PATTERNS) {
      s = s.replace(re, "[REDACTED]");
    }
    return s.slice(0, 1500);
  }
  if (Array.isArray(val)) return val.slice(0, 50).map((x) => redactSecrets(x, depth + 1));
  if (val && typeof val === "object") {
    const out = {};
    for (const [k, v] of Object.entries(val)) {
      const kl = k.toLowerCase();
      if (kl.includes("token") || kl.includes("secret") || kl.includes("password") || kl.includes("api_key") || kl === "authorization") {
        out[k] = v ? "[REDACTED]" : "";
      } else {
        out[k] = redactSecrets(v, depth + 1);
      }
    }
    return out;
  }
  return val;
}

async function checkUserRateLimit(store, uid, bucket, maxRequests = 30, windowSec = 60) {
  const rk = keyFor(uid, `rl:${bucket}`);
  const nowSec = Math.floor(Date.now() / 1000);
  const rec = (await store.get(rk, { type: "json" })) || { count: 0, reset_at: nowSec + windowSec };
  if (nowSec >= (rec.reset_at || 0)) {
    const fresh = { count: 1, reset_at: nowSec + windowSec };
    await store.setJSON(rk, fresh);
    return { allowed: true, remaining: maxRequests - 1, reset_at: fresh.reset_at };
  }
  if ((rec.count || 0) >= maxRequests) {
    return { allowed: false, remaining: 0, reset_at: rec.reset_at };
  }
  rec.count = (rec.count || 0) + 1;
  await store.setJSON(rk, rec);
  return { allowed: true, remaining: Math.max(0, maxRequests - rec.count), reset_at: rec.reset_at };
}

// ── Home Assistant Encrypted Config ──
async function saveSmartConfig(store, uid, provider, baseUrl, credentials, metadata = {}) {
  const pk = keyFor(uid, `smart_cfg:${provider}`);
  const payload = {
    id: `si_${crypto.randomBytes(6).toString("hex")}`,
    provider,
    base_url: String(baseUrl || "").trim().replace(/\/+$/, ""),
    encrypted_credentials: encryptJson(credentials || {}),
    metadata,
    status: "connected",
    last_verified_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  };
  await store.setJSON(pk, payload);
  return { id: payload.id, provider, base_url: payload.base_url, status: payload.status, last_verified_at: payload.last_verified_at };
}

async function getSmartConfig(store, uid, provider = "home_assistant") {
  const rec = await store.get(keyFor(uid, `smart_cfg:${provider}`), { type: "json" });
  if (!rec || !rec.encrypted_credentials) return null;
  const credentials = decryptJson(rec.encrypted_credentials);
  return {
    id: rec.id,
    provider: rec.provider,
    base_url: rec.base_url,
    credentials,
    metadata: rec.metadata || {},
    status: rec.status || "connected",
    last_verified_at: rec.last_verified_at || "",
  };
}

async function deleteSmartConfig(store, uid, provider = "home_assistant") {
  await store.delete(keyFor(uid, `smart_cfg:${provider}`));
  await store.delete(keyFor(uid, "smart_devices"));
  return true;
}

// ── Smart Rooms & Devices ──
async function getRooms(store, uid) {
  const d = (await store.get(keyFor(uid, "smart_rooms"), { type: "json" })) || { rooms: [] };
  return Array.isArray(d.rooms) ? d.rooms : [];
}

async function saveRoom(store, uid, name, icon = "home") {
  const clean = String(name || "").trim().slice(0, 60);
  if (!clean) throw new Error("Room name is required.");
  const norm = clean.toLowerCase();
  const rooms = await getRooms(store, uid);
  let found = rooms.find((r) => r.normalized_name === norm);
  if (found) {
    found.name = clean;
    found.icon = String(icon || found.icon || "home").slice(0, 32);
    found.updated_at = new Date().toISOString();
  } else {
    found = {
      id: `rm_${crypto.randomBytes(5).toString("hex")}`,
      name: clean,
      normalized_name: norm,
      icon: String(icon || "home").slice(0, 32),
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    rooms.push(found);
  }
  await store.setJSON(keyFor(uid, "smart_rooms"), { rooms });
  return found;
}

async function deleteRoom(store, uid, roomId) {
  const rooms = await getRooms(store, uid);
  const next = rooms.filter((r) => r.id !== roomId);
  if (next.length === rooms.length) return false;
  await store.setJSON(keyFor(uid, "smart_rooms"), { rooms: next });
  const devs = await getDevices(store, uid);
  await saveDevices(
    store,
    uid,
    devs.map((d) => (d.room_id === roomId ? Object.assign({}, d, { room_id: "" }) : d))
  );
  return true;
}

async function getDevices(store, uid) {
  const d = (await store.get(keyFor(uid, "smart_devices"), { type: "json" })) || { devices: [] };
  return Array.isArray(d.devices) ? d.devices : [];
}

async function saveDevices(store, uid, devices) {
  await store.setJSON(keyFor(uid, "smart_devices"), { devices: (devices || []).slice(0, 300), updated_at: new Date().toISOString() });
}

// ── Approvals ──
async function enqueueApproval(store, uid, { action_type, target_id = "", title, preview = {}, risk_level = "medium", requested_by = "assistant" }) {
  const dk = keyFor(uid, "approvals");
  const data = (await store.get(dk, { type: "json" })) || { items: [] };
  const item = {
    id: `apr_${crypto.randomBytes(6).toString("hex")}`,
    action_type,
    target_id,
    title: String(title || action_type).slice(0, 200),
    preview: redactSecrets(preview),
    risk_level,
    status: "pending",
    requested_by,
    decision_note: "",
    decided_at: "",
    created_at: new Date().toISOString(),
  };
  data.items = [item, ...(data.items || [])].slice(0, 100);
  await store.setJSON(dk, data);
  return item;
}

async function listApprovals(store, uid, status = null) {
  const data = (await store.get(keyFor(uid, "approvals"), { type: "json" })) || { items: [] };
  const items = Array.isArray(data.items) ? data.items : [];
  return status ? items.filter((i) => i.status === status) : items;
}

async function decideApproval(store, uid, approvalId, approve, note = "") {
  const dk = keyFor(uid, "approvals");
  const data = (await store.get(dk, { type: "json" })) || { items: [] };
  const idx = (data.items || []).findIndex((i) => i.id === approvalId);
  if (idx < 0) return null;
  data.items[idx] = Object.assign({}, data.items[idx], {
    status: approve ? "approved" : "rejected",
    decision_note: String(note || "").slice(0, 300),
    decided_at: new Date().toISOString(),
  });
  await store.setJSON(dk, data);
  return data.items[idx];
}

// ── Action History & Integration Events ──
async function appendHistory(store, uid, entry) {
  const dk = keyFor(uid, "action_history");
  const data = (await store.get(dk, { type: "json" })) || { items: [] };
  const rec = {
    id: `act_${crypto.randomBytes(6).toString("hex")}`,
    source: entry.source || "chat",
    tool_name: entry.tool_name || "",
    target_type: entry.target_type || "",
    target_id: entry.target_id || "",
    request: redactSecrets(entry.request || {}),
    result: redactSecrets(entry.result || {}),
    status: entry.status || "success",
    verified: Boolean(entry.verified),
    error_message: redactSecrets(entry.error_message || ""),
    created_at: new Date().toISOString(),
  };
  data.items = [rec, ...(data.items || [])].slice(0, 150);
  await store.setJSON(dk, data);
  return rec;
}

async function listHistory(store, uid, limit = 50) {
  const data = (await store.get(keyFor(uid, "action_history"), { type: "json" })) || { items: [] };
  return (data.items || []).slice(0, Math.max(1, Math.min(150, Number(limit) || 50)));
}

async function appendIntegrationEvent(store, uid, integration, eventType, severity = "info", details = {}) {
  const dk = keyFor(uid, "integration_events");
  const data = (await store.get(dk, { type: "json" })) || { items: [] };
  const ev = {
    id: `iev_${crypto.randomBytes(5).toString("hex")}`,
    integration,
    event_type: eventType,
    severity,
    details: redactSecrets(details),
    created_at: new Date().toISOString(),
  };
  data.items = [ev, ...(data.items || [])].slice(0, 120);
  await store.setJSON(dk, data);
  return ev;
}

// ── Automation Rules ──
async function getAutomations(store, uid) {
  const data = (await store.get(keyFor(uid, "automations"), { type: "json" })) || { rules: [] };
  return Array.isArray(data.rules) ? data.rules : [];
}

async function saveAutomations(store, uid, rules) {
  await store.setJSON(keyFor(uid, "automations"), { rules: (rules || []).slice(0, 100), updated_at: new Date().toISOString() });
}

// ── Instagram Content Calendar ──
async function listCalendar(store, uid) {
  const data = (await store.get(keyFor(uid, "ig_calendar"), { type: "json" })) || { items: [] };
  return Array.isArray(data.items) ? data.items : [];
}

async function saveCalendar(store, uid, items) {
  await store.setJSON(keyFor(uid, "ig_calendar"), { items: (items || []).slice(0, 120), updated_at: new Date().toISOString() });
}

module.exports = {
  appendHistory,
  appendIntegrationEvent,
  checkUserRateLimit,
  decideApproval,
  deleteRoom,
  deleteSmartConfig,
  enqueueApproval,
  getAutomations,
  getDevices,
  getRooms,
  getSmartConfig,
  listApprovals,
  listCalendar,
  listHistory,
  redactSecrets,
  saveAutomations,
  saveCalendar,
  saveDevices,
  saveRoom,
  saveSmartConfig,
};
