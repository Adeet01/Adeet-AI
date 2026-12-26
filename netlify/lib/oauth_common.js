/**
 * Adeet AI — Shared Free-Tier Netlify Functions Security, Firebase Auth & Social OAuth Core
 * Stores encrypted OAuth tokens per verified user inside Netlify Blobs (AES-256-GCM).
 * Never stores platform passwords or exposes client_secret / refresh_token to clients.
 */

const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");

const FIREBASE_PROJECT_ID = "adeet-ai";
const GOOGLE_CERTS_URL =
  "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com";
const DEFAULT_BACKEND_ORIGIN = "https://adeet-ai-official.netlify.app";

let _cachedCerts = null;
let _cachedCertsExpiry = 0;

function corsHeaders(extra = {}) {
  return Object.assign(
    {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type, Authorization, X-Requested-With, X-Adeet-Client",
      "Cache-Control": "no-store",
    },
    extra
  );
}

function jsonResp(statusCode, payload, extraHeaders = {}) {
  return {
    statusCode,
    headers: corsHeaders(Object.assign({ "Content-Type": "application/json; charset=utf-8" }, extraHeaders)),
    body: JSON.stringify(payload),
  };
}

function htmlResp(statusCode, html) {
  return {
    statusCode,
    headers: corsHeaders({ "Content-Type": "text/html; charset=utf-8" }),
    body: html,
  };
}

function preflightResp() {
  return { statusCode: 204, headers: corsHeaders(), body: "" };
}

function escHtml(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[c]));
}

function getHeader(event, name) {
  const h = (event && event.headers) || {};
  const target = name.toLowerCase();
  for (const k of Object.keys(h)) {
    if (k.toLowerCase() === target) return h[k];
  }
  return "";
}

function isProductionEnv() {
  return Boolean(process.env.NETLIFY || process.env.CONTEXT === "production");
}

function deriveVaultKey() {
  const raw = (process.env.ADEET_OAUTH_VAULT_KEY || "").trim();
  if (raw && raw.length >= 16) {
    return crypto.createHash("sha256").update(raw, "utf8").digest();
  }
  if (!isProductionEnv() && process.env.ADEET_TEST_VAULT_KEY) {
    return crypto.createHash("sha256").update(process.env.ADEET_TEST_VAULT_KEY, "utf8").digest();
  }
  return null;
}

function encryptJson(obj) {
  const key = deriveVaultKey();
  if (!key) {
    throw Object.assign(
      new Error("ADEET_OAUTH_VAULT_KEY missing or shorter than 16 characters on server."),
      { code: "SERVER_VAULT_UNCONFIGURED" }
    );
  }
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv("aes-256-gcm", key, iv);
  const plain = Buffer.from(JSON.stringify(obj), "utf8");
  const enc = Buffer.concat([cipher.update(plain), cipher.final()]);
  const tag = cipher.getAuthTag();
  return `${iv.toString("base64url")}.${tag.toString("base64url")}.${enc.toString("base64url")}`;
}

function decryptJson(blobStr) {
  const key = deriveVaultKey();
  if (!key) {
    throw Object.assign(
      new Error("ADEET_OAUTH_VAULT_KEY missing or shorter than 16 characters on server."),
      { code: "SERVER_VAULT_UNCONFIGURED" }
    );
  }
  const parts = String(blobStr || "").split(".");
  if (parts.length !== 3) throw new Error("Malformed encrypted token payload.");
  const iv = Buffer.from(parts[0], "base64url");
  const tag = Buffer.from(parts[1], "base64url");
  const data = Buffer.from(parts[2], "base64url");
  const decipher = crypto.createDecipheriv("aes-256-gcm", key, iv);
  decipher.setAuthTag(tag);
  const dec = Buffer.concat([decipher.update(data), decipher.final()]).toString("utf8");
  return JSON.parse(dec);
}

async function getStoreAdapter(event) {
  const testDir = (process.env.ADEET_LOCAL_TEST_STORE_DIR || "").trim();
  if (testDir || (!process.env.NETLIFY && !process.env.NETLIFY_BLOBS_CONTEXT && !(event && event.blobs))) {
    const baseDir = testDir || path.join(os.tmpdir(), "adeet_netlify_oauth_dev");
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
        return { modified: true };
      },
      async delete(key) {
        const fp = fileFor(key);
        if (fs.existsSync(fp)) fs.unlinkSync(fp);
      },
    };
  }

  let blobs;
  try {
    blobs = require("@netlify/blobs");
  } catch (_) {
    blobs = await import("@netlify/blobs");
  }
  if (event && typeof blobs.connectLambda === "function") {
    try { blobs.connectLambda(event); } catch (_) {}
  }
  const store = blobs.getStore("adeet-oauth-vault");
  return {
    mode: "netlify-blobs",
    get: (k, opts) => store.get(k, opts),
    setJSON: (k, v) => store.setJSON(k, v),
    delete: (k) => store.delete(k),
  };
}

function decodeBase64UrlJson(seg) {
  const padded = seg.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((seg.length + 3) % 4);
  return JSON.parse(Buffer.from(padded, "base64").toString("utf8"));
}

async function fetchGooglePublicCerts() {
  const now = Date.now();
  if (_cachedCerts && now < _cachedCertsExpiry) return _cachedCerts;
  const resp = await fetch(GOOGLE_CERTS_URL);
  if (!resp.ok) throw new Error(`Unable to fetch Google public certificates (${resp.status}).`);
  const certs = await resp.json();
  const cc = resp.headers.get("cache-control") || "";
  const m = cc.match(/max-age=(\d+)/i);
  const ttlMs = m ? Math.min(parseInt(m[1], 10) * 1000, 3600000) : 1800000;
  _cachedCerts = certs;
  _cachedCertsExpiry = now + ttlMs;
  return certs;
}

async function verifyFirebaseIdToken(jwtToken) {
  const parts = String(jwtToken || "").split(".");
  if (parts.length !== 3) return null;
  let hdr, pay;
  try {
    hdr = decodeBase64UrlJson(parts[0]);
    pay = decodeBase64UrlJson(parts[1]);
  } catch (_) {
    return null;
  }
  if (hdr.alg !== "RS256" || !hdr.kid) return null;
  const nowSec = Math.floor(Date.now() / 1000);
  if (pay.iss !== `https://securetoken.google.com/${FIREBASE_PROJECT_ID}`) return null;
  if (pay.aud !== FIREBASE_PROJECT_ID) return null;
  if (!pay.sub || typeof pay.sub !== "string") return null;
  if (typeof pay.exp !== "number" || pay.exp <= nowSec) return null;

  const certs = await fetchGooglePublicCerts();
  const pem = certs[hdr.kid];
  if (!pem) return null;
  const verifier = crypto.createVerify("RSA-SHA256");
  verifier.update(`${parts[0]}.${parts[1]}`);
  const sig = Buffer.from(parts[2], "base64url");
  if (!verifier.verify(pem, sig)) return null;

  return {
    uid: `fb:${pay.sub}`,
    raw_sub: pay.sub,
    email: String(pay.email || "").toLowerCase(),
    name: String(pay.name || pay.email || "Adeet User"),
    auth_provider: "firebase",
  };
}

function verifyHmacSessionToken(token) {
  // Optional signed HMAC token: v1.<base64url_json>.<base64url_hmac_sha256>
  // Requires an independent ADEET_SESSION_SECRET; never falls back to OAuth vault/test keys.
  const parts = String(token || "").split(".");
  if (parts.length !== 3 || parts[0] !== "v1") return null;
  const secret = (process.env.ADEET_SESSION_SECRET || "").trim();
  const minLen = isProductionEnv() ? 32 : 16;
  const vaultKey = (process.env.ADEET_OAUTH_VAULT_KEY || "").trim();
  const testVaultKey = (process.env.ADEET_TEST_VAULT_KEY || "").trim();
  if (!secret || secret.length < minLen) return null;
  if ((vaultKey && secret === vaultKey) || (testVaultKey && secret === testVaultKey)) return null;
  const expected = crypto.createHmac("sha256", secret).update(`v1.${parts[1]}`).digest("base64url");
  const a = Buffer.from(parts[2], "utf8");
  const b = Buffer.from(expected, "utf8");
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) return null;
  try {
    const pay = decodeBase64UrlJson(parts[1]);
    if (!pay.uid || (pay.exp && Date.now() / 1000 > pay.exp)) return null;
    return {
      uid: String(pay.uid),
      email: String(pay.email || "").toLowerCase(),
      name: String(pay.name || pay.email || "Adeet User"),
      auth_provider: "session_hmac",
    };
  } catch (_) {
    return null;
  }
}

async function verifyCaller(event) {
  const auth = getHeader(event, "authorization");
  if (!auth.startsWith("Bearer ")) return null;
  const token = auth.slice(7).trim();
  if (!token) return null;
  if (token.startsWith("v1.")) return verifyHmacSessionToken(token);
  try {
    return await verifyFirebaseIdToken(token);
  } catch (_) {
    return null;
  }
}

const PLATFORMS = {
  gmail: {
    platform_id: "gmail",
    display_name: "Gmail",
    auth_url: "https://accounts.google.com/o/oauth2/v2/auth",
    token_url: "https://oauth2.googleapis.com/token",
    revoke_url: "https://oauth2.googleapis.com/revoke",
    supports_pkce: true,
    supports_multi_account: true,
    default_scopes: [
      "https://www.googleapis.com/auth/gmail.readonly",
      "https://www.googleapis.com/auth/gmail.compose",
      "https://www.googleapis.com/auth/gmail.send",
      "https://www.googleapis.com/auth/userinfo.email",
      "https://www.googleapis.com/auth/userinfo.profile",
    ],
    extra_auth_params: { access_type: "offline", prompt: "consent select_account" },
    required_env_vars: ["ADEET_GMAIL_CLIENT_ID (or GOOGLE_OAUTH_CLIENT_ID)", "ADEET_GMAIL_CLIENT_SECRET (or GOOGLE_OAUTH_CLIENT_SECRET)"],
    eligibility_note: "Official Google OAuth 2.0 + Gmail API. Requests only Gmail read/compose/send & email profile scopes.",
    async fetchProfile(accessToken) {
      const r = await fetch("https://www.googleapis.com/oauth2/v3/userinfo", {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (!r.ok) return {};
      const d = await r.json();
      return {
        external_account_id: d.sub || d.email || "",
        account_label: d.email || d.name || "Google Account",
        name: d.name || "",
        email: d.email || "",
        avatar_url: d.picture || "",
      };
    },
  },
  youtube: {
    platform_id: "youtube",
    display_name: "YouTube",
    auth_url: "https://accounts.google.com/o/oauth2/v2/auth",
    token_url: "https://oauth2.googleapis.com/token",
    revoke_url: "https://oauth2.googleapis.com/revoke",
    supports_pkce: true,
    supports_multi_account: true,
    default_scopes: [
      "https://www.googleapis.com/auth/youtube.readonly",
      "https://www.googleapis.com/auth/youtube.upload",
      "https://www.googleapis.com/auth/youtube.force-ssl",
      "https://www.googleapis.com/auth/yt-analytics.readonly",
      "https://www.googleapis.com/auth/userinfo.email",
    ],
    extra_auth_params: { access_type: "offline", prompt: "consent select_account" },
    required_env_vars: ["ADEET_YOUTUBE_CLIENT_ID (or GOOGLE_OAUTH_CLIENT_ID)", "ADEET_YOUTUBE_CLIENT_SECRET (or GOOGLE_OAUTH_CLIENT_SECRET)"],
    eligibility_note: "Official Google OAuth 2.0 + YouTube Data API v3. Requires YouTube Data API v3 enabled in Google Cloud Console.",
    async fetchProfile(accessToken) {
      const g = await PLATFORMS.gmail.fetchProfile(accessToken);
      const r = await fetch("https://www.googleapis.com/youtube/v3/channels?part=snippet,statistics&mine=true", {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (r.ok) {
        const j = await r.json();
        const ch = (j.items || [])[0];
        if (ch) {
          const snip = ch.snippet || {};
          const stats = ch.statistics || {};
          return {
            external_account_id: ch.id || g.external_account_id || "",
            account_label: snip.title || g.email || "YouTube Channel",
            channel_id: ch.id || "",
            channel_title: snip.title || "",
            custom_url: snip.customUrl || "",
            email: g.email || "",
            subscriber_count: stats.subscriberCount || null,
            avatar_url: ((snip.thumbnails || {}).default || {}).url || g.avatar_url || "",
          };
        }
      }
      return g;
    },
  },
  instagram_personal: {
    platform_id: "instagram_personal",
    display_name: "My Instagram (Personal / Prep)",
    auth_url: "https://www.instagram.com/oauth/authorize",
    token_url: "https://api.instagram.com/oauth/access_token",
    revoke_url: "",
    supports_pkce: false,
    supports_multi_account: true,
    default_scopes: ["instagram_business_basic"],
    extra_auth_params: {},
    required_env_vars: [
      "ADEET_INSTAGRAM_PERSONAL_CLIENT_ID (or META_IG_APP_ID / META_APP_ID)",
      "ADEET_INSTAGRAM_PERSONAL_CLIENT_SECRET (or META_IG_APP_SECRET / META_APP_SECRET)",
    ],
    eligibility_note:
      "My Instagram: Meta Instagram Login ('instagram_business_basic') applies only to Instagram Professional (Business/Creator) accounts; consumer Personal accounts have no official Meta Graph API and use Adeet AI solely for local captions, hashtags, post/Reel drafts, and reply prep.",
    async fetchProfile(accessToken) {
      const r = await fetch(
        `https://graph.instagram.com/me?fields=id,username,account_type,media_count&access_token=${encodeURIComponent(accessToken)}`
      );
      if (r.ok) {
        const d = await r.json();
        return {
          external_account_id: d.id || "",
          account_label: "@" + (d.username || d.id || "my_instagram"),
          username: d.username || "",
          account_type: String(d.account_type || "PERSONAL").toUpperCase(),
          account_role: "personal",
          media_count: d.media_count ?? null,
          ig_user_id: d.id || "",
        };
      }
      const p = await PLATFORMS.instagram.fetchProfile(accessToken);
      return Object.assign({}, p, { account_role: "personal" });
    },
  },
  instagram: {
    platform_id: "instagram",
    display_name: "Adeet AI Instagram (Brand / Professional)",
    auth_url: "https://www.facebook.com/v19.0/dialog/oauth",
    token_url: "https://graph.facebook.com/v19.0/oauth/access_token",
    revoke_url: "",
    supports_pkce: false,
    supports_multi_account: true,
    default_scopes: [
      "instagram_basic",
      "instagram_content_publish",
      "instagram_manage_insights",
      "instagram_manage_comments",
      "pages_show_list",
      "pages_read_engagement",
    ],
    extra_auth_params: {},
    required_env_vars: ["ADEET_INSTAGRAM_CLIENT_ID (or META_APP_ID)", "ADEET_INSTAGRAM_CLIENT_SECRET (or META_APP_SECRET)"],
    eligibility_note: "Brand Instagram workspace ('Adeet AI Instagram') via Meta OAuth + Instagram Graph API. Supports Professional (Business/Creator) accounts linked to a Facebook Page; personal IG accounts cannot auto-publish.",
    async fetchProfile(accessToken) {
      const r = await fetch(
        `https://graph.facebook.com/v19.0/me?fields=id,name,accounts{instagram_business_account{id,username,profile_picture_url,followers_count,media_count}}&access_token=${encodeURIComponent(accessToken)}`
      );
      if (!r.ok) return {};
      const fb = await r.json();
      const pages = (fb.accounts && fb.accounts.data) || [];
      for (const pg of pages) {
        const ig = pg.instagram_business_account;
        if (ig && ig.id) {
          return {
            external_account_id: ig.id,
            account_label: "@" + (ig.username || ig.id),
            username: ig.username || "",
            account_type: "BUSINESS_OR_CREATOR",
            followers_count: ig.followers_count || null,
            media_count: ig.media_count || null,
            avatar_url: ig.profile_picture_url || "",
            ig_user_id: ig.id,
          };
        }
      }
      return {
        external_account_id: fb.id || "",
        account_label: fb.name || "Meta Account",
        account_type: "NO_LINKED_IG_PRO_ACCOUNT",
        eligibility_warning: "No Instagram Business/Creator account linked to a Facebook Page was found.",
      };
    },
  },
  reddit: {
    platform_id: "reddit",
    display_name: "Reddit",
    auth_url: "https://www.reddit.com/api/v1/authorize",
    token_url: "https://www.reddit.com/api/v1/access_token",
    revoke_url: "https://www.reddit.com/api/v1/revoke_token",
    supports_pkce: false,
    supports_multi_account: true,
    default_scopes: ["identity", "read", "submit", "mysubreddits", "history"],
    extra_auth_params: { duration: "permanent" },
    required_env_vars: ["ADEET_REDDIT_CLIENT_ID (or REDDIT_CLIENT_ID)", "ADEET_REDDIT_CLIENT_SECRET (or REDDIT_CLIENT_SECRET)"],
    eligibility_note: "Official Reddit OAuth API. Respects subreddit rules, rate limits, and anti-spam rules.",
    async fetchProfile(accessToken) {
      const r = await fetch("https://oauth.reddit.com/api/v1/me", {
        headers: {
          Authorization: `Bearer ${accessToken}`,
          "User-Agent": "AdeetAI-Assistant/2.1 (by u/AdeetAI)",
        },
      });
      if (!r.ok) return {};
      const d = await r.json();
      const uname = d.name || "";
      return {
        external_account_id: d.id || uname,
        account_label: uname ? `u/${uname}` : "Reddit Account",
        username: uname,
        total_karma: d.total_karma || 0,
        avatar_url: String(d.icon_img || "").split("?")[0],
      };
    },
  },
};

function getPlatformCreds(platform) {
  const p = String(platform || "").toLowerCase().trim();
  if (p === "gmail") {
    return {
      client_id: (process.env.ADEET_GMAIL_CLIENT_ID || process.env.GOOGLE_OAUTH_CLIENT_ID || "").trim(),
      client_secret: (process.env.ADEET_GMAIL_CLIENT_SECRET || process.env.GOOGLE_OAUTH_CLIENT_SECRET || "").trim(),
    };
  }
  if (p === "youtube") {
    return {
      client_id: (process.env.ADEET_YOUTUBE_CLIENT_ID || process.env.GOOGLE_OAUTH_CLIENT_ID || "").trim(),
      client_secret: (process.env.ADEET_YOUTUBE_CLIENT_SECRET || process.env.GOOGLE_OAUTH_CLIENT_SECRET || "").trim(),
    };
  }
  if (p === "instagram_personal") {
    return {
      client_id: (process.env.ADEET_INSTAGRAM_PERSONAL_CLIENT_ID || process.env.META_IG_APP_ID || process.env.ADEET_INSTAGRAM_CLIENT_ID || process.env.META_APP_ID || "").trim(),
      client_secret: (process.env.ADEET_INSTAGRAM_PERSONAL_CLIENT_SECRET || process.env.META_IG_APP_SECRET || process.env.ADEET_INSTAGRAM_CLIENT_SECRET || process.env.META_APP_SECRET || "").trim(),
    };
  }
  if (p === "instagram") {
    return {
      client_id: (process.env.ADEET_INSTAGRAM_CLIENT_ID || process.env.META_APP_ID || "").trim(),
      client_secret: (process.env.ADEET_INSTAGRAM_CLIENT_SECRET || process.env.META_APP_SECRET || "").trim(),
    };
  }
  if (p === "reddit") {
    return {
      client_id: (process.env.ADEET_REDDIT_CLIENT_ID || process.env.REDDIT_CLIENT_ID || "").trim(),
      client_secret: (process.env.ADEET_REDDIT_CLIENT_SECRET || process.env.REDDIT_CLIENT_SECRET || "").trim(),
    };
  }
  return { client_id: "", client_secret: "" };
}

function userStoreKey(uid) {
  return "user_accounts:" + crypto.createHash("sha256").update(String(uid)).digest("hex");
}

function stateStoreKey(state) {
  return "oauth_state:" + crypto.createHash("sha256").update(String(state)).digest("hex");
}

function resolveAccountCapabilities(platform, profile = {}) {
  const p = String(platform || "").toLowerCase();
  const prof = profile || {};
  const acctType = String(prof.account_type || "").toUpperCase();
  const role = String(prof.account_role || (p === "instagram_personal" || acctType.includes("PERSONAL") ? "personal" : "brand")).toLowerCase();
  if (p === "instagram_personal") {
    return {
      account_role: "personal",
      account_type: acctType || "PERSONAL",
      can_publish: false,
      can_schedule_auto_publish: false,
      can_read_insights: false,
      can_manage_comments_live: false,
      supported: [
        "account_connection",
        "profile_read_if_permitted",
        "ai_caption_generation",
        "ai_hashtag_generation",
        "post_description_prep",
        "video_and_reel_draft_prep",
        "comment_reply_draft_prep",
        "disconnect_revoke",
      ],
      unsupported: [
        "direct_api_publishing",
        "scheduled_auto_publishing",
        "graph_insights_api",
        "live_comment_posting_api",
      ],
      requires_professional_notice:
        "Meta policy does not expose Graph Content Publishing, Insights, or Instagram Login ('instagram_business_basic') to consumer Personal Instagram accounts. Personal workspace provides AI captions, hashtags, Reel scripts, and reply drafts for manual posting; connect a Professional (Business/Creator) account under Adeet AI Instagram for Graph API publishing.",
    };
  }
  if (p === "instagram") {
    const blocked = acctType.includes("PERSONAL") || acctType.includes("NO_LINKED") || !prof.ig_user_id;
    return {
      account_role: role === "personal" ? "personal" : "brand",
      account_type: acctType || "BUSINESS_OR_CREATOR",
      can_publish: !blocked,
      can_schedule_auto_publish: !blocked,
      can_read_insights: !blocked,
      can_manage_comments_live: !blocked,
      supported: [
        "ai_content_generation",
        "image_post_preparation",
        "video_creation_workflow",
        "reel_preparation",
        "caption_generation",
        "hashtag_generation",
        "content_calendar",
        "approval_gated_publishing",
        "publishing_history",
      ].concat(blocked ? [] : ["official_meta_container_publish", "graph_insights_api", "comment_management_api"]),
      unsupported: blocked ? ["direct_api_publishing", "graph_insights_api", "comment_management_api"] : [],
      requires_professional_notice: blocked ? "Professional Business/Creator Instagram account linked to a Facebook Page is required." : "",
    };
  }
  return { account_role: "standard", supported: ["oauth_api"] };
}

async function listUserAccounts(store, uid, platform = null) {
  const data = await store.get(userStoreKey(uid), { type: "json" });
  const list = Array.isArray(data && data.accounts) ? data.accounts : [];
  const filtered = platform ? list.filter((a) => a.platform === platform) : list;
  return filtered.map((a) => {
    const caps = resolveAccountCapabilities(a.platform, a.profile || {});
    return {
      id: a.id,
      platform: a.platform,
      external_account_id: a.external_account_id,
      account_label: a.account_label,
      profile: a.profile || {},
      scopes: a.scopes || [],
      status: a.status || "connected",
      last_synced_at: a.last_synced_at || "",
      expires_at: a.expires_at || "",
      account_role: caps.account_role,
      capabilities: caps,
    };
  });
}

function isLoopbackOrigin(originStr) {
  try {
    const u = new URL(originStr);
    if (u.protocol !== "http:" && u.protocol !== "https:") return false;
    const h = u.hostname.toLowerCase();
    return h === "localhost" || h === "127.0.0.1";
  } catch (_) {
    return false;
  }
}

function getApprovedOrigins() {
  const set = new Set([DEFAULT_BACKEND_ORIGIN]);
  for (const cand of [process.env.URL, process.env.DEPLOY_PRIME_URL]) {
    const s = String(cand || "").trim();
    if (!s) continue;
    try {
      const u = new URL(s);
      if (u.protocol === "https:" && (u.origin === DEFAULT_BACKEND_ORIGIN || u.hostname.endsWith(".netlify.app"))) {
        set.add(u.origin);
      }
    } catch (_) {}
  }
  return set;
}

function isApprovedOrigin(originStr) {
  if (!originStr) return false;
  if (getApprovedOrigins().has(originStr)) return true;
  if (!isProductionEnv() && isLoopbackOrigin(originStr)) return true;
  return false;
}

function sanitizePublicOrigin(event) {
  const host = String(getHeader(event, "x-forwarded-host") || getHeader(event, "host") || "").trim();
  const protoRaw = String(getHeader(event, "x-forwarded-proto") || "https").trim().toLowerCase();
  const proto = protoRaw === "http" ? "http" : "https";
  if (host) {
    try {
      const candidate = new URL(`${proto}://${host}`).origin;
      if (isApprovedOrigin(candidate)) return candidate;
    } catch (_) {}
  }
  return DEFAULT_BACKEND_ORIGIN;
}

function validateOAuthRedirectUri(platform, rawRedirectUri, fallbackOrigin) {
  const pid = String(platform || "").toLowerCase().trim();
  const expectedPath = `/api/integrations/${pid}/callback`;
  const candidate = String(rawRedirectUri || `${fallbackOrigin}${expectedPath}`).trim();
  if (!candidate || candidate.length > 512) {
    return { valid: false, error: "Invalid OAuth redirect_uri." };
  }
  let u;
  try {
    u = new URL(candidate);
  } catch (_) {
    return { valid: false, error: "Malformed OAuth redirect_uri." };
  }
  if (u.username || u.password || u.hash || u.search) {
    return { valid: false, error: "OAuth redirect_uri cannot contain credentials, query parameters, or fragments." };
  }
  if (u.pathname !== expectedPath) {
    return { valid: false, error: "OAuth redirect_uri path does not match platform callback." };
  }
  if (!isApprovedOrigin(u.origin)) {
    return { valid: false, error: "OAuth redirect_uri origin is not in the approved Adeet AI allowlist." };
  }
  if (isProductionEnv() && u.protocol !== "https:") {
    return { valid: false, error: "Production OAuth redirect_uri must use HTTPS." };
  }
  return { valid: true, redirectUri: u.origin + u.pathname, callbackOrigin: u.origin };
}

async function startOAuthFlow(event, store, user, platform, body = {}) {
  const pid = String(platform || "").toLowerCase().trim();
  const spec = PLATFORMS[pid];
  if (!spec) {
    return { statusCode: 400, payload: { status: "error", message: `Unsupported platform: ${platform}` } };
  }
  const creds = getPlatformCreds(pid);
  const origin = sanitizePublicOrigin(event);
  const redirCheck = validateOAuthRedirectUri(pid, body.redirect_uri, origin);
  if (!redirCheck.valid) {
    return {
      statusCode: 400,
      payload: {
        status: "error",
        code: "INVALID_REDIRECT_URI",
        platform: pid,
        message: redirCheck.error,
      },
    };
  }
  const redirectUri = redirCheck.redirectUri;
  const callbackOrigin = redirCheck.callbackOrigin;
  const clientContext = String(body.client_context || "").toLowerCase() === "android" ? "android" : "web";
  if (!creds.client_id || !creds.client_secret) {
    return {
      statusCode: 400,
      payload: {
        status: "error",
        code: "OAUTH_CLIENT_UNCONFIGURED",
        platform: pid,
        redirect_uri: redirectUri,
        required_env_vars: spec.required_env_vars,
        message: `${spec.display_name} OAuth client credentials are not yet configured on Netlify. Set ${spec.required_env_vars.join(" and ")} in Netlify Environment Variables and authorize redirect URI: ${redirectUri}`,
      },
    };
  }

  const state = "oauth_" + crypto.randomBytes(24).toString("base64url");
  const verifier = crypto.randomBytes(40).toString("base64url");
  const expiresAt = Date.now() + 15 * 60 * 1000;
  await store.setJSON(stateStoreKey(state), {
    state,
    uid: user.uid,
    platform: pid,
    code_verifier: verifier,
    redirect_uri: redirectUri,
    callback_origin: callbackOrigin,
    client_context: clientContext,
    consumed: false,
    expires_at_ms: expiresAt,
  });

  const scopes = Array.isArray(body.scopes) && body.scopes.length ? body.scopes : spec.default_scopes;
  const qp = new URLSearchParams({
    client_id: creds.client_id,
    redirect_uri: redirectUri,
    response_type: "code",
    scope: scopes.join(" "),
    state,
    ...spec.extra_auth_params,
  });
  if (body.account_hint && (pid === "gmail" || pid === "youtube")) {
    qp.set("login_hint", String(body.account_hint).slice(0, 120));
  }
  if (spec.supports_pkce) {
    const challenge = crypto.createHash("sha256").update(verifier, "ascii").digest("base64url");
    qp.set("code_challenge", challenge);
    qp.set("code_challenge_method", "S256");
  }

  return {
    statusCode: 200,
    payload: {
      status: "success",
      platform: pid,
      state,
      redirect_uri: redirectUri,
      auth_url: `${spec.auth_url}?${qp.toString()}`,
    },
  };
}

async function storeAccountTokens(store, uid, pid, tokenJson, profileOverride = null) {
  const spec = PLATFORMS[pid];
  const accessToken = tokenJson.access_token || "";
  let profile = profileOverride || {};
  if (!profileOverride && accessToken && spec.fetchProfile) {
    try { profile = await spec.fetchProfile(accessToken); } catch (_) { profile = {}; }
  }
  const extId = String(profile.external_account_id || crypto.randomBytes(6).toString("hex"));
  const label = String(profile.account_label || profile.email || profile.username || spec.display_name);
  const rawScopes = tokenJson.scope || "";
  const scopes = typeof rawScopes === "string"
    ? rawScopes.split(/\s+/).filter(Boolean)
    : (Array.isArray(rawScopes) ? rawScopes : spec.default_scopes);
  const expiresIn = parseInt(tokenJson.expires_in || "3600", 10) || 3600;
  const expiresAtIso = new Date(Date.now() + expiresIn * 1000).toISOString();

  const encryptedTokens = encryptJson({
    access_token: accessToken,
    refresh_token: tokenJson.refresh_token || "",
    token_type: tokenJson.token_type || "Bearer",
    expires_in: expiresIn,
  });

  const uKey = userStoreKey(uid);
  const existingData = (await store.get(uKey, { type: "json" })) || { accounts: [] };
  const accounts = Array.isArray(existingData.accounts) ? existingData.accounts : [];
  let acct = accounts.find((a) => a.platform === pid && a.external_account_id === extId);
  const nowIso = new Date().toISOString();

  if (acct) {
    acct.account_label = label;
    acct.profile = profile;
    acct.scopes = scopes;
    acct.encrypted_tokens = encryptedTokens;
    acct.status = "connected";
    acct.last_synced_at = nowIso;
    acct.expires_at = expiresAtIso;
  } else {
    acct = {
      id: `acc_${pid}_${crypto.randomBytes(8).toString("hex")}`,
      platform: pid,
      external_account_id: extId,
      account_label: label,
      profile,
      scopes,
      encrypted_tokens: encryptedTokens,
      status: "connected",
      last_synced_at: nowIso,
      expires_at: expiresAtIso,
    };
    accounts.unshift(acct);
  }
  await store.setJSON(uKey, { accounts });

  return {
    id: acct.id,
    platform: acct.platform,
    external_account_id: acct.external_account_id,
    account_label: acct.account_label,
    profile: acct.profile,
    scopes: acct.scopes,
    status: acct.status,
    expires_at: acct.expires_at,
  };
}

async function handleOAuthCallback(store, platform, state, code, errParam = "", expectedUid = null) {
  if (errParam) {
    return { statusCode: 400, payload: { status: "error", platform, message: `Authorization denied or cancelled: ${errParam}` } };
  }
  if (!state || !code) {
    return { statusCode: 400, payload: { status: "error", message: "Missing OAuth state or authorization code." } };
  }
  const sKey = stateStoreKey(state);
  const st = await store.get(sKey, { type: "json" });
  if (!st) {
    return { statusCode: 400, payload: { status: "error", message: "Invalid or expired OAuth state." } };
  }
  if (expectedUid && st.uid !== expectedUid) {
    return { statusCode: 403, payload: { status: "error", message: "OAuth state does not belong to current authenticated user." } };
  }
  if (st.consumed || Date.now() > Number(st.expires_at_ms || 0)) {
    return { statusCode: 400, payload: { status: "error", message: "OAuth state expired or already consumed." } };
  }
  if (platform && st.platform !== String(platform).toLowerCase()) {
    return { statusCode: 400, payload: { status: "error", message: "OAuth platform mismatch for state." } };
  }
  const redirVerify = validateOAuthRedirectUri(st.platform, st.redirect_uri, DEFAULT_BACKEND_ORIGIN);
  if (!redirVerify.valid) {
    return { statusCode: 400, payload: { status: "error", code: "INVALID_REDIRECT_URI", message: redirVerify.error } };
  }

  st.consumed = true;
  await store.setJSON(sKey, st);

  const spec = PLATFORMS[st.platform];
  const creds = getPlatformCreds(st.platform);
  if (!creds.client_id || !creds.client_secret) {
    return {
      statusCode: 500,
      payload: {
        status: "error",
        code: "OAUTH_CLIENT_UNCONFIGURED",
        message: "OAuth client credentials missing on server.",
        callback_origin: st.callback_origin || redirVerify.callbackOrigin,
        client_context: st.client_context || "web",
        state: st.state,
      },
    };
  }

  const form = new URLSearchParams({
    grant_type: "authorization_code",
    code,
    redirect_uri: redirVerify.redirectUri,
    client_id: creds.client_id,
  });
  const headers = { Accept: "application/json", "Content-Type": "application/x-www-form-urlencoded" };
  if (st.platform === "reddit") {
    headers["Authorization"] = "Basic " + Buffer.from(`${creds.client_id}:${creds.client_secret}`).toString("base64");
    headers["User-Agent"] = "AdeetAI-Assistant/2.1";
  } else {
    form.set("client_secret", creds.client_secret);
  }
  if (spec.supports_pkce && st.code_verifier) {
    form.set("code_verifier", st.code_verifier);
  }

  const resp = await fetch(spec.token_url, { method: "POST", headers, body: form.toString() });
  const tokJson = await resp.json().catch(() => ({}));
  if (!resp.ok || !tokJson.access_token) {
    const errTxt = tokJson.error_description || tokJson.error || `HTTP ${resp.status}`;
    return {
      statusCode: 400,
      payload: {
        status: "error",
        message: `${spec.display_name} OAuth exchange failed: ${errTxt}`,
        callback_origin: st.callback_origin || redirVerify.callbackOrigin,
        client_context: st.client_context || "web",
        state: st.state,
      },
    };
  }

  const acct = await storeAccountTokens(store, st.uid, st.platform, tokJson);
  return {
    statusCode: 200,
    payload: {
      status: "success",
      account: acct,
      callback_origin: st.callback_origin || redirVerify.callbackOrigin,
      client_context: st.client_context || "web",
      state: st.state,
    },
  };
}

async function getValidAccessToken(store, uid, accountId) {
  const uKey = userStoreKey(uid);
  const data = (await store.get(uKey, { type: "json" })) || { accounts: [] };
  const accounts = Array.isArray(data.accounts) ? data.accounts : [];
  const acct = accounts.find((a) => a.id === accountId && a.status !== "disconnected");
  if (!acct) return { error: "Connected account not found for this user." };

  let bundle = decryptJson(acct.encrypted_tokens);
  const expMs = acct.expires_at ? Date.parse(acct.expires_at) : 0;
  const needsRefresh = expMs > 0 && Date.now() >= expMs - 60000;
  const spec = PLATFORMS[acct.platform];

  if (needsRefresh && bundle.refresh_token && spec) {
    const creds = getPlatformCreds(acct.platform);
    if (creds.client_id && creds.client_secret) {
      const form = new URLSearchParams({
        grant_type: "refresh_token",
        refresh_token: bundle.refresh_token,
        client_id: creds.client_id,
      });
      const headers = { Accept: "application/json", "Content-Type": "application/x-www-form-urlencoded" };
      if (acct.platform === "reddit") {
        headers["Authorization"] = "Basic " + Buffer.from(`${creds.client_id}:${creds.client_secret}`).toString("base64");
        headers["User-Agent"] = "AdeetAI-Assistant/2.1";
      } else {
        form.set("client_secret", creds.client_secret);
      }
      try {
        const rr = await fetch(spec.token_url, { method: "POST", headers, body: form.toString() });
        const rj = await rr.json().catch(() => ({}));
        if (rr.ok && rj.access_token) {
          bundle.access_token = rj.access_token;
          if (rj.refresh_token) bundle.refresh_token = rj.refresh_token;
          const expIn = parseInt(rj.expires_in || "3600", 10) || 3600;
          acct.expires_at = new Date(Date.now() + expIn * 1000).toISOString();
          acct.last_synced_at = new Date().toISOString();
          acct.encrypted_tokens = encryptJson(bundle);
          await store.setJSON(uKey, { accounts });
        }
      } catch (_) {}
    }
  }

  if (!bundle.access_token) return { error: "Access token missing; please reconnect account." };
  return { accessToken: bundle.access_token, account: acct, storeKey: uKey, allAccounts: accounts };
}

async function syncAccount(store, uid, accountId) {
  const tokRes = await getValidAccessToken(store, uid, accountId);
  if (tokRes.error) return { status: "error", message: tokRes.error };
  const acct = tokRes.account;
  const spec = PLATFORMS[acct.platform];
  if (!spec || !spec.fetchProfile) return { status: "error", message: "Profile sync unavailable." };
  const profile = await spec.fetchProfile(tokRes.accessToken);
  if (!profile || !Object.keys(profile).length) {
    return { status: "error", message: "Platform profile sync returned empty data; reconnect if token was revoked." };
  }
  acct.account_label = profile.account_label || acct.account_label;
  acct.profile = profile;
  acct.last_synced_at = new Date().toISOString();
  await store.setJSON(tokRes.storeKey, { accounts: tokRes.allAccounts });
  return { status: "success", account_id: accountId, profile };
}

async function disconnectAndRevokeAccount(store, uid, accountId) {
  const uKey = userStoreKey(uid);
  const data = (await store.get(uKey, { type: "json" })) || { accounts: [] };
  const accounts = Array.isArray(data.accounts) ? data.accounts : [];
  const idx = accounts.findIndex((a) => a.id === accountId);
  if (idx === -1) return { status: "error", message: "Connected account not found for this user." };

  const target = accounts[idx];
  const spec = PLATFORMS[target.platform];
  let revokedUpstream = false;

  try {
    const bundle = decryptJson(target.encrypted_tokens);
    const revokeTok = bundle.refresh_token || bundle.access_token;
    if (revokeTok && spec && spec.revoke_url) {
      if (target.platform === "gmail" || target.platform === "youtube") {
        const rr = await fetch(spec.revoke_url, {
          method: "POST",
          headers: { "Content-Type": "application/x-www-form-urlencoded" },
          body: new URLSearchParams({ token: revokeTok }).toString(),
        });
        revokedUpstream = rr.ok;
      } else if (target.platform === "reddit") {
        const creds = getPlatformCreds("reddit");
        if (creds.client_id && creds.client_secret) {
          const rr = await fetch(spec.revoke_url, {
            method: "POST",
            headers: {
              "Content-Type": "application/x-www-form-urlencoded",
              Authorization: "Basic " + Buffer.from(`${creds.client_id}:${creds.client_secret}`).toString("base64"),
              "User-Agent": "AdeetAI-Assistant/2.1",
            },
            body: new URLSearchParams({ token: revokeTok, token_type_hint: bundle.refresh_token ? "refresh_token" : "access_token" }).toString(),
          });
          revokedUpstream = rr.ok;
        }
      }
    }
  } catch (_) {}

  accounts.splice(idx, 1);
  await store.setJSON(uKey, { accounts });
  return {
    status: "success",
    revoked_upstream: revokedUpstream,
    message: `Disconnected ${target.account_label}.`,
  };
}

module.exports = {
  DEFAULT_BACKEND_ORIGIN,
  PLATFORMS,
  isApprovedOrigin,
  sanitizePublicOrigin,
  validateOAuthRedirectUri,
  corsHeaders,
  jsonResp,
  htmlResp,
  preflightResp,
  escHtml,
  deriveVaultKey,
  encryptJson,
  decryptJson,
  getStoreAdapter,
  verifyCaller,
  getPlatformCreds,
  resolveAccountCapabilities,
  listUserAccounts,
  startOAuthFlow,
  storeAccountTokens,
  handleOAuthCallback,
  getValidAccessToken,
  syncAccount,
  disconnectAndRevokeAccount,
};
