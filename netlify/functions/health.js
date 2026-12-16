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

  const geminiReady =
    String(process.env.ADEET_DISABLE_GEMINI || "").toLowerCase() !== "true" &&
    Boolean(process.env.GEMINI_API_KEY || process.env.GOOGLE_GEMINI_BASE_URL || process.env.GOOGLE_API_KEY);
  const groqReady =
    String(process.env.ADEET_DISABLE_GROQ || "").toLowerCase() !== "true" &&
    Boolean(process.env.GROQ_API_KEY);
  const openaiReady =
    String(process.env.ADEET_DISABLE_OPENAI || "").toLowerCase() !== "true" &&
    Boolean(process.env.OPENAI_API_KEY || process.env.OPENAI_BASE_URL);

  return jsonResp(200, {
    status: "ok",
    runtime: "netlify-functions-free",
    production_backend_configured: true,
    production_backend_url: DEFAULT_BACKEND_ORIGIN,
    database: "netlify-blobs",
    vault_configured: vaultReady,
    key_architecture: "per_user_byok_aes256_gcm",
    per_user_keys_supported: true,
    keys_endpoint: "/api/keys",
    auth_mode: "firebase_jwt_and_hmac",
    oauth_platforms: oauthStatus,
    ai_providers: {
      order: ["gemini", "groq", "openai"],
      primary: "gemini",
      fallback_1: "groq",
      fallback_2: "openai",
      key_scope: "per_user_encrypted_vault",
      gemini: {
        configured: geminiReady,
        default_model: (String(process.env.ADEET_GEMINI_MODEL || "").split(",")[0] || "").trim() || "gemini-2.5-flash",
      },
      groq: {
        configured: groqReady,
        default_model: (String(process.env.ADEET_GROQ_MODEL || "").split(",")[0] || "").trim() || "llama-3.3-70b-versatile",
      },
      openai: {
        configured: openaiReady,
        default_model: (String(process.env.ADEET_OPENAI_MODEL || "").split(",")[0] || "").trim() || "gpt-4o-mini",
      },
    },
    services: {
      search: true,
      gmail: true,
      youtube: true,
      instagram: true,
      reddit: true,
      publishing: true,
      instagram_studio: true,
      smart_home: true,
      automation_center: true,
      unified_commands: true,
      chat: true,
      chat_stream: true,
      chats: true,
      keys: true,
      per_user_keys_ready: vaultReady,
      ai_gateway_ready: Boolean(
        geminiReady ||
        groqReady ||
        openaiReady ||
        process.env.NETLIFY_AI_GATEWAY_KEY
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
