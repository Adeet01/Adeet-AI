/**
 * Netlify Serverless Function: Computer Use Status & Boundary Check.
 * Screen capture and Windows UI Automation require the Local Desktop Worker running on the user's PC.
 */

const { jsonResp, preflightResp, verifyCaller } = require("../lib/oauth_common");

exports.handler = async (event) => {
  if (event.httpMethod === "OPTIONS") return preflightResp();
  const user = await verifyCaller(event);
  if (!user) return jsonResp(401, { status: "error", code: "AUTH_REQUIRED", message: "Authentication required." });

  const path = String(event.path || "");
  if (path.endsWith("/status")) {
    return jsonResp(200, {
      status: "success",
      indicator: {
        desktop_control_enabled: false,
        screen_capture_enabled: false,
        capturing_now: false,
        local_worker_connected: false,
        privacy_disclosure: "Cloud serverless workers never have direct access to your local PC screen or desktop windows. Use Adeet AI Desktop or pair your PC for local Computer Use.",
      },
      adapters: {
        windows: { supported_on_host: false, requires_local_worker: true },
        cloud: { supported_on_host: true, capabilities: ["goal_planning", "connected_apis", "scheduled_monitoring"] },
      },
    });
  }

  return jsonResp(403, {
    status: "blocked",
    code: "LOCAL_WORKER_REQUIRED",
    message: "Direct screen inspection and desktop clicks run only through the paired Local Desktop Worker on your PC, never from cloud workers alone.",
  });
};
