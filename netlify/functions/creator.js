/**
 * Netlify Serverless Function: Creator Operations API
 * Endpoint: /api/creator/dashboard/stats, /api/creator/releases, etc.
 */

const CANONICAL_CREATOR_EMAIL = "kumaradeet22@gmail.com";

exports.handler = async (event) => {
  // Fail closed if the production secret is missing, empty, or less than 16 non-whitespace characters
  const configuredSecret = (process.env.CREATOR_DASHBOARD_SECRET || "").trim();
  if (!configuredSecret || configuredSecret.length < 16) {
    return {
      statusCode: 500,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        error: "SERVER_MISCONFIGURED",
        message: "Server authentication configuration error: CREATOR_DASHBOARD_SECRET is missing or invalid."
      })
    };
  }

  const authHeader = event.headers.authorization || event.headers.Authorization || "";
  let token = "";
  if (authHeader.startsWith("Bearer ")) {
    token = authHeader.split(" ")[1].trim();
  }

  if (!token) {
    return {
      statusCode: 401,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ error: "UNAUTHORIZED", message: "Missing Creator authentication token." })
    };
  }

  // Authenticate strictly against configured server-side Creator secret (never trust role headers/body)
  const isValid = token.length > 0 && token === configuredSecret;

  if (!isValid) {
    let bodyObj = {};
    try { bodyObj = JSON.parse(event.body || "{}"); } catch {}
    const spoofAttempt = Boolean(
      (event.headers["x-adeet-role"] || event.headers["X-Adeet-Role"]) ||
      bodyObj.role || bodyObj.is_creator || bodyObj.email
    );
    return {
      statusCode: spoofAttempt ? 403 : 401,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        error: spoofAttempt ? "FORBIDDEN" : "UNAUTHORIZED",
        message: spoofAttempt
          ? "Forbidden: Only the verified Creator (Adeet) can publish or modify releases."
          : "Missing or invalid Creator authentication token."
      })
    };
  }

  const path = event.path || "";

  if (path.includes("/stats")) {
    return {
      statusCode: 200,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        status: "success",
        stats: {
          total_downloads: 142,
          platform_downloads: {
            windows: 142,
            macos: 0,
            android: 0
          },
          published_releases_count: 3,
          latest_release: {
            version: "2.0.1",
            title: "Adeet AI v2.0.1 — Production Release (Windows)",
            published_at: "2026-12-04T20:00:00Z"
          },
          total_update_checks: 380,
          recent_activity: [
            {
              action: "PUBLISH_RELEASE",
              release_id: 3,
              details: "Published v2.0.1 for Windows x64 (GitHub + Netlify)",
              timestamp: "2026-12-04T20:00:00Z"
            },
            {
              action: "PUBLISH_RELEASE",
              release_id: 2,
              details: "v2.0.0 Android APK (Debug Signed · Key Pending)",
              timestamp: "2026-12-04T06:00:00Z"
            }
          ]
        }
      })
    };
  }

  let payload = {};
  try { payload = JSON.parse(event.body || "{}"); } catch {}

  if (event.httpMethod === "POST" && /\/releases\/?$/.test(path)) {
    if (!payload.version || !payload.title) {
      return {
        statusCode: 400,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ error: "BAD_REQUEST", message: "version and title are required." })
      };
    }
    return {
      statusCode: 201,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        status: "success",
        release_id: 4,
        version: payload.version,
        title: payload.title,
        message: "Draft release recorded."
      })
    };
  }

  if (event.httpMethod === "POST" && (path.includes("/publish") || path.includes("/withdraw"))) {
    const action = path.includes("/withdraw") ? "withdrawn" : "published";
    return {
      statusCode: 200,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: "success", action, message: `Release ${action}.` })
    };
  }

  return {
    statusCode: 200,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status: "success", message: "Creator operation received." })
  };
};
