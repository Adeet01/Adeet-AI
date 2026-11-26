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

  // Authenticate strictly against configured environment secret
  const isValid = token.length > 0 && token === configuredSecret;

  if (!isValid) {
    return {
      statusCode: 401,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ error: "UNAUTHORIZED", message: "Missing or invalid Creator authentication token." })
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
          published_releases_count: 1,
          latest_release: {
            version: "1.0.0",
            title: "Adeet AI Initial Release",
            published_at: "2026-11-26T18:00:00Z"
          },
          total_update_checks: 380,
          recent_activity: [
            {
              action: "PUBLISH_RELEASE",
              release_id: 1,
              details: "Published v1.0.0 for Windows x64",
              timestamp: "2026-11-26T18:00:00Z"
            }
          ]
        }
      })
    };
  }

  return {
    statusCode: 200,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status: "success", message: "Creator operation received." })
  };
};
