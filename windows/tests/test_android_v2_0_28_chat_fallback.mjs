/**
 * Verification Suite for Android v2.0.28 (assets/www/index.html)
 * Extracts the actual Native, consumeJsonSseStream, callDirectCloud, and executeChatRequest
 * functions from android/app/src/main/assets/www/index.html and verifies Scenarios A-J:
 *   A: Netlify succeeds -> responds via Netlify
 *   B: Netlify HTTP 502 -> falls back seamlessly to direct-cloud Gemini/Groq
 *   C: Netlify HTTP 503 -> falls back seamlessly to direct-cloud
 *   D: Netlify times out -> falls back seamlessly to direct-cloud (including provider === "auto")
 *   E: Direct Gemini fails -> falls back immediately to Groq
 *   F: Netlify 502 + all direct providers fail -> clear truthful error (no mock reply)
 *   G: Follow-up message -> conversation history preserved across fallback turns
 *   H: New chat -> previous conversation context does not leak into new thread
 *   I: Restart app -> persisted AdeetNative keys & provider preference survive reload
 *   J: Auth/client errors (401/403/429) -> do NOT trigger direct-cloud fallback
 */

import assert from "node:assert";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const CAND1 = path.resolve(__dirname, "..");
const REPO_ROOT = fs.existsSync(path.join(CAND1, "android")) ? CAND1 : path.resolve(CAND1, "..");
const INDEX_HTML = fs.readFileSync(
  path.join(REPO_ROOT, "android", "app", "src", "main", "assets", "www", "index.html"),
  "utf8"
);

function extractSection(src, startMarker, endMarker) {
  const s = src.indexOf(startMarker);
  if (s === -1) throw new Error(`Missing start marker: ${startMarker}`);
  const e = src.indexOf(endMarker, s);
  if (e === -1) throw new Error(`Missing end marker: ${endMarker}`);
  return src.slice(s, e);
}

const nativeBlock = extractSection(INDEX_HTML, "const Native = {", "let currentConvId = null;");
const sseAndChatBlock = extractSection(INDEX_HTML, "async function consumeJsonSseStream(", "async function send()");

function createPersistedNativeStore(initial = {}) {
  const prefs = Object.assign(
    {
      token: "valid_bearer_token_123",
      backend: "https://adeet-ai-official.netlify.app",
      provider: "auto",
      keys: {},
      userKeys: {},
      user: { email: "test@example.com", id: "u_test" },
      chats: [],
      msgs: {},
    },
    initial
  );
  return {
    prefs,
    storage: new Map(),
  };
}

function bootAppHarness(persisted, fetchMock) {
  const localMap = persisted.storage;
  const authEvents = [];
  const sseDeltas = [];

  const AdeetNative = {
    isAndroidDevice: () => true,
    isOnline: () => true,
    getBackendUrl: () => persisted.prefs.backend || "",
    setBackendUrl: (v) => { persisted.prefs.backend = v; },
    getCloudApiKey: (p) => persisted.prefs.keys[p] || "",
    setCloudApiKey: (p, k) => {
      if (k) persisted.prefs.keys[p] = k;
      else delete persisted.prefs.keys[p];
    },
    clearCloudApiKey: (p) => { delete persisted.prefs.keys[p]; },
    getUserCloudApiKey: (owner, p) => (persisted.prefs.userKeys[owner] && persisted.prefs.userKeys[owner][p]) || persisted.prefs.keys[p] || "",
    setUserCloudApiKey: (owner, p, k) => {
      if (!persisted.prefs.userKeys[owner]) persisted.prefs.userKeys[owner] = {};
      if (k) persisted.prefs.userKeys[owner][p] = k;
      else delete persisted.prefs.userKeys[owner][p];
    },
    clearUserCloudApiKey: (owner, p) => {
      if (persisted.prefs.userKeys[owner]) delete persisted.prefs.userKeys[owner][p];
    },
    getActiveAiProvider: () => persisted.prefs.provider || "auto",
    setActiveAiProvider: (p) => { persisted.prefs.provider = p; },
    getSessionToken: () => persisted.prefs.token || "",
    saveSessionToken: (t) => { persisted.prefs.token = t; },
    getUserProfile: () => JSON.stringify(persisted.prefs.user || {}),
    clearSession: () => { authEvents.push("clearSession"); persisted.prefs.token = ""; },
    getLocalChats: (q) => JSON.stringify(persisted.prefs.chats.filter((c) => !q || c.title.includes(q))),
    saveLocalChat: (id, title, mode) => {
      if (!persisted.prefs.chats.some((c) => c.id === id)) {
        persisted.prefs.chats.unshift({ id, title, mode });
      }
    },
    getLocalMessages: (cid) => JSON.stringify(persisted.prefs.msgs[cid] || []),
    saveLocalMessage: (id, cid, role, content, mode) => {
      if (!persisted.prefs.msgs[cid]) persisted.prefs.msgs[cid] = [];
      if (!persisted.prefs.msgs[cid].some((m) => m.id === id)) {
        persisted.prefs.msgs[cid].push({ id, role, content, mode });
      }
    },
  };

  const ctx = {
    window: null,
    localStorage: {
      getItem: (k) => (localMap.has(k) ? localMap.get(k) : null),
      setItem: (k, v) => localMap.set(k, String(v)),
      removeItem: (k) => localMap.delete(k),
    },
    navigator: { onLine: true },
    AbortController,
    TextDecoder,
    fetch: fetchMock,
    URL,
    Date,
    JSON,
    Math,
    console,
    setTimeout,
    clearTimeout,
    Promise,
    Error,
    Object,
    Array,
    String,
    Boolean,
    Number,
    encodeURIComponent,
    activeMode: "normal",
    currentConvId: null,
    webSearchEnabled: false,
    floatingActive: false,
    activeAbort: new AbortController(),
    currentOwnerKey: () => (persisted.prefs.user && persisted.prefs.user.email) || "guest",
    isLoopbackOrInvalidUrl: (u) => /^https?:\/\/(localhost|127\.0\.0\.1)/i.test(String(u || "")),
    shouldRunAndroidWebSearch: () => "",
    answerLocalClockOrIdentity: () => "",
    buildMobileSystemInstruction: () => "You are Adeet AI.",
    openFloatingAssistant: () => {},
    openAuthScreen: (_m, msg) => authEvents.push(`openAuth:${msg}`),
    extractResearchSources: () => [],
    apiFetch: async (url, opts, timeoutMs = 45000) => {
      const ac = new AbortController();
      const timer = setTimeout(() => {
        const err = new Error("Request timed out");
        err.code = "TIMEOUT";
        ac.abort(err);
      }, timeoutMs);
      const onOuter = () => ac.abort(opts?.signal?.reason || new Error("Aborted"));
      if (opts?.signal) opts.signal.addEventListener("abort", onOuter, { once: true });
      try {
        return await fetchMock(url, Object.assign({}, opts, { signal: ac.signal }));
      } finally {
        clearTimeout(timer);
      }
    },
  };
  ctx.window = ctx;
  ctx.window.AdeetNative = AdeetNative;
  ctx.window.__adeetGetFreshIdToken = async () => persisted.prefs.token || "";

  vm.createContext(ctx);
  vm.runInContext(
    `${nativeBlock}\n${sseAndChatBlock}\nthis.__exported = { Native, callDirectCloud, executeChatRequest };`,
    ctx
  );

  return {
    ctx,
    authEvents,
    sseDeltas,
    setConv(cid) { ctx.currentConvId = cid; },
    async sendTurn(prompt) {
      if (!ctx.currentConvId) {
        ctx.currentConvId = `conv_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
        ctx.__exported.Native.saveChat(ctx.currentConvId, prompt.slice(0, 32), "normal");
      }
      const uId = `cm_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
      ctx.__exported.Native.saveMsg(uId, ctx.currentConvId, "user", prompt, "normal");
      ctx.activeAbort = new AbortController();
      const deltas = [];
      const res = await ctx.__exported.executeChatRequest(prompt, [], [], uId, {}, (d) => deltas.push(d));
      if (res.reply) {
        ctx.__exported.Native.saveMsg(`ma_${Date.now()}`, ctx.currentConvId, "assistant", res.reply, "normal");
      }
      return { res, deltas, cid: ctx.currentConvId, msgs: ctx.__exported.Native.getMsgs(ctx.currentConvId) };
    },
  };
}

let passed = 0;
let failed = 0;
async function runCase(name, fn) {
  try {
    await fn();
    passed++;
    console.log(`PASS: ${name}`);
  } catch (e) {
    failed++;
    console.error(`FAIL: ${name} -> ${e.stack || e.message}`);
  }
}

await runCase("A: Netlify succeeds -> responds cleanly through Netlify without direct-cloud call", async () => {
  const state = createPersistedNativeStore({ provider: "auto", keys: { groq: "gsk_local", gemini: "AIza_local" } });
  let directCalled = false;
  const app = bootAppHarness(state, async (url) => {
    const u = String(url);
    if (u.includes("/api/chat/stream")) {
      const s = new ReadableStream({
        start(c) {
          c.enqueue(Buffer.from('data: {"event":"response_delta","data":{"delta":"Netlify Hello"}}\n\n'));
          c.enqueue(Buffer.from('data: {"event":"response_completed","data":{"reply":"Netlify Hello","provider":"gemini"}}\n\n'));
          c.close();
        },
      });
      return new Response(s, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    directCalled = true;
    return new Response("", { status: 500 });
  });
  const out = await app.sendTurn("Hi");
  assert.strictEqual(out.res.reply, "Netlify Hello");
  assert.strictEqual(out.res.errText, "");
  assert.strictEqual(directCalled, false);
});

await runCase("B: Netlify HTTP 502 -> automatic direct-cloud fallback works with zero duplicate turns", async () => {
  const state = createPersistedNativeStore({ provider: "auto", keys: { groq: "gsk_test_key_123" } });
  const seenUrls = [];
  const app = bootAppHarness(state, async (url) => {
    const u = String(url);
    seenUrls.push(u);
    if (u.includes("adeet-ai-official.netlify.app/api/chat")) {
      return new Response(JSON.stringify({ errorType: "Error", errorMessage: "Cannot find module './oauth_common.js'" }), { status: 502 });
    }
    if (u.includes("api.groq.com")) {
      const sse = new ReadableStream({
        start(c) {
          c.enqueue(Buffer.from('data: {"choices":[{"delta":{"content":"Groq Direct OK"}}]}\n\n'));
          c.enqueue(Buffer.from("data: [DONE]\n\n"));
          c.close();
        },
      });
      return new Response(sse, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    return new Response("", { status: 404 });
  });
  const out = await app.sendTurn("Hi");
  assert.strictEqual(out.res.reply, "Groq Direct OK");
  assert.strictEqual(out.res.errText, "");
  assert.strictEqual(out.msgs.length, 2, "Exactly 1 user + 1 assistant message stored");
  assert.ok(seenUrls.some((u) => u.includes("api.groq.com")));
});

await runCase("C: Netlify HTTP 503 -> direct-cloud fallback responds", async () => {
  const state = createPersistedNativeStore({ provider: "gemini", keys: { gemini: "AIza_test_key_123" } });
  const app = bootAppHarness(state, async (url) => {
    const u = String(url);
    if (u.includes("adeet-ai-official.netlify.app/api/chat")) {
      return new Response(JSON.stringify({ status: "error", code: "AI_PROVIDER_UNAVAILABLE", message: "No AI provider credentials active" }), { status: 503 });
    }
    if (u.includes("generativelanguage.googleapis.com")) {
      const sse = new ReadableStream({
        start(c) {
          c.enqueue(Buffer.from('data: {"candidates":[{"content":{"parts":[{"text":"Gemini Direct OK"}]},"finishReason":"STOP"}]}\n\n'));
          c.close();
        },
      });
      return new Response(sse, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    return new Response("", { status: 500 });
  });
  const out = await app.sendTurn("Namaste");
  assert.strictEqual(out.res.reply, "Gemini Direct OK");
  assert.strictEqual(out.res.errText, "");
});

await runCase("D: Netlify timeout/network failure in auto mode -> direct-cloud fallback responds", async () => {
  const state = createPersistedNativeStore({ provider: "auto", keys: { gemini: "AIza_only_gem_key" } });
  const app = bootAppHarness(state, async (url) => {
    const u = String(url);
    if (u.includes("adeet-ai-official.netlify.app/api/chat")) {
      const e = new Error("Request timed out");
      e.name = "AbortError";
      e.code = "TIMEOUT";
      throw e;
    }
    if (u.includes("generativelanguage.googleapis.com")) {
      return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: "Gemini recovered timeout" }] } }] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response("", { status: 500 });
  });
  const out = await app.sendTurn("Hi after timeout");
  assert.strictEqual(out.res.reply, "Gemini recovered timeout");
});

await runCase("E: Direct Gemini fails (401) -> switches straight to Groq fallback cleanly", async () => {
  const state = createPersistedNativeStore({ provider: "gemini", keys: { gemini: "AIza_bad", groq: "gsk_good" } });
  let geminiHitCount = 0;
  const app = bootAppHarness(state, async (url) => {
    const u = String(url);
    if (u.includes("adeet-ai-official.netlify.app/api/chat")) {
      return new Response("{}", { status: 502 });
    }
    if (u.includes("generativelanguage.googleapis.com")) {
      geminiHitCount++;
      return new Response(JSON.stringify({ error: { message: "API key not valid" } }), { status: 400 });
    }
    if (u.includes("api.groq.com")) {
      return new Response(JSON.stringify({ choices: [{ message: { content: "Groq rescued invalid Gemini" } }] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response("", { status: 500 });
  });
  const out = await app.sendTurn("Help");
  assert.strictEqual(out.res.reply, "Groq rescued invalid Gemini");
  assert.strictEqual(geminiHitCount, 1, "Must fail fast from invalid Gemini key to Groq instead of retrying all 5 models");
});

await runCase("F: Netlify 502 + all direct providers fail -> clear error shown, zero mock reply", async () => {
  const state = createPersistedNativeStore({ provider: "auto", keys: {} });
  const app = bootAppHarness(state, async () => new Response("{}", { status: 502 }));
  const out = await app.sendTurn("Hi with no keys");
  assert.strictEqual(out.res.reply, "");
  assert.ok(out.res.errText.includes("HTTP 502"));
  assert.strictEqual(out.res.needsConfig, true);
  assert.strictEqual(out.msgs.length, 1, "Only user turn saved when both backend and direct fail");
});

await runCase("G & H: Follow-up preserves history; New chat stays completely isolated", async () => {
  const state = createPersistedNativeStore({ provider: "groq", keys: { groq: "gsk_hist" } });
  const capturedHistLengths = [];
  const capturedAllContents = [];
  const app = bootAppHarness(state, async (url, opts) => {
    const u = String(url);
    if (u.includes("adeet-ai-official.netlify.app/api/chat")) return new Response("{}", { status: 502 });
    if (u.includes("api.groq.com")) {
      const b = JSON.parse(opts.body);
      capturedHistLengths.push(b.messages.length);
      capturedAllContents.push(b.messages.map((m) => m.content).join(" | "));
      const ans = `Answer #${capturedHistLengths.length}`;
      if (b.stream) {
        const sse = new ReadableStream({
          start(c) {
            c.enqueue(Buffer.from(`data: ${JSON.stringify({ choices: [{ delta: { content: ans } }] })}\n\n`));
            c.enqueue(Buffer.from("data: [DONE]\n\n"));
            c.close();
          },
        });
        return new Response(sse, { status: 200, headers: { "Content-Type": "text/event-stream" } });
      }
      return new Response(JSON.stringify({ choices: [{ message: { content: ans } }] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response("", { status: 500 });
  });

  await app.sendTurn("Secret code is Alpha-99");
  await app.sendTurn("Repeat my secret code");
  // Turn 2 must carry Turn 1's user + assistant messages (system + u1 + a1 + u2 = 4)
  assert.strictEqual(capturedHistLengths[1], 4);
  assert.ok(capturedAllContents[1].includes("Alpha-99"));

  // H: Start fresh new chat (currentConvId = null) -> must have ZERO Alpha-99 context
  app.setConv(null);
  await app.sendTurn("Fresh conversation question");
  assert.strictEqual(capturedHistLengths[2], 2); // system + new user only
  assert.ok(!capturedAllContents[2].includes("Alpha-99"));
});

await runCase("I: Simulated app restart retains saved provider & keys", async () => {
  const sharedState = createPersistedNativeStore();
  const boot1 = bootAppHarness(sharedState, async () => new Response("{}", { status: 502 }));
  boot1.ctx.__exported.Native.setProvider("gemini");
  boot1.ctx.__exported.Native.setKey("gemini", "AIza_persisted_restart_key");
  boot1.ctx.__exported.Native.setKey("groq", "gsk_persisted_restart_key");

  // Re-evaluate index.html JS cleanly into a fresh VM sharing only persisted Native/localStorage
  const boot2 = bootAppHarness(sharedState, async (url) => {
    if (String(url).includes("adeet-ai-official.netlify.app")) return new Response("{}", { status: 502 });
    if (String(url).includes("generativelanguage.googleapis.com")) {
      return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: "Persisted Gemini Works" }] } }] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response("", { status: 500 });
  });
  assert.strictEqual(boot2.ctx.__exported.Native.getProvider(), "gemini");
  assert.strictEqual(boot2.ctx.__exported.Native.getKey("gemini"), "AIza_persisted_restart_key");
  assert.strictEqual(boot2.ctx.__exported.Native.getKey("groq"), "gsk_persisted_restart_key");
  const out = await boot2.sendTurn("After restart");
  assert.strictEqual(out.res.reply, "Persisted Gemini Works");
});

await runCase("J: Auth (401) & permission/rate errors (403/429) NEVER bypass to direct-cloud", async () => {
  for (const code of [401, 403, 429]) {
    const state = createPersistedNativeStore({ provider: "groq", keys: { groq: "gsk_should_not_run" } });
    let directRan = false;
    const app = bootAppHarness(state, async (url) => {
      if (String(url).includes("adeet-ai-official.netlify.app/api/chat")) {
        return new Response(JSON.stringify({ message: `Error ${code}` }), { status: code });
      }
      directRan = true;
      return new Response("", { status: 200 });
    });
    const out = await app.sendTurn("Auth check");
    assert.strictEqual(directRan, false, `HTTP ${code} must not fall back to direct cloud`);
    if (code === 401) assert.strictEqual(out.res.abortedAuth, true);
    else assert.ok(out.res.errText.includes(`Error ${code}`));
  }
});

await runCase("K: OpenAI direct fallback + strict per-user key isolation + USER_API_KEY_REQUIRED", async () => {
  const state = createPersistedNativeStore({ provider: "auto", keys: {} });
  const app = bootAppHarness(state, async (url) => {
    const u = String(url);
    if (u.includes("adeet-ai-official.netlify.app/api/chat")) {
      return new Response(JSON.stringify({ status: "error", code: "USER_API_KEY_REQUIRED", setup_required: true, message: "Add your own API key in Settings." }), { status: 400 });
    }
    if (u.includes("api.openai.com")) {
      return new Response(JSON.stringify({ choices: [{ message: { content: "OpenAI direct user key OK" } }] }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    return new Response("", { status: 500 });
  });
  const noKey = await app.sendTurn("Hi without key");
  assert.strictEqual(noKey.res.needsConfig, true);
  assert.ok(noKey.res.errText.includes("API key"));

  app.ctx.__exported.Native.setKey("openai", "sk-alice-openai-direct-test");
  const aliceOut = await app.sendTurn("Hi with OpenAI");
  assert.strictEqual(aliceOut.res.reply, "OpenAI direct user key OK");

  state.prefs.user = { email: "bob@example.com", id: "u_bob" };
  assert.strictEqual(app.ctx.__exported.Native.getKey("openai"), "", "Bob must not see Alice local key");
});

console.log(`\nSUMMARY: ${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
