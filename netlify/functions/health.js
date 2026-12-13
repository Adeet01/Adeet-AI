/**
 * Netlify Serverless Function: Health & Capabilities API
 * Endpoint: /api/health
 */

const {
  DEFAULT_BACKEND_ORIGIN,
  PLATFORMS,
  deriveVaultKey,
  getPlatformCreds,
  jsonResp,
  preflightResp,
} = require("../lib/oauth_common");

exports.handler = async (event) => {
  if (event.httpMethod === "OPTIONS") return preflightResp();

  const vaultReady = Boolean(deriveVaultKey());
  const oauthStatus = {};
  for (const pid of Object.keys(PLATFORMS)) {
    const creds = getPlatformCreds(pid);
    oauthStatus[pid] = {
      display_name: PLATFORMS[pid].display_name,
      oauth_configured: Boolean(creds.client_id && creds.client_secret),
      required_env_vars: PLATFORMS[pid].required_env_vars,
    };
  }

  return jsonResp(200, {
    status: "ok",
    runtime: "netlify-functions-free",
    production_backend_configured: true,
    production_backend_url: DEFAULT_BACKEND_ORIGIN,
    database: "netlify-blobs",
    vault_configured: vaultReady,
    auth_mode: "firebase_jwt_and_hmac",
    oauth_platforms: oauthStatus,
    services: {
      search: true,
      gmail: true,
      youtube: true,
      instagram: true,
      reddit: true,
      publishing: true,
      chat: true,
      chat_stream: true,
      chats: true,
      ai_gateway_ready: Boolean(
        process.env.GEMINI_API_KEY ||
        process.env.OPENAI_API_KEY ||
        process.env.NETLIFY_AI_GATEWAY_KEY ||
        process.env.GROQ_API_KEY
      ),
      video_studio: false,
      obscura_browser: false,
    },
    serverless_limitations: [
      "FFmpeg video encoding and headless Chromium Obscura MCP cannot run inside free stateless Netlify Functions.",
      "Video trimming uses native Android Media3 on-device editing or Windows desktop FFmpeg; interactive Obscura MCP runs in the Windows desktop runtime.",
    ],
  });
};
