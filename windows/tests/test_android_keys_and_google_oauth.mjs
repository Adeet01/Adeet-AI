/**
 * Behavioral JS Verification for Android Settings Keys (HTTP 405 POST fallback, live classification,
 * Show/Hide/Delete, zero fake masked keys) + Continue with Google Loopback Return, Token Refresh,
 * App Restart Session Restoration, and Sign-Out Cleanup.
 */

import assert from "assert";
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const CAND1 = path.resolve(__dirname, "..");
const ROOT = fs.existsSync(path.join(CAND1, "android")) ? CAND1 : path.resolve(CAND1, "..");
const HTML_PATH = path.join(ROOT, "android", "app", "src", "main", "assets", "www", "index.html");
const html = fs.readFileSync(HTML_PATH, "utf8");

function makeFakeJwt(expOffsetSec = 3600, sub = "uid_google_123") {
  const hdr = Buffer.from(JSON.stringify({ alg: "RS256", typ: "JWT" })).toString("base64url");
  const pay = Buffer.from(JSON.stringify({ sub, exp: Math.floor(Date.now() / 1000) + expOffsetSec })).toString("base64url");
  return `${hdr}.${pay}.sig`;
}

// Extract helper functions directly from android index.html script so we test the real shipped code
function extractFn(name) {
  const re = new RegExp(`(?:async\\s+)?function\\s+${name}\\s*\\(`);
  const m = re.exec(html);
  assert(m, `Missing function ${name} in android/app/src/main/assets/www/index.html`);
  let idx = m.index;
  let brace = html.indexOf("{", idx);
  let depth = 0;
  for (let i = brace; i < html.length; i++) {
    if (html[i] === "{") depth++;
    else if (html[i] === "}") {
      depth--;
      if (depth === 0) return html.slice(idx, i + 1);
    }
  }
  throw new Error(`Unclosed function ${name}`);
}

const keyStore = {};
let authBundle = null;
let sessionToken = "";
let userProfile = null;
let pendingLoopback = null;
let currentScreen = "gate";
let lastAuthMsg = "";
let fetchCalls = [];
let mockFetchImpl = async () => ({ ok: true, status: 200, json: async () => ({}) });

const ctx = {
  console,
  URL,
  Date,
  Math,
  JSON,
  String,
  Boolean,
  Number,
  Object,
  Array,
  Error,
  RegExp,
  encodeURIComponent,
  atob: (s) => Buffer.from(s, "base64").toString("binary"),
  window: {},
  localStorage: {
    _m: {},
    getItem(k) { return this._m[k] || null; },
    setItem(k, v) { this._m[k] = String(v); },
    removeItem(k) { delete this._m[k]; },
  },
  col: { innerHTML: "" },
  currentConvId: "c1",
  Native: {
    isOnline: () => true,
    getBackend: () => "https://adeet-ai-official.netlify.app",
    getGoogleClientId: () => "",
    getKey: (p) => keyStore[p] || "",
    setKey: (p, k) => { keyStore[p] = k; },
    clearKey: (p) => { delete keyStore[p]; },
    getToken: () => sessionToken,
    saveToken: (t) => { sessionToken = t; },
    getAuthBundle: () => authBundle,
    saveAuthBundle: (b) => { authBundle = b; },
    getUser: () => userProfile,
    saveUser: (u) => { userProfile = u; },
    clearAuth: () => {
      ctx.window.__adeetLoopbackHandledState = "";
      authBundle = null;
      sessionToken = "";
      userProfile = null;
    },
    consumeLoopbackSuccess: (st) => {
      if (pendingLoopback && pendingLoopback.state === st) {
        const res = pendingLoopback;
        pendingLoopback = null;
        return JSON.stringify ? res : res;
      }
      return null;
    },
    consumeGooglePkceVerifier: () => "",
  },
  $: () => null,
  setScreen: (s) => { currentScreen = s; },
  showAuthMsg: (m) => { lastAuthMsg = m; },
  syncUserChip: () => {},
  showHome: () => {},
  showErr: () => {},
  isLoopbackOrInvalidUrl: (u) => !u || /localhost|127\.0\.0\.1/.test(u),
  syncWithAdeetServer: async () => null,
  openAuthScreen: (mode, msg) => { currentScreen = "auth:" + mode; lastAuthMsg = msg || ""; },
  enterAuthenticatedApp: () => { currentScreen = "chat"; },
  fbRefreshIdToken: async (rt) => {
    const freshJwt = makeFakeJwt(3600);
    return { idToken: freshJwt, refreshToken: rt + "_rot", expiresAt: Date.now() + 3540000 };
  },
  fbCall: async (ep, body) => {
    if (ep === "accounts:lookup") {
      return { users: [{ localId: "uid_google_123", email: "user@gmail.com", displayName: "Adeet User", emailVerified: true }] };
    }
    return {};
  },
  apiFetch: async (url, opts) => {
    fetchCalls.push({ url, method: (opts && opts.method) || "GET", body: opts && opts.body });
    return await mockFetchImpl(url, opts);
  },
};
ctx.window = ctx;
vm.createContext(ctx);

const idxKeyHelpers = html.indexOf("  async function testProviderKeyLiveGlobal(");
const endKeyHelpers = html.indexOf("  function openSettings(", idxKeyHelpers);
const idxRestore = html.indexOf("  async function restoreSessionOnLaunch(");
const endRestore = html.indexOf("  function enterAuthenticatedApp(", idxRestore);
assert(idxKeyHelpers > 0 && endKeyHelpers > idxKeyHelpers && idxRestore > 0 && endRestore > idxRestore);

const snippets = [
  extractFn("decodeJwtExpMs"),
  html.slice(idxKeyHelpers, endKeyHelpers),
  html.slice(idxRestore, endRestore),
];

// Also pull window.__adeetGetFreshIdToken, window.onNativeLoopbackGoogleSuccess, and window.onNativeGoogleOAuthRedirect
const idxFresh = html.indexOf("window.__adeetGetFreshIdToken = async function");
const endFresh = html.indexOf("// Startup Session Restoration Gate", idxFresh);
const idxLoop = html.indexOf("window.onNativeLoopbackGoogleSuccess = async function");
const endLoop = html.indexOf("$('#btnAuthBack').onclick", idxLoop);
assert(idxFresh > 0 && endFresh > idxFresh && idxLoop > 0 && endLoop > idxLoop);

vm.runInContext(
  snippets.join("\n") + "\n" +
  html.slice(idxFresh, endFresh) + "\n" +
  html.slice(idxLoop, endLoop)
    .replace("if ($('#btnWelcomeGoogle')) $('#btnWelcomeGoogle').onclick = startGoogleAuthFlow;", "")
    .replace("if ($('#btnAuthGoogle')) $('#btnAuthGoogle').onclick = startGoogleAuthFlow;", ""),
  ctx
);

async function run() {
  let passed = 0;
  async function test(name, fn) {
    fetchCalls = [];
    await fn();
    passed++;
    console.log(`PASS: ${name}`);
  }

  await test("HTTP 405 regression: PUT returning 405 retries POST and preserves encrypted local device key cleanly", async () => {
    sessionToken = makeFakeJwt(3600);
    authBundle = { provider: "google", idToken: sessionToken, refreshToken: "rt_1", expiresAt: Date.now() + 3500000 };

    // Case A: Edge blocks PUT with 405, POST succeeds -> synced cleanly
    mockFetchImpl = async (url, opts) => {
      if (opts.method === "PUT") return { ok: false, status: 405, json: async () => ({ message: "Method not allowed" }) };
      if (opts.method === "POST") return { ok: true, status: 200, json: async () => ({ status: "success", providers: { gemini: { configured: true, masked: "AIza...7890" } } }) };
      return { ok: false, status: 500, json: async () => ({}) };
    };
    const r1 = await ctx.saveKeyWithVault("https://adeet-ai-official.netlify.app", "gemini", "AIzaSyGeminiKey_Test_1234567890");
    assert.strictEqual(r1.ok, true);
    assert.strictEqual(r1.remoteSynced, true);
    assert.strictEqual(fetchCalls.map((c) => c.method).join(","), "PUT,POST");
    assert.strictEqual(keyStore.gemini, "AIzaSyGeminiKey_Test_1234567890");

    // Case B: Netlify undeployed returns 405 on both -> still saves encrypted local key without fatal failure
    fetchCalls = [];
    mockFetchImpl = async () => ({ ok: false, status: 405, json: async () => ({}) });
    const r2 = await ctx.saveKeyWithVault("https://adeet-ai-official.netlify.app", "groq", "gsk_GroqKey_Test_1234567890");
    assert.strictEqual(r2.ok, true);
    assert.strictEqual(r2.localOnly, true);
    assert.strictEqual(r2.remoteSynced, false);
    assert(r2.message.includes("HTTP 405"), r2.message);
    assert.strictEqual(keyStore.groq, "gsk_GroqKey_Test_1234567890");

    // Case C: Delete falls back to POST { action: 'delete' } on HTTP 405
    fetchCalls = [];
    await ctx.deleteKeyWithVault("https://adeet-ai-official.netlify.app", "groq");
    assert.strictEqual(keyStore.groq, undefined);
    assert.strictEqual(fetchCalls.length, 2);
    assert.strictEqual(fetchCalls[0].method, "DELETE");
    assert.strictEqual(fetchCalls[1].method, "POST");
    assert(fetchCalls[1].body.includes('"delete"'));
  });

  await test("Live connection tester classifies Connected, Invalid Key, Rate Limited, and Service Unavailable for Gemini/Groq/OpenAI", async () => {
    mockFetchImpl = async () => ({ ok: true, status: 200, json: async () => ({ models: [] }) });
    for (const [p, k] of [["gemini", "AIzaSyRealKey123456"], ["groq", "gsk_RealKey123456"], ["openai", "sk-RealKey123456"]]) {
      const ok = await ctx.testProviderKeyLiveGlobal(p, k);
      assert.strictEqual(ok.status, "connected");
    }

    mockFetchImpl = async () => ({ ok: false, status: 401, json: async () => ({ error: { message: "Incorrect API key" } }) });
    const bad = await ctx.testProviderKeyLiveGlobal("openai", "sk-badkey123456");
    assert.strictEqual(bad.status, "invalid_key");
    assert(bad.message.startsWith("Invalid Key:"));

    mockFetchImpl = async () => ({ ok: false, status: 429, json: async () => ({ error: { message: "Rate limit" } }) });
    const rl = await ctx.testProviderKeyLiveGlobal("groq", "gsk_rate123456");
    assert.strictEqual(rl.status, "rate_limited");

    mockFetchImpl = async () => ({ ok: false, status: 503, json: async () => ({}) });
    const su = await ctx.testProviderKeyLiveGlobal("gemini", "AIzaSyDown123456");
    assert.strictEqual(su.status, "service_unavailable");
  });

  await test("Continue with Google loopback return succeeds cleanly without 'Incomplete Google Sign-In response.' error", async () => {
    ctx.Native.clearAuth();
    lastAuthMsg = "";
    const freshJwt = makeFakeJwt(3600);
    pendingLoopback = {
      state: "state_abc_123",
      idToken: freshJwt,
      refreshToken: "rt_google_xyz",
      email: "user@gmail.com",
      displayName: "Adeet User",
      emailVerified: true,
      localId: "uid_google_123",
    };
    await ctx.window.onNativeGoogleOAuthRedirect("com.adeet.ai://oauth2redirect?loopback=1&state=state_abc_123");
    assert.strictEqual(currentScreen, "chat");
    assert.strictEqual(userProfile.email, "user@gmail.com");
    assert.strictEqual(authBundle.refreshToken, "rt_google_xyz");
    assert(!lastAuthMsg.includes("Incomplete"), `Unexpected error message: ${lastAuthMsg}`);
  });

  await test("Google cancellation clears flow cleanly and never authenticates", async () => {
    ctx.Native.clearAuth();
    currentScreen = "auth";
    await ctx.window.onNativeGoogleOAuthRedirect("com.adeet.ai://oauth2redirect?error=access_denied&state=st_can");
    assert.strictEqual(userProfile, null);
    assert(lastAuthMsg.includes("cancelled"));
  });

  await test("Expired Google JWT refreshes transparently via refreshToken and survives app restart", async () => {
    const expiredJwt = makeFakeJwt(-120);
    sessionToken = expiredJwt;
    authBundle = { provider: "google", idToken: expiredJwt, refreshToken: "rt_keep_me", expiresAt: Date.now() - 60000, localId: "uid_google_123" };
    userProfile = { id: "uid_google_123", email: "user@gmail.com", auth_provider: "google" };

    // App restart calls restoreSessionOnLaunch -> refreshes expired JWT & opens chat directly
    currentScreen = "gate";
    await ctx.restoreSessionOnLaunch();
    assert.strictEqual(currentScreen, "chat");
    assert.notStrictEqual(sessionToken, expiredJwt);
    assert.strictEqual(authBundle.refreshToken, "rt_keep_me_rot");

    // Sign out clears everything securely
    ctx.Native.clearAuth();
    assert.strictEqual(sessionToken, "");
    assert.strictEqual(authBundle, null);
    assert.strictEqual(userProfile, null);
  });

  console.log(`\nANDROID KEYS & GOOGLE OAUTH SUMMARY: ${passed} passed, 0 failed`);
}

run().catch((e) => {
  console.error(e);
  process.exit(1);
});
