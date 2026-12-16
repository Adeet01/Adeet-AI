/**
 * Adeet AI — Home Assistant Smart Home Core (Netlify Functions)
 * Encrypts HA Long-Lived Access Tokens in per-user vault (AES-256-GCM),
 * blocks loopback/private/metadata SSRF from public serverless runtime, discovers HA entities,
 * verifies Fan (IR/RF/Smart) & Light (Smart/Relay) compatibility, and ALWAYS verifies state post-command.
 */

const net = require("net");
const dns = require("dns").promises;
const crypto = require("crypto");
const {
  appendHistory,
  appendIntegrationEvent,
  getDevices,
  getRooms,
  getSmartConfig,
  saveDevices,
  saveRoom,
  saveSmartConfig,
  deleteRoom,
  deleteSmartConfig,
} = require("./advanced_store");

const ELECTRICAL_SAFETY_NOTICE =
  "Normal (non-smart) household lighting circuits require certified smart switches or relays " +
  "installed by a qualified electrician in compliance with local electrical codes.";

function isPrivateOrBlockedIp(ip) {
  if (net.isIPv4(ip)) {
    const p = ip.split(".").map(Number);
    if (p[0] === 10 || p[0] === 127 || p[0] === 0) return true;
    if (p[0] === 169 && p[1] === 254) return true;
    if (p[0] === 172 && p[1] >= 16 && p[1] <= 31) return true;
    if (p[0] === 192 && p[1] === 168) return true;
    return false;
  }
  const low = String(ip || "").toLowerCase();
  return low === "::1" || low.startsWith("fc") || low.startsWith("fd") || low.startsWith("fe80");
}

async function validateServerlessHaUrl(rawUrl) {
  const clean = String(rawUrl || "").trim().replace(/\/+$/, "");
  if (!clean) return { ok: false, error: "Home Assistant URL is required." };
  let parsed;
  try { parsed = new URL(clean); } catch (_) { return { ok: false, error: "Invalid Home Assistant URL." }; }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    return { ok: false, error: "URL must use https:// (recommended) or http://." };
  }
  const host = (parsed.hostname || "").toLowerCase();
  if (host === "localhost" || host.endsWith(".local") || host === "metadata.google.internal") {
    return {
      ok: false,
      error: "Cloud serverless backend cannot reach local LAN hosts (.local/localhost). Use your Home Assistant Cloud (Nabu Casa) HTTPS URL on cloud/mobile, or connect from the Adeet AI Windows desktop app on your home LAN.",
    };
  }
  if (net.isIP(host) && isPrivateOrBlockedIp(host)) {
    return {
      ok: false,
      error: "Blocked private/loopback IP from public cloud backend. Use Nabu Casa HTTPS or Windows local backend.",
    };
  }
  if (!net.isIP(host) && !(process.env.ADEET_LOCAL_TEST_STORE_DIR || "").trim()) {
    try {
      const addrs = await dns.lookup(host, { all: true });
      if (addrs.some((a) => isPrivateOrBlockedIp(a.address))) {
        return { ok: false, error: "Home Assistant host resolves to a private/internal IP blocked on public cloud backend." };
      }
    } catch (_) {
      return { ok: false, error: `DNS lookup failed for ${host}` };
    }
  }
  return { ok: true, url: clean };
}

function classifyDevice(entity) {
  const eid = String(entity.entity_id || "").trim();
  const domain = eid.includes(".") ? eid.split(".")[0] : "unknown";
  const attrs = entity.attributes || {};
  const friendly = String(attrs.friendly_name || eid);
  const stLower = String(entity.state || "unknown").toLowerCase();
  const available = !["unavailable", "unknown", ""].includes(stLower);
  const blob = `${eid} ${friendly} ${JSON.stringify(attrs)}`.toLowerCase();

  let hardwareType = "smart_native";
  let bridgeInfo = {};
  let deviceClass = String(attrs.device_class || "");

  if (domain === "fan") {
    if (/(broadlink|infrared|smartir|\bir\b|_ir)/.test(blob)) {
      hardwareType = "ir_bridge";
      bridgeInfo = { protocol: "IR", requires_bridge: true, bridge_hint: "Infrared bridge (e.g. Broadlink / SmartIR)" };
    } else if (/(bond|sonoff_rf|\brf\b|_rf|433)/.test(blob)) {
      hardwareType = "rf_bridge";
      bridgeInfo = { protocol: "RF", requires_bridge: true, bridge_hint: "RF bridge (e.g. Bond / Sonoff RF)" };
    } else {
      hardwareType = "smart_fan";
      bridgeInfo = { protocol: "native_smart", requires_bridge: false };
    }
  } else if (domain === "remote") {
    hardwareType = "ir_rf_bridge";
    bridgeInfo = { protocol: "IR/RF", requires_bridge: false };
  } else if (domain === "light") {
    const cm = Array.isArray(attrs.supported_color_modes) ? attrs.supported_color_modes : [];
    hardwareType = blob.includes("relay") || (cm.length === 1 && cm[0] === "onoff") ? "relay_switch_light" : "smart_wifi_light";
  } else if (domain === "switch") {
    const isLightRelay = /(light|lamp|bulb|ceiling|chandelier|relay|sconce)/.test(blob);
    hardwareType = isLightRelay ? "normal_light_relay" : "smart_switch";
    if (isLightRelay) {
      deviceClass = "light_relay";
      bridgeInfo = { safety_notice: ELECTRICAL_SAFETY_NOTICE };
    }
  }

  const cm = Array.isArray(attrs.supported_color_modes) ? attrs.supported_color_modes : [];
  const capabilities = {
    power: ["light", "fan", "switch"].includes(domain),
    brightness: domain === "light" && cm.some((m) => ["brightness", "color_temp", "hs", "xy", "rgb", "rgbw", "rgbww"].includes(m)),
    color: domain === "light" && cm.some((m) => ["hs", "xy", "rgb", "rgbw", "rgbww"].includes(m)),
    color_temp: domain === "light" && cm.includes("color_temp"),
    fan_speed: domain === "fan" && (attrs.percentage != null || Boolean(Number(attrs.supported_features || 0) & 1)),
    fan_presets: domain === "fan" && Array.isArray(attrs.preset_modes) ? attrs.preset_modes : [],
  };

  return {
    external_entity_id: eid,
    domain,
    name: friendly,
    device_class: deviceClass,
    hardware_type: hardwareType,
    bridge_info: bridgeInfo,
    capabilities,
    state: {
      state: entity.state,
      attributes: attrs,
      last_changed: entity.last_changed || "",
      last_updated: entity.last_updated || "",
    },
    available,
  };
}

function haHeaders(token) {
  return {
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
    Accept: "application/json",
  };
}

async function connectHomeAssistant(store, uid, baseUrl, accessToken) {
  const chk = await validateServerlessHaUrl(baseUrl);
  if (!chk.ok) return { status: "error", message: chk.error };
  const tok = String(accessToken || "").trim();
  if (tok.length < 12) return { status: "error", message: "Valid Home Assistant Long-Lived Access Token required." };

  const r = await fetch(`${chk.url}/api/config`, { headers: haHeaders(tok) }).catch((e) => ({ ok: false, _err: e.message }));
  if (!r || !r.ok) {
    if (r && (r.status === 401 || r.status === 403)) return { status: "error", code: "HA_AUTH_FAILED", message: "Home Assistant rejected access token." };
    return { status: "error", code: "HA_UNREACHABLE", message: (r && r._err) || `Home Assistant returned HTTP ${r && r.status}` };
  }
  const cfg = await r.json().catch(() => ({}));
  const meta = { location_name: cfg.location_name || "Home", version: cfg.version || "", time_zone: cfg.time_zone || "" };
  const saved = await saveSmartConfig(store, uid, "home_assistant", chk.url, { access_token: tok }, meta);
  await appendIntegrationEvent(store, uid, "home_assistant", "connected", "info", { base_url: chk.url, ...meta });
  const disc = await discoverDevices(store, uid);
  return { status: "success", integration: saved, metadata: meta, discovered_count: disc.count || 0 };
}

async function discoverDevices(store, uid) {
  const cfg = await getSmartConfig(store, uid, "home_assistant");
  if (!cfg) return { status: "error", code: "HA_NOT_CONNECTED", message: "Home Assistant not connected." };
  const tok = (cfg.credentials && cfg.credentials.access_token) || "";
  const r = await fetch(`${cfg.base_url}/api/states`, { headers: haHeaders(tok) }).catch((e) => ({ ok: false, _err: e.message }));
  if (!r || !r.ok) return { status: "error", code: "HA_UNREACHABLE", message: (r && r._err) || `HTTP ${r && r.status}` };
  const entities = (await r.json().catch(() => [])) || [];

  const prevDevs = await getDevices(store, uid);
  const prevByEid = new Map(prevDevs.map((d) => [d.external_entity_id, d]));
  const rooms = await getRooms(store, uid);
  const roomsById = new Map(rooms.map((rm) => [rm.id, rm.name]));
  const supported = new Set(["light", "fan", "switch", "remote", "climate", "cover", "scene", "script"]);
  const nextDevs = [];
  const newlyUnavailable = [];

  for (const ent of entities) {
    const eid = String(ent.entity_id || "");
    const dom = eid.includes(".") ? eid.split(".")[0] : "";
    if (!supported.has(dom)) continue;
    const cls = classifyDevice(ent);
    const old = prevByEid.get(eid);
    if (old && old.available && !cls.available) newlyUnavailable.push(cls.name);
    const roomId = (old && old.room_id) || "";
    nextDevs.push(
      Object.assign(
        {
          id: (old && old.id) || `dev_${crypto.randomBytes(5).toString("hex")}`,
          room_id: roomId,
          room_name: roomsById.get(roomId) || "Unassigned",
          last_seen_at: new Date().toISOString(),
        },
        cls
      )
    );
  }
  await saveDevices(store, uid, nextDevs);
  if (newlyUnavailable.length) {
    await appendIntegrationEvent(store, uid, "home_assistant", "devices_unavailable", "warning", { devices: newlyUnavailable });
  }
  return { status: "success", count: nextDevs.length, devices: nextDevs, newly_unavailable: newlyUnavailable };
}

async function getLiveDeviceState(store, uid, ref) {
  const cfg = await getSmartConfig(store, uid, "home_assistant");
  if (!cfg) return { status: "error", code: "HA_NOT_CONNECTED", message: "Home Assistant not connected." };
  const devs = await getDevices(store, uid);
  const q = String(ref || "").trim().toLowerCase();
  const dev = devs.find((d) => d.id.toLowerCase() === q || d.external_entity_id.toLowerCase() === q)
    || devs.find((d) => d.name.toLowerCase() === q)
    || devs.find((d) => d.name.toLowerCase().includes(q));
  if (!dev) return { status: "error", code: "DEVICE_NOT_FOUND", message: `Device '${ref}' not found.` };

  const tok = (cfg.credentials && cfg.credentials.access_token) || "";
  const r = await fetch(`${cfg.base_url}/api/states/${encodeURIComponent(dev.external_entity_id)}`, { headers: haHeaders(tok) }).catch(() => null);
  if (!r || !r.ok) return { status: "error", message: `Unable to verify state of ${dev.name}.` };
  const ent = await r.json();
  const cls = classifyDevice(ent);
  Object.assign(dev, cls, { last_seen_at: new Date().toISOString() });
  await saveDevices(store, uid, devs);
  return { status: "success", device: dev, verified_state: cls.state.state, available: cls.available };
}

async function controlDevice(store, uid, ref, action, params = {}, source = "chat") {
  const cfg = await getSmartConfig(store, uid, "home_assistant");
  if (!cfg) return { status: "error", code: "HA_NOT_CONNECTED", message: "Home Assistant is not connected." };
  const devs = await getDevices(store, uid);
  const q = String(ref || "").trim().toLowerCase();
  let dev = devs.find((d) => d.id.toLowerCase() === q || d.external_entity_id.toLowerCase() === q)
    || devs.find((d) => d.name.toLowerCase() === q)
    || devs.find((d) => d.name.toLowerCase().includes(q));
  if (!dev) return { status: "error", code: "DEVICE_NOT_FOUND", message: `Device '${ref}' not found.` };
  if (!dev.available) {
    const chk = await getLiveDeviceState(store, uid, dev.external_entity_id);
    if (!chk.available) {
      await appendHistory(store, uid, { source, tool_name: "home_control_device", target_type: dev.domain, target_id: dev.external_entity_id, request: { action }, status: "unavailable", verified: false, error_message: "Device unavailable" });
      return { status: "error", code: "DEVICE_UNAVAILABLE", message: `${dev.name} is currently unavailable.` };
    }
    dev = chk.device;
  }

  const dom = dev.domain;
  const act = String(action || "").toLowerCase();
  const payload = { entity_id: dev.external_entity_id };
  let service = "";
  let expectedState = null;

  if (["on", "turn_on", "power_on", "start"].includes(act)) {
    service = "turn_on";
    expectedState = "on";
    if (dom === "light") {
      if (params.brightness_pct != null) payload.brightness_pct = Math.max(1, Math.min(100, Number(params.brightness_pct)));
      if (Array.isArray(params.rgb_color) && params.rgb_color.length === 3) {
        if (!dev.capabilities || !dev.capabilities.color) return { status: "error", code: "UNSUPPORTED_CAPABILITY", message: `${dev.name} does not support RGB color.` };
        payload.rgb_color = params.rgb_color.map((c) => Math.max(0, Math.min(255, Number(c))));
      }
    } else if (dom === "fan" && params.percentage != null) {
      payload.percentage = Math.max(1, Math.min(100, Number(params.percentage)));
    }
  } else if (["off", "turn_off", "power_off", "stop"].includes(act)) {
    service = "turn_off";
    expectedState = "off";
  } else if (act === "toggle") {
    service = "toggle";
  } else if (dom === "fan" && ["set_speed", "set_percentage", "speed"].includes(act)) {
    const pct = Number(params.percentage != null ? params.percentage : (params.speed != null ? params.speed : 50));
    if (pct <= 0) { service = "turn_off"; expectedState = "off"; }
    else { service = "set_percentage"; payload.percentage = Math.max(1, Math.min(100, pct)); expectedState = "on"; }
  } else if (dom === "light" && ["set_brightness", "brightness"].includes(act)) {
    service = "turn_on";
    payload.brightness_pct = Math.max(1, Math.min(100, Number(params.brightness_pct || params.brightness || 80)));
    expectedState = "on";
  } else {
    return { status: "error", message: `Unsupported action '${action}' for ${dom}.` };
  }

  const tok = (cfg.credentials && cfg.credentials.access_token) || "";
  const resp = await fetch(`${cfg.base_url}/api/services/${dom}/${service}`, {
    method: "POST",
    headers: haHeaders(tok),
    body: JSON.stringify(payload),
  }).catch((e) => ({ ok: false, _err: e.message }));
  if (!resp || !resp.ok) {
    const msg = (resp && resp._err) || `HA service ${dom}.${service} returned HTTP ${resp && resp.status}`;
    await appendHistory(store, uid, { source, tool_name: "home_control_device", target_type: dom, target_id: dev.external_entity_id, request: payload, status: "failed", verified: false, error_message: msg });
    return { status: "error", message: msg };
  }

  const verify = await getLiveDeviceState(store, uid, dev.external_entity_id);
  if (verify.status !== "success") {
    return { status: "error", code: "VERIFICATION_FAILED", message: `Sent ${service} to ${dev.name}, but state could not be verified.` };
  }
  const actual = String(verify.verified_state || "").toLowerCase();
  const match = expectedState === null || actual === expectedState;
  await appendHistory(store, uid, {
    source,
    tool_name: "home_control_device",
    target_type: dom,
    target_id: dev.external_entity_id,
    request: payload,
    result: { verified_state: actual },
    status: match ? "success" : "mismatch",
    verified: match,
    error_message: match ? "" : `Expected ${expectedState}, got ${actual}`,
  });
  if (!match) return { status: "error", code: "STATE_VERIFICATION_MISMATCH", actual_state: actual, message: `${dev.name} reported '${actual}' instead of '${expectedState}'.` };
  return { status: "success", verified: true, device: verify.device, verified_state: actual, message: `${dev.name} is now ${actual} (verified).` };
}

async function controlRoom(store, uid, roomName, targetType = "lights", action = "turn_on", params = {}, source = "chat") {
  const rn = String(roomName || "").trim().toLowerCase();
  const devs = await getDevices(store, uid);
  const rooms = await getRooms(store, uid);
  let scoped;
  if (["all", "*", "house", "home"].includes(rn)) {
    scoped = devs;
  } else {
    const rm = rooms.find((r) => r.normalized_name === rn || r.normalized_name.includes(rn));
    scoped = rm ? devs.filter((d) => d.room_id === rm.id || d.name.toLowerCase().includes(rn)) : devs.filter((d) => d.name.toLowerCase().includes(rn) || (d.room_name || "").toLowerCase().includes(rn));
  }
  const tt = String(targetType || "lights").toLowerCase();
  const targets = ["light", "lights"].includes(tt)
    ? scoped.filter((d) => d.domain === "light" || d.hardware_type === "normal_light_relay")
    : (["fan", "fans"].includes(tt) ? scoped.filter((d) => d.domain === "fan") : scoped);
  if (!targets.length) return { status: "error", message: `No authorized ${tt} found for '${roomName}'.` };

  const results = [];
  for (const t of targets) {
    results.push(await controlDevice(store, uid, t.external_entity_id, action, params, source));
  }
  const okCnt = results.filter((r) => r.status === "success").length;
  return {
    status: okCnt === results.length ? "success" : (okCnt > 0 ? "partial" : "error"),
    room: roomName,
    target_type: tt,
    succeeded: okCnt,
    total: results.length,
    results,
    message: `Verified ${okCnt}/${results.length} ${tt} in ${roomName}.`,
  };
}

async function inspectFanCompatibility(store, uid, ref = null) {
  const devs = await getDevices(store, uid);
  let fans = devs.filter((d) => d.domain === "fan");
  const bridges = devs.filter((d) => d.domain === "remote" || ["ir_bridge", "rf_bridge", "ir_rf_bridge"].includes(d.hardware_type));
  if (ref) {
    const q = String(ref).toLowerCase();
    fans = fans.filter((f) => f.external_entity_id.toLowerCase() === q || f.name.toLowerCase().includes(q));
  }
  return {
    status: "success",
    fans: fans.map((f) => ({
      entity_id: f.external_entity_id,
      name: f.name,
      available: f.available,
      detected_protocol: f.hardware_type === "smart_fan" ? "Native Smart" : (f.hardware_type === "ir_bridge" ? "IR Bridge" : (f.hardware_type === "rf_bridge" ? "RF Bridge" : "Proprietary/Unknown")),
      bridge_info: f.bridge_info,
      capabilities: f.capabilities,
    })),
    ir_rf_bridges: bridges.map((b) => ({ entity_id: b.external_entity_id, name: b.name, available: b.available })),
  };
}

module.exports = {
  ELECTRICAL_SAFETY_NOTICE,
  classifyDevice,
  connectHomeAssistant,
  controlDevice,
  controlRoom,
  deleteRoom,
  deleteSmartConfig,
  discoverDevices,
  getDevices,
  getLiveDeviceState,
  getRooms,
  getSmartConfig,
  inspectFanCompatibility,
  saveDevices,
  saveRoom,
};
