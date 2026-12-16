/**
 * Netlify Serverless Function: Home Assistant Smart Home Controller
 * Routes: /api/smart-home/status, /connect, /disconnect, /discover, /rooms, /devices, /devices/:id/room,
 *         /fans/compatibility, /control, /control-room, /history
 */

const { getStoreAdapter, jsonResp, preflightResp, verifyCaller } = require("../lib/oauth_common");
const { checkUserRateLimit, listHistory } = require("../lib/advanced_store");
const {
  ELECTRICAL_SAFETY_NOTICE,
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
} = require("../lib/smart_home_common");

function parsePath(event) {
  const raw = String((event && (event.rawUrl || event.path)) || "");
  let pathname = raw;
  try { if (raw.startsWith("http")) pathname = new URL(raw).pathname; } catch (_) {}
  pathname = pathname
    .replace(/^\/\.netlify\/functions\/smart-home/, "")
    .replace(/^\/api\/smart-home/, "");
  return "/" + pathname.replace(/^\/+|\/+$/g, "");
}

exports.handler = async (event) => {
  if (event.httpMethod === "OPTIONS") return preflightResp();
  const user = await verifyCaller(event);
  if (!user) return jsonResp(401, { status: "error", code: "AUTH_REQUIRED", message: "Authentication required." });

  const store = await getStoreAdapter(event);
  const route = parsePath(event);
  const method = (event.httpMethod || "GET").toUpperCase();
  const qs = event.queryStringParameters || {};
  let body = {};
  try { body = JSON.parse(event.body || "{}"); } catch (_) {}

  try {
    if (route === "/status" && method === "GET") {
      const cfg = await getSmartConfig(store, user.uid, "home_assistant");
      return jsonResp(200, {
        status: "success",
        connected: Boolean(cfg),
        base_url: cfg ? cfg.base_url : "",
        metadata: cfg ? cfg.metadata : {},
        last_verified_at: cfg ? cfg.last_verified_at : "",
        electrical_safety_notice: ELECTRICAL_SAFETY_NOTICE,
      });
    }

    if (route === "/connect" && method === "POST") {
      const res = await connectHomeAssistant(store, user.uid, body.base_url || "", body.access_token || "");
      return jsonResp(res.status === "success" ? 200 : 400, res);
    }

    if (route === "/disconnect" && (method === "POST" || method === "DELETE")) {
      await deleteSmartConfig(store, user.uid, "home_assistant");
      return jsonResp(200, { status: "success", disconnected: true, message: "Home Assistant disconnected." });
    }

    if (route === "/discover" && (method === "POST" || method === "GET")) {
      const res = await discoverDevices(store, user.uid);
      return jsonResp(res.status === "success" ? 200 : 400, res);
    }

    if (route === "/rooms" && method === "GET") {
      return jsonResp(200, { status: "success", rooms: await getRooms(store, user.uid) });
    }

    if (route === "/rooms" && method === "POST") {
      const room = await saveRoom(store, user.uid, body.name || "", body.icon || "home");
      return jsonResp(200, { status: "success", room });
    }

    const delRoom = route.match(/^\/rooms\/([^/]+)$/);
    if (delRoom && method === "DELETE") {
      const ok = await deleteRoom(store, user.uid, delRoom[1]);
      return jsonResp(ok ? 200 : 404, ok ? { status: "success", deleted: delRoom[1] } : { status: "error", message: "Room not found." });
    }

    if (route === "/devices" && method === "GET") {
      const devs = await getDevices(store, user.uid);
      const dom = qs.domain ? String(qs.domain).toLowerCase() : null;
      const roomId = qs.room_id ? String(qs.room_id) : null;
      const filtered = devs.filter((d) => (!dom || d.domain === dom) && (!roomId || d.room_id === roomId));
      return jsonResp(200, { status: "success", devices: filtered, electrical_safety_notice: ELECTRICAL_SAFETY_NOTICE });
    }

    if (route === "/devices/room" && method === "POST") {
      const devs = await getDevices(store, user.uid);
      const target = String(body.device_id || body.entity_id || "").trim();
      const dev = devs.find((d) => d.id === target || d.external_entity_id === target);
      if (!dev) return jsonResp(404, { status: "error", message: "Device not found for this user." });
      const roomName = String(body.room_name || body.room_id || "").trim();
      if (!roomName) {
        dev.room_id = "";
        dev.room_name = "Unassigned";
      } else {
        const rooms = await getRooms(store, user.uid);
        let rm = rooms.find((r) => r.id === roomName || r.normalized_name === roomName.toLowerCase());
        if (!rm) rm = await saveRoom(store, user.uid, roomName);
        dev.room_id = rm.id;
        dev.room_name = rm.name;
      }
      await saveDevices(store, user.uid, devs);
      return jsonResp(200, { status: "success", device: dev });
    }

    if (route === "/state" && method === "GET") {
      const res = await getLiveDeviceState(store, user.uid, qs.entity_id || qs.device || "");
      return jsonResp(res.status === "success" ? 200 : 400, res);
    }

    if (route === "/fans/compatibility" && method === "GET") {
      return jsonResp(200, await inspectFanCompatibility(store, user.uid, qs.device || null));
    }

    if (route === "/control" && method === "POST") {
      const rl = await checkUserRateLimit(store, user.uid, "ha_ctrl", 45, 60);
      if (!rl.allowed) return jsonResp(429, { status: "error", code: "RATE_LIMITED", message: "Smart home command rate limit reached." });
      const res = await controlDevice(store, user.uid, body.entity_id || body.device || "", body.action || "toggle", body.params || {}, "studio_ui");
      return jsonResp(res.status === "success" ? 200 : 400, res);
    }

    if (route === "/control-room" && method === "POST") {
      const rl = await checkUserRateLimit(store, user.uid, "ha_ctrl", 30, 60);
      if (!rl.allowed) return jsonResp(429, { status: "error", code: "RATE_LIMITED", message: "Smart home command rate limit reached." });
      const res = await controlRoom(store, user.uid, body.room_name || "", body.target_type || "lights", body.action || "turn_on", body.params || {}, "studio_ui");
      return jsonResp(res.status === "error" ? 400 : 200, res);
    }

    if (route === "/history" && method === "GET") {
      return jsonResp(200, { status: "success", history: await listHistory(store, user.uid, Number(qs.limit || 40)) });
    }

    return jsonResp(404, { status: "error", message: `Unknown smart-home route: ${route}` });
  } catch (e) {
    return jsonResp(500, { status: "error", message: e.message || "Smart Home error." });
  }
};
