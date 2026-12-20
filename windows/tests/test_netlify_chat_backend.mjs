/**
 * Automated Verification Suite for Adeet AI Netlify Serverless Chat Backend
 * Tests:
 *  - /api/health ai_providers metadata & boolean ai_gateway_ready
 *  - Auth guard (401) and CORS preflight (204)
 *  - Strict sequential provider order: Google Gemini (Primary) -> Groq (Fallback 1) -> OpenAI (Fallback 2)
 *  - Genuine streaming SSE across Gemini, Groq (with multi-byte UTF-8 chunk split), and OpenAI
 *  - Cross-provider conversation history preservation in Blobs storage
 *  - Rate-limit (429), timeout, provider errors, independent provider toggles & model overrides
 *  - Zero API key leaks in responses, error messages, or diagnostic logs
 *  - /api/chats* strict per-user isolation
 */

import assert from "node:assert";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath, pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const CAND_WEB = path.resolve(__dirname, "..", "website");
const SITE_ROOT = fs.existsSync(path.join(CAND_WEB, "netlify")) ? CAND_WEB : path.resolve(__dirname, "..", "..");

const tmpStoreDir = fs.mkdtempSync(path.join(os.tmpdir(), "adeet_netlify_chat_test_"));
process.env.ADEET_LOCAL_TEST_STORE_DIR = tmpStoreDir;
process.env.ADEET_OAUTH_VAULT_KEY = "test_vault_secret_key_for_ci_min_32_bytes";
process.env.ADEET_SESSION_SECRET = process.env.ADEET_OAUTH_VAULT_KEY;

function clearProviderEnv() {
  for (const k of [
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GOOGLE_GEMINI_BASE_URL",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "GROQ_API_KEY",
    "GROQ_BASE_URL",
    "NETLIFY_AI_GATEWAY_KEY",
    "ADEET_GEMINI_MODEL",
    "ADEET_GROQ_MODEL",
    "ADEET_OPENAI_MODEL",
    "ADEET_DISABLE_GEMINI",
    "ADEET_DISABLE_GROQ",
    "ADEET_DISABLE_OPENAI",
    "ADEET_PROVIDER_TIMEOUT_MS",
  ]) {
    delete process.env[k];
  }
}

clearProviderEnv();

function makeSignedHmacToken(uid, email) {
  const payload = Buffer.from(
    JSON.stringify({ uid, email, exp: Math.floor(Date.now() / 1000) + 3600 }),
    "utf8"
  ).toString("base64url");
  const sig = crypto
    .createHmac("sha256", process.env.ADEET_SESSION_SECRET)
    .update(`v1.${payload}`)
    .digest("base64url");
  return `v1.${payload}.${sig}`;
}

async function runTests() {
  const healthHandler = require(path.join(SITE_ROOT, "netlify/functions/health.js")).handler;
  const chatHandler = (await import(pathToFileURL(path.join(SITE_ROOT, "netlify/functions/chat.mjs")).href)).default;
  const streamHandler = (await import(pathToFileURL(path.join(SITE_ROOT, "netlify/functions/chat-stream.mjs")).href)).default;
  const chatsHandler = (await import(pathToFileURL(path.join(SITE_ROOT, "netlify/functions/chats.mjs")).href)).default;
  const keysHandler = (await import(pathToFileURL(path.join(SITE_ROOT, "netlify/functions/keys.mjs")).href)).default;
  const { sanitizeErrorMessage, verifyWebCaller } = await import(pathToFileURL(path.join(SITE_ROOT, "netlify/lib/chat_core.mjs")).href);
  const { deleteAllUserKeys, getUserKeysStore } = await import(pathToFileURL(path.join(SITE_ROOT, "netlify/lib/user_keys.mjs")).href);

  const aliceToken = makeSignedHmacToken("uid_alice_chat_1", "alice@example.com");
  const bobToken = makeSignedHmacToken("uid_bob_chat_2", "bob@example.com");

  async function saveTestKey(token, provider, apiKey, primary = undefined) {
    const r = await keysHandler(new Request(`https://adeet-ai-official.netlify.app/api/keys/${provider}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ api_key: apiKey, primary }),
    }));
    assert.strictEqual(r.status, 200);
    return r.json();
  }

  async function resetUserKeys(uid) {
    const store = await getUserKeysStore();
    await deleteAllUserKeys(store, uid);
  }

  let passed = 0;
  let failed = 0;

  async function test(name, fn) {
    clearProviderEnv();
    try {
      await fn();
      passed++;
      console.log(`PASS: ${name}`);
    } catch (e) {
      failed++;
      console.error(`FAIL: ${name} -> ${e.stack || e.message}`);
    } finally {
      clearProviderEnv();
    }
  }

  await test("health.js reports Gemini -> Groq -> OpenAI order and zero exposed secrets", async () => {
    process.env.GEMINI_API_KEY = "AIzaSyFakeTestGeminiSecret999999999";
    process.env.GROQ_API_KEY = "gsk_FakeTestGroqSecret999999999";
    process.env.ADEET_GROQ_MODEL = "llama-3.1-8b-instant";
    const res = await healthHandler({ httpMethod: "GET", path: "/api/health", headers: {} });
    assert.strictEqual(res.statusCode, 200);
    const body = JSON.parse(res.body);
    assert.deepStrictEqual(body.ai_providers.order, ["gemini", "groq", "openai"]);
    assert.strictEqual(body.ai_providers.primary, "gemini");
    assert.strictEqual(body.ai_providers.fallback_1, "groq");
    assert.strictEqual(body.ai_providers.fallback_2, "openai");
    assert.strictEqual(body.ai_providers.gemini.configured, true);
    assert.strictEqual(body.ai_providers.groq.configured, true);
    assert.strictEqual(body.ai_providers.groq.default_model, "llama-3.1-8b-instant");
    assert.strictEqual(body.ai_providers.openai.configured, false);
    assert.strictEqual(body.services.ai_gateway_ready, true);
    assert.ok(!res.body.includes("AIzaSyFakeTestGeminiSecret"));
    assert.ok(!res.body.includes("gsk_FakeTestGroqSecret"));
    assert.ok(!res.body.includes("test_vault_secret_key"));
  });

  await test("Unauthenticated /api/chat, /api/chat/stream, and /api/chats return 401 + OPTIONS 204", async () => {
    for (const [fn, u, m] of [
      [chatHandler, "https://adeet-ai-official.netlify.app/api/chat", "POST"],
      [streamHandler, "https://adeet-ai-official.netlify.app/api/chat/stream", "POST"],
      [chatsHandler, "https://adeet-ai-official.netlify.app/api/chats", "GET"],
    ]) {
      const opt = await fn(new Request(u, { method: "OPTIONS" }));
      assert.strictEqual(opt.status, 204);
      assert.strictEqual(opt.headers.get("Access-Control-Allow-Origin"), "*");
      const unauth = await fn(new Request(u, {
        method: m,
        headers: m === "POST" ? { "Content-Type": "application/json" } : {},
        body: m === "POST" ? JSON.stringify({ message: "hi" }) : undefined,
      }));
      assert.strictEqual(unauth.status, 401);
    }
  });

  await test("Firebase RS256 ID token verification accepts valid adeet-ai JWT and rejects invalid/expired ones", async () => {
    const origFetch = globalThis.fetch;
    const { publicKey, privateKey } = crypto.generateKeyPairSync("rsa", { modulusLength: 2048 });
    const spkiPem = publicKey.export({ type: "spki", format: "pem" });
    const nowSec = Math.floor(Date.now() / 1000);

    function signJwt(hdrObj, payObj, tamperSig = false) {
      const h = Buffer.from(JSON.stringify(hdrObj), "utf8").toString("base64url");
      const p = Buffer.from(JSON.stringify(payObj), "utf8").toString("base64url");
      const signer = crypto.createSign("RSA-SHA256");
      signer.update(`${h}.${p}`);
      let sig = signer.sign(privateKey, "base64url");
      if (tamperSig) sig = (sig[0] === "A" ? "B" : "A") + sig.slice(1);
      return `${h}.${p}.${sig}`;
    }

    globalThis.fetch = async (url, init) => {
      if (String(url).includes("securetoken@system.gserviceaccount.com")) {
        return new Response(JSON.stringify({ test_kid_rsa1: spkiPem }), {
          status: 200,
          headers: { "Content-Type": "application/json", "Cache-Control": "public, max-age=3600" },
        });
      }
      return origFetch(url, init);
    };

    try {
      const validJwt = signJwt(
        { alg: "RS256", kid: "test_kid_rsa1", typ: "JWT" },
        {
          iss: "https://securetoken.google.com/adeet-ai",
          aud: "adeet-ai",
          sub: "firebase_user_abc",
          email: "fbtest@example.com",
          name: "FB Test",
          exp: nowSec + 1800,
        }
      );
      const verified = await verifyWebCaller(new Request("https://adeet-ai-official.netlify.app/api/chats", {
        headers: { Authorization: `Bearer ${validJwt}` },
      }));
      assert.ok(verified);
      assert.strictEqual(verified.uid, "fb:firebase_user_abc");
      assert.strictEqual(verified.auth_provider, "firebase");

      // Expired JWT -> rejected (401)
      const expiredJwt = signJwt(
        { alg: "RS256", kid: "test_kid_rsa1" },
        { iss: "https://securetoken.google.com/adeet-ai", aud: "adeet-ai", sub: "firebase_user_abc", exp: nowSec - 60 }
      );
      assert.strictEqual(await verifyWebCaller(new Request("https://adeet-ai-official.netlify.app/api/chats", {
        headers: { Authorization: `Bearer ${expiredJwt}` },
      })), null);

      // Wrong audience -> rejected
      const wrongAudJwt = signJwt(
        { alg: "RS256", kid: "test_kid_rsa1" },
        { iss: "https://securetoken.google.com/adeet-ai", aud: "other-project", sub: "firebase_user_abc", exp: nowSec + 1800 }
      );
      assert.strictEqual(await verifyWebCaller(new Request("https://adeet-ai-official.netlify.app/api/chats", {
        headers: { Authorization: `Bearer ${wrongAudJwt}` },
      })), null);

      // Tampered signature -> rejected
      const tamperedJwt = signJwt(
        { alg: "RS256", kid: "test_kid_rsa1" },
        { iss: "https://securetoken.google.com/adeet-ai", aud: "adeet-ai", sub: "firebase_user_abc", exp: nowSec + 1800 },
        true
      );
      assert.strictEqual(await verifyWebCaller(new Request("https://adeet-ai-official.netlify.app/api/chats", {
        headers: { Authorization: `Bearer ${tamperedJwt}` },
      })), null);
    } finally {
      globalThis.fetch = origFetch;
    }
  });

  await test("Returns 400 USER_API_KEY_REQUIRED (never falls back to owner env keys) when user has no keys", async () => {
    await resetUserKeys("uid_alice_chat_1");
    await resetUserKeys("uid_bob_chat_2");
    // Even if server env has owner keys set, user chat MUST NOT use them
    process.env.GEMINI_API_KEY = "AIzaSyOwnerShouldNeverBeUsedByAlice99";
    process.env.GROQ_API_KEY = "gsk_OwnerShouldNeverBeUsedByAlice99";
    process.env.OPENAI_API_KEY = "sk-OwnerShouldNeverBeUsedByAlice99";

    const r = await chatHandler(new Request("https://adeet-ai-official.netlify.app/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
      body: JSON.stringify({ message: "Hello" }),
    }));
    assert.strictEqual(r.status, 400);
    const body = await r.json();
    assert.strictEqual(body.code, "USER_API_KEY_REQUIRED");
    assert.strictEqual(body.setup_required, true);
    assert.ok(!body.reply);

    const rs = await streamHandler(new Request("https://adeet-ai-official.netlify.app/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
      body: JSON.stringify({ message: "Hello stream" }),
    }));
    assert.strictEqual(rs.status, 400);
    const sbody = await rs.json();
    assert.strictEqual(sbody.code, "USER_API_KEY_REQUIRED");
  });

  await test("/api/keys AES-256-GCM encryption, masking, replacement, deletion & Alice vs Bob isolation", async () => {
    await resetUserKeys("uid_alice_chat_1");
    await resetUserKeys("uid_bob_chat_2");

    // Unauthenticated rejected
    const rUnauth = await keysHandler(new Request("https://adeet-ai-official.netlify.app/api/keys", { method: "GET" }));
    assert.strictEqual(rUnauth.status, 401);

    // Alice stores Gemini & Groq keys
    const aliceGem1 = "AIzaSyAliceSecretGeminiKey_11112222";
    const aliceGroq1 = "gsk_AliceSecretGroqKey_33334444";
    const put1 = await saveTestKey(aliceToken, "gemini", aliceGem1);
    assert.strictEqual(put1.providers.gemini.configured, true);
    assert.strictEqual(put1.providers.gemini.masked, "AIza...2222");
    assert.ok(!JSON.stringify(put1).includes(aliceGem1), "Raw key must never be returned in PUT response");

    await saveTestKey(aliceToken, "groq", aliceGroq1);

    // GET returns masked only, never raw
    const aliceGet = await (await keysHandler(new Request("https://adeet-ai-official.netlify.app/api/keys", {
      method: "GET",
      headers: { Authorization: `Bearer ${aliceToken}` },
    }))).json();
    assert.strictEqual(aliceGet.encryption, "AES-256-GCM");
    assert.strictEqual(aliceGet.configured_count, 2);
    assert.strictEqual(aliceGet.providers.gemini.masked, "AIza...2222");
    assert.strictEqual(aliceGet.providers.groq.masked, "gsk_...4444");
    assert.ok(!JSON.stringify(aliceGet).includes(aliceGem1));
    assert.ok(!JSON.stringify(aliceGet).includes(aliceGroq1));

    // Disk storage must be encrypted ciphertext, zero plaintext keys
    const vaultFiles = fs.readdirSync(tmpStoreDir).filter((f) => f.endsWith(".json"));
    const combinedDisk = vaultFiles.map((f) => fs.readFileSync(path.join(tmpStoreDir, f), "utf8")).join("\n");
    assert.ok(combinedDisk.includes('"alg":"aes-256-gcm"'));
    assert.ok(!combinedDisk.includes(aliceGem1), "Plaintext Gemini key must NEVER exist on disk");
    assert.ok(!combinedDisk.includes(aliceGroq1), "Plaintext Groq key must NEVER exist on disk");

    // Bob cannot see Alice's keys
    const bobGet = await (await keysHandler(new Request("https://adeet-ai-official.netlify.app/api/keys", {
      method: "GET",
      headers: { Authorization: `Bearer ${bobToken}` },
    }))).json();
    assert.strictEqual(bobGet.configured_count, 0);
    assert.strictEqual(bobGet.providers.gemini.configured, false);
    assert.strictEqual(bobGet.providers.groq.configured, false);

    // Reject masked placeholder writes
    const maskedReject = await keysHandler(new Request("https://adeet-ai-official.netlify.app/api/keys/gemini", {
      method: "PUT",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
      body: JSON.stringify({ api_key: "AIza...2222" }),
    }));
    assert.strictEqual(maskedReject.status, 400);

    // Replace Alice Gemini key & test OpenAI save + HTTP 405 regression (POST save/delete fallback)
    const aliceGem2 = "AIzaSyAliceReplacedGemini_88889999";
    const aliceOpenai1 = "sk-proj-AliceOpenAISecret_55556666";
    const put2 = await saveTestKey(aliceToken, "gemini", aliceGem2);
    assert.strictEqual(put2.providers.gemini.masked, "AIza...9999");

    const putOpenai = await saveTestKey(aliceToken, "openai", aliceOpenai1);
    assert.strictEqual(putOpenai.providers.openai.configured, true);
    assert.strictEqual(putOpenai.providers.openai.masked, "sk-p...6666");
    assert.ok(!JSON.stringify(putOpenai).includes(aliceOpenai1), "Raw OpenAI key must never be returned");

    const postSaveResp = await keysHandler(new Request("https://adeet-ai-official.netlify.app/api/keys/gemini", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
      body: JSON.stringify({ api_key: "AIzaSyPostFallbackGeminiKey_77770000" }),
    }));
    assert.strictEqual(postSaveResp.status, 200, "POST /api/keys/gemini must succeed (no HTTP 405)");
    const postSaveBody = await postSaveResp.json();
    assert.strictEqual(postSaveBody.providers.gemini.masked, "AIza...0000");

    // Delete single provider key (Groq via DELETE, OpenAI via POST action:delete)
    const delGroq = await (await keysHandler(new Request("https://adeet-ai-official.netlify.app/api/keys/groq", {
      method: "DELETE",
      headers: { Authorization: `Bearer ${aliceToken}` },
    }))).json();
    assert.strictEqual(delGroq.deleted, true);
    assert.strictEqual(delGroq.providers.gemini.configured, true);
    assert.strictEqual(delGroq.providers.groq.configured, false);

    const delOpenaiPost = await keysHandler(new Request("https://adeet-ai-official.netlify.app/api/keys/openai", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
      body: JSON.stringify({ action: "delete" }),
    }));
    assert.strictEqual(delOpenaiPost.status, 200);
    assert.strictEqual((await delOpenaiPost.json()).providers.openai.configured, false);

    await resetUserKeys("uid_alice_chat_1");
  });

  await test("Sequential order Gemini -> Groq -> OpenAI and history preservation across providers", async () => {
    await resetUserKeys("uid_alice_chat_1");
    await saveTestKey(aliceToken, "gemini", "AIzaSyTestGeminiKey1234567890abcdef");
    await saveTestKey(aliceToken, "groq", "gsk_TestGroqKey1234567890abcdef");
    await saveTestKey(aliceToken, "openai", "sk-proj-TestOpenAIKey1234567890abcdef");

    const origFetch = globalThis.fetch;
    const origInfo = console.info;
    const diagLogs = [];
    console.info = (msg) => diagLogs.push(String(msg));

    process.env.ADEET_GEMINI_MODEL = "gemini-2.5-flash";
    process.env.ADEET_GROQ_MODEL = "llama-3.3-70b-versatile";
    process.env.ADEET_OPENAI_MODEL = "gpt-4o-mini";
    // Use single model per provider by observing call order per phase:
    let mode = "gemini_ok";
    const callOrder = [];
    const seenPayloads = {};

    globalThis.fetch = async (url, init = {}) => {
      const u = String(url);
      if (u.includes("generativelanguage.googleapis.com")) {
        callOrder.push("gemini");
        const parsed = JSON.parse(init.body || "{}");
        seenPayloads.gemini = parsed;
        if (mode === "gemini_ok") {
          return new Response(JSON.stringify({
            candidates: [{ content: { parts: [{ text: "Gemini says: codename Orion noted." }], role: "model" } }],
          }), { status: 200, headers: { "Content-Type": "application/json" } });
        }
        return new Response(JSON.stringify({ error: { message: "rate limit for AIzaSyTestGeminiKey1234567890abcdef" } }), { status: 429 });
      }
      if (u.includes("api.groq.com")) {
        callOrder.push("groq");
        const parsed = JSON.parse(init.body || "{}");
        seenPayloads.groq = parsed;
        if (mode === "groq_fallback") {
          return new Response(JSON.stringify({
            choices: [{ message: { content: "Groq says: I recall Orion from history." } }],
          }), { status: 200, headers: { "Content-Type": "application/json" } });
        }
        return new Response(JSON.stringify({ error: { message: "groq upstream overloaded" } }), { status: 503 });
      }
      if (u.includes("api.openai.com")) {
        callOrder.push("openai");
        const parsed = JSON.parse(init.body || "{}");
        seenPayloads.openai = parsed;
        return new Response(JSON.stringify({
          choices: [{ message: { content: "OpenAI says: full 2-turn context preserved." } }],
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return origFetch(url, init);
    };

    try {
      // Turn 1: Primary Gemini succeeds; Groq & OpenAI are NOT called
      const r1 = await chatHandler(new Request("https://adeet-ai-official.netlify.app/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
        body: JSON.stringify({ chat_id: "conv_multi_1", message: "Remember codename Orion" }),
      }));
      assert.strictEqual(r1.status, 200);
      const d1 = await r1.json();
      assert.strictEqual(d1.provider, "gemini");
      assert.strictEqual(d1.fallback_used, false);
      assert.deepStrictEqual(callOrder, ["gemini"]);

      // Turn 2: Gemini rate-limited -> Groq Fallback 1 succeeds with Turn 1 history
      callOrder.length = 0;
      mode = "groq_fallback";
      const r2 = await chatHandler(new Request("https://adeet-ai-official.netlify.app/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
        body: JSON.stringify({ chat_id: "conv_multi_1", message: "What was the codename?" }),
      }));
      assert.strictEqual(r2.status, 200);
      const d2 = await r2.json();
      assert.strictEqual(d2.provider, "groq");
      assert.strictEqual(d2.fallback_used, true);
      assert.ok(callOrder.includes("gemini"));
      assert.ok(callOrder.includes("groq"));
      assert.ok(!callOrder.includes("openai"), "OpenAI must not run if Groq Fallback 1 succeeds");
      assert.strictEqual(seenPayloads.groq.messages.length, 4); // system + u1 + a1 + u2
      assert.ok(seenPayloads.groq.messages.some((m) => m.content.includes("codename Orion")));

      // Turn 3: Gemini 429 + Groq 503 -> OpenAI Fallback 2 succeeds with ALL 4 prior turns!
      callOrder.length = 0;
      mode = "openai_fallback";
      const r3 = await chatHandler(new Request("https://adeet-ai-official.netlify.app/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
        body: JSON.stringify({ chat_id: "conv_multi_1", message: "Summarize previous providers" }),
      }));
      assert.strictEqual(r3.status, 200);
      const d3 = await r3.json();
      assert.strictEqual(d3.provider, "openai");
      assert.strictEqual(d3.fallback_used, true);
      assert.ok(callOrder.indexOf("gemini") < callOrder.indexOf("groq"));
      assert.ok(callOrder.indexOf("groq") < callOrder.indexOf("openai"));
      assert.strictEqual(seenPayloads.openai.messages.length, 6); // system + 4 history + u3

      // Diagnostic logs must never contain secrets or user message text
      const combinedLogs = diagLogs.join("\n");
      assert.ok(combinedLogs.includes("adeet_chat_provider_diag"));
      assert.ok(!combinedLogs.includes("AIzaSy"));
      assert.ok(!combinedLogs.includes("gsk_"));
      assert.ok(!combinedLogs.includes("sk-proj-"));
      assert.ok(!combinedLogs.includes("Remember codename Orion"));
    } finally {
      globalThis.fetch = origFetch;
      console.info = origInfo;
    }
  });

  await test("Streaming SSE fallback to Groq preserves multi-byte UTF-8 chunks", async () => {
    await resetUserKeys("uid_alice_chat_1");
    await saveTestKey(aliceToken, "gemini", "AIzaSyFailStreamKey999999999");
    await saveTestKey(aliceToken, "groq", "gsk_StreamKey999999999");
    const origFetch = globalThis.fetch;

    const hindiBytes = Buffer.from('data: {"choices":[{"delta":{"content":"नमस्ते Maik"}}]}\n\n', "utf8");
    const splitAt = 40; // Split mid-Devanagari multibyte UTF-8 sequence!

    globalThis.fetch = async (url) => {
      const u = String(url);
      if (u.includes("generativelanguage.googleapis.com")) {
        return new Response(JSON.stringify({ error: { message: "quota exceeded" } }), { status: 429 });
      }
      if (u.includes("api.groq.com")) {
        const sseStream = new ReadableStream({
          start(controller) {
            controller.enqueue(hindiBytes.subarray(0, splitAt));
            controller.enqueue(hindiBytes.subarray(splitAt));
            controller.enqueue(Buffer.from("data: [DONE]\n\n", "utf8"));
            controller.close();
          },
        });
        return new Response(sseStream, {
          status: 200,
          headers: { "Content-Type": "text/event-stream; charset=utf-8" },
        });
      }
      return origFetch(url);
    };

    try {
      const r = await streamHandler(new Request("https://adeet-ai-official.netlify.app/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
        body: JSON.stringify({ chat_id: "conv_utf8_1", message: "Namaste" }),
      }));
      assert.strictEqual(r.status, 200);
      const rawSse = await r.text();
      assert.ok(rawSse.includes('"event":"response_delta"'));
      assert.ok(rawSse.includes("नमस्ते Maik"), "Multi-byte Hindi UTF-8 must reconstruct cleanly across chunk splits");
      assert.ok(rawSse.includes('"provider":"groq"'));
      assert.ok(rawSse.includes('"fallback_used":true'));
    } finally {
      globalThis.fetch = origFetch;
    }
  });

  await test("Independent disable flag + timeout handling + 429 aggregation + key redaction", async () => {
    const redacted = sanitizeErrorMessage("Bearer tok123 failed key=AIzaSySecret12345678901234 sk-abc1234567890xyz gsk_abc1234567890xyz");
    assert.ok(!redacted.includes("tok123"));
    assert.ok(!redacted.includes("AIzaSySecret"));
    assert.ok(!redacted.includes("sk-abc"));
    assert.ok(!redacted.includes("gsk_abc"));

    const origFetch = globalThis.fetch;
    await resetUserKeys("uid_alice_chat_1");
    await saveTestKey(aliceToken, "gemini", "AIzaSyTimeoutKey1234567890123");
    await saveTestKey(aliceToken, "groq", "gsk_RateLimitKey1234567890");
    await saveTestKey(aliceToken, "openai", "sk-RateLimitKey1234567890");
    process.env.ADEET_DISABLE_GEMINI = "true";
    process.env.ADEET_GROQ_MODEL = "llama-3.3-70b-versatile";
    process.env.ADEET_OPENAI_MODEL = "gpt-4o-mini";

    let geminiCalled = false;
    globalThis.fetch = async (url) => {
      const u = String(url);
      if (u.includes("generativelanguage.googleapis.com")) {
        geminiCalled = true;
      }
      return new Response(JSON.stringify({ error: { message: "Too Many Requests" } }), { status: 429 });
    };

    try {
      const r = await chatHandler(new Request("https://adeet-ai-official.netlify.app/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
        body: JSON.stringify({ message: "Rate limit check" }),
      }));
      assert.strictEqual(geminiCalled, false, "Disabled primary provider must be skipped cleanly");
      assert.strictEqual(r.status, 429);
      const body = await r.json();
      assert.strictEqual(body.code, "AI_RATE_LIMITED");
      assert.ok(body.provider_attempts.every((a) => a.provider !== "gemini"));
    } finally {
      globalThis.fetch = origFetch;
    }
  });

  await test("Gemini timeout & 500 error fail over to Groq; all failing returns 503 with zero duplicate writes", async () => {
    const origFetch = globalThis.fetch;
    await resetUserKeys("uid_alice_chat_1");
    await saveTestKey(aliceToken, "gemini", "AIzaSyTimeoutMock1234567890");
    await saveTestKey(aliceToken, "groq", "gsk_TimeoutFallback123456");
    await saveTestKey(aliceToken, "openai", "sk-TimeoutFallback123456");
    process.env.ADEET_PROVIDER_TIMEOUT_MS = "150";
    process.env.ADEET_GROQ_MODEL = "llama-3.3-70b-versatile";
    process.env.ADEET_OPENAI_MODEL = "gpt-4o-mini";

    let failAll = false;
    let groqCalls = 0;
    let openaiCalls = 0;

    globalThis.fetch = async (url, init = {}) => {
      const u = String(url);
      if (u.includes("generativelanguage.googleapis.com")) {
        if (!failAll) {
          // Simulate hung socket waiting on AbortSignal timeout
          return new Promise((_, reject) => {
            if (init.signal && init.signal.aborted) {
              return reject(Object.assign(new Error("timeout"), { name: "AbortError" }));
            }
            init.signal?.addEventListener("abort", () => {
              reject(Object.assign(new Error(String(init.signal.reason || "timeout")), { name: "AbortError" }));
            });
          });
        }
        return new Response(JSON.stringify({ error: { message: "Internal error" } }), { status: 500 });
      }
      if (u.includes("api.groq.com")) {
        groqCalls++;
        if (!failAll) {
          return new Response(JSON.stringify({ choices: [{ message: { content: "Groq answered after Gemini timeout" } }] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify({ error: { message: "Bad Gateway" } }), { status: 502 });
      }
      if (u.includes("api.openai.com")) {
        openaiCalls++;
        return new Response(JSON.stringify({ error: { message: "Server Error" } }), { status: 503 });
      }
      return origFetch(url, init);
    };

    try {
      // Timeout on Gemini -> immediate failover to Groq without touching OpenAI
      const r1 = await chatHandler(new Request("https://adeet-ai-official.netlify.app/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
        body: JSON.stringify({ chat_id: "conv_timeout_1", message: "Test timeout", client_msg_id: "cmsg_1" }),
      }));
      assert.strictEqual(r1.status, 200);
      const d1 = await r1.json();
      assert.strictEqual(d1.provider, "groq");
      assert.strictEqual(d1.fallback_used, true);
      assert.strictEqual(d1.provider_attempts[0].outcome, "timeout");
      assert.strictEqual(groqCalls, 1);
      assert.strictEqual(openaiCalls, 0);

      // All providers fail -> truthful 503 and ZERO new messages saved into conv_timeout_1
      failAll = true;
      const rFail = await chatHandler(new Request("https://adeet-ai-official.netlify.app/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
        body: JSON.stringify({ chat_id: "conv_timeout_1", message: "Should not persist", client_msg_id: "cmsg_fail" }),
      }));
      assert.strictEqual(rFail.status, 503);
      const dFail = await rFail.json();
      assert.strictEqual(dFail.code, "AI_PROVIDER_UNAVAILABLE");

      const msgsAfterFail = await (await chatsHandler(new Request("https://adeet-ai-official.netlify.app/api/chats/conv_timeout_1/messages", {
        method: "GET",
        headers: { Authorization: `Bearer ${aliceToken}` },
      }))).json();
      assert.strictEqual(msgsAfterFail.messages.length, 2, "Failed attempt must not append user/assistant duplicates");
    } finally {
      globalThis.fetch = origFetch;
    }
  });

  await test("Partial stream interruption & client disconnect abort do not switch providers mid-stream", async () => {
    const origFetch = globalThis.fetch;
    await resetUserKeys("uid_alice_chat_1");
    await saveTestKey(aliceToken, "gemini", "AIzaSyPartialMock1234567890");
    await saveTestKey(aliceToken, "groq", "gsk_PartialShouldNotRun1234");
    await saveTestKey(aliceToken, "openai", "sk-PartialShouldNotRun1234");

    let groqInvoked = false;
    let openaiInvoked = false;

    globalThis.fetch = async (url, init = {}) => {
      const u = String(url);
      if (u.includes("generativelanguage.googleapis.com")) {
        if (String(init.body || "").includes("partial interrupt test")) {
          const brokenStream = new ReadableStream({
            start(controller) {
              controller.enqueue(Buffer.from('data: {"candidates":[{"content":{"parts":[{"text":"Half answer "}]}}]}\n\n', "utf8"));
              setTimeout(() => {
                try { controller.error(new Error("socket reset mid-stream")); } catch (_) {}
              }, 30);
            },
          });
          return new Response(brokenStream, { status: 200, headers: { "Content-Type": "text/event-stream" } });
        }
        return new Promise((_, reject) => {
          init.signal?.addEventListener("abort", () => {
            reject(Object.assign(new Error(String(init.signal.reason || "aborted")), { name: "AbortError" }));
          });
        });
      }
      if (u.includes("api.groq.com")) {
        groqInvoked = true;
        return new Response(JSON.stringify({ choices: [{ message: { content: "should not run" } }] }), { status: 200 });
      }
      if (u.includes("api.openai.com")) {
        openaiInvoked = true;
        return new Response(JSON.stringify({ choices: [{ message: { content: "should not run" } }] }), { status: 200 });
      }
      return origFetch(url, init);
    };

    try {
      // 1) Partial stream failure after chunk emitted -> emits AI_STREAM_INTERRUPTED, zero fallback splice
      const rPart = await streamHandler(new Request("https://adeet-ai-official.netlify.app/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
        body: JSON.stringify({ chat_id: "conv_partial_1", message: "partial interrupt test" }),
      }));
      const partText = await rPart.text();
      assert.ok(partText.includes('"delta":"Half answer "'));
      assert.ok(partText.includes('"code":"AI_STREAM_INTERRUPTED"'));
      assert.strictEqual(groqInvoked, false);
      assert.strictEqual(openaiInvoked, false);

      const savedPart = await chatsHandler(new Request("https://adeet-ai-official.netlify.app/api/chats/conv_partial_1/messages", {
        method: "GET",
        headers: { Authorization: `Bearer ${aliceToken}` },
      }));
      assert.strictEqual(savedPart.status, 404, "Interrupted partial stream must not persist broken thread");

      // 2) Client disconnect aborts upstream immediately without falling back to Groq/OpenAI
      const reqAbort = new AbortController();
      const rDisc = await streamHandler(new Request("https://adeet-ai-official.netlify.app/api/chat/stream", {
        method: "POST",
        signal: reqAbort.signal,
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${aliceToken}` },
        body: JSON.stringify({ chat_id: "conv_disc_1", message: "client disconnect test" }),
      }));
      setTimeout(() => reqAbort.abort(), 30);
      const discText = await rDisc.text();
      assert.strictEqual(groqInvoked, false);
      assert.strictEqual(openaiInvoked, false);
      assert.ok(!discText.includes('"event":"response_completed"'));
    } finally {
      globalThis.fetch = origFetch;
    }
  });

  await test("/api/chats* strict per-user isolation (Alice vs Bob)", async () => {
    // Alice already persisted conv_multi_1 & conv_utf8_1 earlier
    const aliceList = await (await chatsHandler(new Request("https://adeet-ai-official.netlify.app/api/chats", {
      method: "GET",
      headers: { Authorization: `Bearer ${aliceToken}` },
    }))).json();
    assert.ok(aliceList.chats.some((c) => c.id === "conv_multi_1"));

    const bobRead = await chatsHandler(new Request("https://adeet-ai-official.netlify.app/api/chats/conv_multi_1", {
      method: "GET",
      headers: { Authorization: `Bearer ${bobToken}` },
    }));
    assert.strictEqual(bobRead.status, 404);

    const bobDelete = await chatsHandler(new Request("https://adeet-ai-official.netlify.app/api/chats/conv_multi_1", {
      method: "DELETE",
      headers: { Authorization: `Bearer ${bobToken}` },
    }));
    assert.strictEqual(bobDelete.status, 404);
  });

  fs.rmSync(tmpStoreDir, { recursive: true, force: true });
  console.log(`\nSUMMARY: ${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
}

runTests().catch((e) => {
  console.error(e);
  process.exit(1);
});
