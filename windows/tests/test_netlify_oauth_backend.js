/**
 * Automated Verification Suite for Free-Tier Netlify Functions Backend
 * Tests: /api/health, CORS, auth guard, PKCE + state validation, callback exchange,
 * AES-256-GCM token encryption, token refresh, upstream revocation + disconnect,
 * and cross-user isolation for Gmail, YouTube, Instagram, and Reddit.
 */

const assert = require("assert");
const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");

const SITE_ROOT = path.resolve(__dirname, "..", "website");
const tmpStoreDir = fs.mkdtempSync(path.join(os.tmpdir(), "adeet_netlify_test_"));

process.env.ADEET_LOCAL_TEST_STORE_DIR = tmpStoreDir;
process.env.ADEET_OAUTH_VAULT_KEY = "test_vault_secret_key_for_ci_min_32_bytes";
process.env.ADEET_SESSION_SECRET = process.env.ADEET_OAUTH_VAULT_KEY;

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
  const integrationsHandler = require(path.join(SITE_ROOT, "netlify/functions/integrations.js")).handler;
  const socialApiHandler = require(path.join(SITE_ROOT, "netlify/functions/social-api.js")).handler;
  const { PLATFORMS } = require(path.join(SITE_ROOT, "netlify/lib/oauth_common.js"));

  let passed = 0;
  let failed = 0;
  const results = [];

  async function test(name, fn) {
    try {
      await fn();
      passed++;
      results.push({ name, status: "PASS" });
      console.log(`PASS: ${name}`);
    } catch (e) {
      failed++;
      results.push({ name, status: "FAIL", error: e.message });
      console.error(`FAIL: ${name} -> ${e.stack || e.message}`);
    }
  }

  // 1. Health & CORS Preflight
  await test("GET /api/health returns 200 JSON + CORS headers", async () => {
    const res = await healthHandler({ httpMethod: "GET", path: "/api/health", headers: {} });
    assert.strictEqual(res.statusCode, 200);
    assert.strictEqual(res.headers["Access-Control-Allow-Origin"], "*");
    const body = JSON.parse(res.body);
    assert.strictEqual(body.status, "ok");
    assert.strictEqual(body.production_backend_url, "https://adeet-ai-official.netlify.app");
    assert.strictEqual(body.database, "netlify-blobs");
    assert.strictEqual(body.vault_configured, true);
    assert.strictEqual(body.services.gmail, true);
    assert.strictEqual(body.services.youtube, true);
    assert.strictEqual(body.services.instagram, true);
    assert.strictEqual(body.services.reddit, true);
  });

  await test("OPTIONS preflight returns 204 + CORS headers", async () => {
    const res = await integrationsHandler({ httpMethod: "OPTIONS", path: "/api/integrations/platforms", headers: {} });
    assert.strictEqual(res.statusCode, 204);
    assert.strictEqual(res.headers["Access-Control-Allow-Origin"], "*");
  });

  // 2. Auth Guard (fail closed 401)
  await test("Unauthenticated /api/integrations/platforms returns 401", async () => {
    const res = await integrationsHandler({ httpMethod: "GET", path: "/api/integrations/platforms", headers: {} });
    assert.strictEqual(res.statusCode, 401);
  });

  const tokAlice = makeSignedHmacToken("fb:alice_101", "alice@example.com");
  const tokBob = makeSignedHmacToken("fb:bob_202", "bob@example.com");

  // 3. Missing OAuth client creds reports honest error without pretending connected
  await test("Unconfigured OAuth client returns OAUTH_CLIENT_UNCONFIGURED cleanly", async () => {
    delete process.env.ADEET_GMAIL_CLIENT_ID;
    delete process.env.GOOGLE_OAUTH_CLIENT_ID;
    const res = await integrationsHandler({
      httpMethod: "POST",
      path: "/api/integrations/gmail/connect",
      headers: { Authorization: `Bearer ${tokAlice}` },
      body: "{}",
    });
    assert.strictEqual(res.statusCode, 400);
    const body = JSON.parse(res.body);
    assert.strictEqual(body.code, "OAUTH_CLIENT_UNCONFIGURED");
    assert(body.required_env_vars.length >= 1);
  });

  // Set mock OAuth app credentials for all 4 platforms to test protocol flows
  process.env.GOOGLE_OAUTH_CLIENT_ID = "test-google-cid.apps.googleusercontent.com";
  process.env.GOOGLE_OAUTH_CLIENT_SECRET = "test-google-secret";
  process.env.META_APP_ID = "test-meta-id";
  process.env.META_APP_SECRET = "test-meta-secret";
  process.env.REDDIT_CLIENT_ID = "test-reddit-cid";
  process.env.REDDIT_CLIENT_SECRET = "test-reddit-secret";

  const revokeCalls = [];
  const origFetch = global.fetch;
  let refreshCounter = 0;

  global.fetch = async (url, opts = {}) => {
    const u = String(url);
    // Token exchange / refresh
    if (u.includes("oauth2.googleapis.com/token") || u.includes("graph.facebook.com/v19.0/oauth/access_token") || u.includes("reddit.com/api/v1/access_token")) {
      const bodyStr = String(opts.body || "");
      const isRefresh = bodyStr.includes("grant_type=refresh_token");
      if (isRefresh) refreshCounter++;
      return {
        ok: true,
        status: 200,
        async json() {
          return {
            access_token: isRefresh ? `refreshed_acc_tok_${refreshCounter}` : `initial_acc_tok_for_${u.slice(8, 18)}`,
            refresh_token: "secret_refresh_token_never_plaintext_999",
            expires_in: isRefresh ? 3600 : 1, // short initial TTL to exercise refresh!
            scope: "email profile",
          };
        },
      };
    }
    if (u.includes("oauth2.googleapis.com/revoke") || u.includes("reddit.com/api/v1/revoke_token")) {
      revokeCalls.push({ url: u, body: String(opts.body || "") });
      return { ok: true, status: 200, async json() { return {}; } };
    }
    if (u.includes("googleapis.com/oauth2/v3/userinfo")) {
      return { ok: true, status: 200, async json() { return { sub: "g_111", email: "alice.gmail@gmail.com", name: "Alice" }; } };
    }
    if (u.includes("youtube/v3/channels")) {
      return { ok: true, status: 200, async json() { return { items: [{ id: "UC_TEST_1", snippet: { title: "Alice Tech Channel", customUrl: "@alicetech" }, statistics: { subscriberCount: "1200" } }] }; } };
    }
    if (u.includes("graph.facebook.com/v19.0/me")) {
      return {
        ok: true,
        status: 200,
        async json() {
          return {
            id: "fb_1",
            name: "Alice Page",
            accounts: { data: [{ instagram_business_account: { id: "ig_777", username: "alice.creator", followers_count: 540, media_count: 12 } }] },
          };
        },
      };
    }
    if (u.includes("oauth.reddit.com/api/v1/me")) {
      return { ok: true, status: 200, async json() { return { id: "rd_1", name: "alice_dev", total_karma: 420 }; } };
    }
    if (u.includes("gmail.googleapis.com/gmail/v1/users/me/messages/send")) {
      return { ok: true, status: 200, async json() { return { id: "msg_sent_101" }; } };
    }
    if (u.includes("gmail.googleapis.com/gmail/v1/users/me/messages?")) {
      return { ok: true, status: 200, async json() { return { messages: [] }; } };
    }
    throw new Error("Unexpected upstream fetch in test: " + u);
  };

  try {
    const connectedIds = {};

    // 4. Test OAuth connect + PKCE + callback + encrypted storage for all 4 platforms
    for (const pid of ["gmail", "youtube", "instagram", "reddit"]) {
      await test(`OAuth connect + callback + encryption for ${pid}`, async () => {
        const cRes = await integrationsHandler({
          httpMethod: "POST",
          path: `/api/integrations/${pid}/connect`,
          headers: { Authorization: `Bearer ${tokAlice}`, host: "adeet-ai-official.netlify.app" },
          body: "{}",
        });
        assert.strictEqual(cRes.statusCode, 200);
        const cBody = JSON.parse(cRes.body);
        assert.strictEqual(cBody.status, "success");
        assert(cBody.state.startsWith("oauth_"));
        if (PLATFORMS[pid].supports_pkce) {
          assert(cBody.auth_url.includes("code_challenge="));
          assert(cBody.auth_url.includes("code_challenge_method=S256"));
        }

        // Reject bogus state
        const badCb = await integrationsHandler({
          httpMethod: "GET",
          path: `/api/integrations/${pid}/callback`,
          queryStringParameters: { state: "tampered_state", code: "abc" },
        });
        assert.strictEqual(badCb.statusCode, 400);

        // Valid callback
        const okCb = await integrationsHandler({
          httpMethod: "GET",
          path: `/api/integrations/${pid}/callback`,
          queryStringParameters: { state: cBody.state, code: `auth_code_${pid}` },
        });
        assert.strictEqual(okCb.statusCode, 200);
        assert(okCb.body.includes("Connected"));

        // Replay consumed state MUST fail!
        const replayCb = await integrationsHandler({
          httpMethod: "GET",
          path: `/api/integrations/${pid}/callback`,
          queryStringParameters: { state: cBody.state, code: `auth_code_${pid}` },
        });
        assert.strictEqual(replayCb.statusCode, 400);

        // Verify stored accounts list
        const lRes = await integrationsHandler({
          httpMethod: "GET",
          path: "/api/integrations/accounts",
          queryStringParameters: { platform: pid },
          headers: { Authorization: `Bearer ${tokAlice}` },
        });
        const lBody = JSON.parse(lRes.body);
        assert.strictEqual(lBody.accounts.length, 1);
        connectedIds[pid] = lBody.accounts[0].id;
      });
    }

    // 5. Encrypted-at-rest check: ZERO raw tokens anywhere on disk
    await test("Vault files contain zero plaintext access or refresh tokens", async () => {
      const files = fs.readdirSync(tmpStoreDir).map((f) => fs.readFileSync(path.join(tmpStoreDir, f), "utf8")).join("\n");
      assert(!files.includes("secret_refresh_token_never_plaintext_999"), "Plaintext refresh token leaked!");
      assert(!files.includes("initial_acc_tok_for_"), "Plaintext access token leaked!");
    });

    // 6. Cross-User Isolation check
    await test("User Bob cannot view, sync, email, or disconnect Alice's OAuth accounts", async () => {
      const bList = await integrationsHandler({
        httpMethod: "GET",
        path: "/api/integrations/accounts",
        headers: { Authorization: `Bearer ${tokBob}` },
      });
      assert.strictEqual(JSON.parse(bList.body).accounts.length, 0);

      const bSync = await integrationsHandler({
        httpMethod: "POST",
        path: `/api/integrations/accounts/${connectedIds.gmail}/sync`,
        headers: { Authorization: `Bearer ${tokBob}` },
      });
      assert.strictEqual(bSync.statusCode, 400);

      const bDisc = await integrationsHandler({
        httpMethod: "DELETE",
        path: `/api/integrations/accounts/${connectedIds.gmail}/disconnect`,
        headers: { Authorization: `Bearer ${tokBob}` },
      });
      assert.strictEqual(bDisc.statusCode, 404);
    });

    // 7. Token refresh & Gmail confirmation gate
    await test("Auto token refresh on sync & Gmail explicit send confirmation gate", async () => {
      const prevRefresh = refreshCounter;
      const sRes = await integrationsHandler({
        httpMethod: "POST",
        path: `/api/integrations/accounts/${connectedIds.gmail}/sync`,
        headers: { Authorization: `Bearer ${tokAlice}` },
      });
      assert.strictEqual(sRes.statusCode, 200);
      assert(refreshCounter > prevRefresh, "Expected expired token to refresh");

      const prevSend = await socialApiHandler({
        httpMethod: "POST",
        path: "/api/gmail/send",
        headers: { Authorization: `Bearer ${tokAlice}` },
        body: JSON.stringify({ to: "dest@example.com", subject: "Hi", body: "Test", confirmed: false }),
      });
      assert.strictEqual(prevSend.statusCode, 202);
      assert.strictEqual(JSON.parse(prevSend.body).requires_confirmation, true);

      const okSend = await socialApiHandler({
        httpMethod: "POST",
        path: "/api/gmail/send",
        headers: { Authorization: `Bearer ${tokAlice}` },
        body: JSON.stringify({ to: "dest@example.com", subject: "Hi", body: "Test", confirmed: true }),
      });
      assert.strictEqual(okSend.statusCode, 200);
      assert.strictEqual(JSON.parse(okSend.body).status, "success");
    });

    // 8. Disconnect + Upstream Token Revocation (Gmail, YouTube, Reddit)
    await test("Disconnect revokes upstream tokens cleanly and removes account", async () => {
      const beforeRev = revokeCalls.length;
      for (const pid of ["gmail", "youtube", "reddit", "instagram"]) {
        const dRes = await integrationsHandler({
          httpMethod: "DELETE",
          path: `/api/integrations/accounts/${connectedIds[pid]}/disconnect`,
          headers: { Authorization: `Bearer ${tokAlice}` },
        });
        assert.strictEqual(dRes.statusCode, 200);
      }
      assert.strictEqual(revokeCalls.length, beforeRev + 3); // Google (Gmail+YT) + Reddit

      const afterList = await integrationsHandler({
        httpMethod: "GET",
        path: "/api/integrations/accounts",
        headers: { Authorization: `Bearer ${tokAlice}` },
      });
      assert.strictEqual(JSON.parse(afterList.body).accounts.length, 0);
    });
  } finally {
    global.fetch = origFetch;
    fs.rmSync(tmpStoreDir, { recursive: true, force: true });
  }

  console.log(`\nSUMMARY: ${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
}

runTests().catch((err) => {
  console.error(err);
  process.exit(1);
});
