/**
 * Comprehensive Netlify Functions Security, Isolation, and Functional Verification Suite
 * Covers: instagram-studio.js, smart-home.js, automation.js, command.js, integrations.js, health.js, chat.mjs
 */

import { createRequire } from "module";
import { fileURLToPath } from "url";
const require = createRequire(import.meta.url);
const assert = require("assert");
const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const __dirname = path.dirname(fileURLToPath(import.meta.url));

const CAND_WEB = path.resolve(__dirname, "..", "website");
const SITE_ROOT = fs.existsSync(path.join(CAND_WEB, "netlify")) ? CAND_WEB : path.resolve(__dirname, "..", "..");
const tmpStore = fs.mkdtempSync(path.join(os.tmpdir(), "adeet_adv_netlify_"));
process.env.ADEET_LOCAL_TEST_STORE_DIR = tmpStore;
process.env.ADEET_OAUTH_VAULT_KEY = "test_vault_secret_key_for_adv_caps_min_32";
process.env.ADEET_SESSION_SECRET = process.env.ADEET_OAUTH_VAULT_KEY;

function makeToken(uid, email) {
  const pay = Buffer.from(JSON.stringify({ uid, email, exp: Math.floor(Date.now() / 1000) + 3600 })).toString("base64url");
  const sig = crypto.createHmac("sha256", process.env.ADEET_SESSION_SECRET).update(`v1.${pay}`).digest("base64url");
  return `v1.${pay}.${sig}`;
}

async function run() {
  const healthFn = require(path.join(SITE_ROOT, "netlify/functions/health.js")).handler;
  const igStudioFn = require(path.join(SITE_ROOT, "netlify/functions/instagram-studio.js")).handler;
  const smartHomeFn = require(path.join(SITE_ROOT, "netlify/functions/smart-home.js")).handler;
  const automationFn = require(path.join(SITE_ROOT, "netlify/functions/automation.js")).handler;
  const commandFn = require(path.join(SITE_ROOT, "netlify/functions/command.js")).handler;
  const oauthCommon = require(path.join(SITE_ROOT, "netlify/lib/oauth_common.js"));

  const alice = makeToken("fb:alice_adv", "alice@example.com");
  const bob = makeToken("fb:bob_adv", "bob@example.com");
  let passed = 0;

  async function test(name, fn) {
    await fn();
    passed++;
    console.log(`PASS: ${name}`);
  }

  // 1. Health & Unauthenticated Fail-Closed Checks
  await test("Health exposes new capabilities without secrets; unauth endpoints return 401", async () => {
    const h = JSON.parse((await healthFn({ httpMethod: "GET", path: "/api/health", headers: {} })).body);
    assert.strictEqual(h.services.instagram_studio, true);
    assert.strictEqual(h.services.smart_home, true);
    assert.strictEqual(h.services.automation_center, true);
    assert.strictEqual(h.services.unified_commands, true);

    assert.strictEqual((await igStudioFn({ httpMethod: "GET", path: "/api/studio/instagram/overview", headers: {} })).statusCode, 401);
    assert.strictEqual((await smartHomeFn({ httpMethod: "GET", path: "/api/smart-home/status", headers: {} })).statusCode, 401);
    assert.strictEqual((await automationFn({ httpMethod: "GET", path: "/api/automation/rules", headers: {} })).statusCode, 401);
    assert.strictEqual((await commandFn({ httpMethod: "POST", path: "/api/command", headers: {}, body: "{}" })).statusCode, 401);
  });

  // 2. Dual Instagram Accounts & Meta API Mock
  const store = await oauthCommon.getStoreAdapter({});
  await oauthCommon.storeAccountTokens(store, "fb:alice_adv", "instagram_personal", { access_token: "pers_tok_secret_1", expires_in: 3600 }, {
    external_account_id: "ig_p_1", account_label: "@alice_personal", account_type: "PERSONAL", account_role: "personal",
  });
  await oauthCommon.storeAccountTokens(store, "fb:alice_adv", "instagram", { access_token: "brand_tok_secret_2", expires_in: 3600 }, {
    external_account_id: "17840099", ig_user_id: "17840099", account_label: "@adeet_brand", account_type: "BUSINESS",
  });

  await test("Instagram Studio separates Personal vs Brand and enforces Personal restrictions + Brand approval", async () => {
    const ov = JSON.parse((await igStudioFn({ httpMethod: "GET", path: "/api/studio/instagram/overview", headers: { Authorization: `Bearer ${alice}` } })).body);
    assert.strictEqual(ov.my_instagram.connected, true);
    assert.strictEqual(ov.my_instagram.capabilities.can_publish, false);
    assert.strictEqual(ov.brand_instagram.connected, true);
    assert.strictEqual(ov.brand_instagram.capabilities.can_publish, true);

    // Personal draft saved cleanly; publish blocked cleanly (403 UNSUPPORTED_FOR_PERSONAL_ACCOUNT)
    const pDraft = JSON.parse((await igStudioFn({
      httpMethod: "POST", path: "/api/studio/instagram/calendar", headers: { Authorization: `Bearer ${alice}` },
      body: JSON.stringify({ title: "My Personal Note", caption: "Caption", account_role: "personal" }),
    })).body);
    const pPub = await igStudioFn({
      httpMethod: "POST", path: "/api/studio/instagram/publish", headers: { Authorization: `Bearer ${alice}` },
      body: JSON.stringify({ item_id: pDraft.item.id, confirmed: true }),
    });
    assert.strictEqual(pPub.statusCode, 403);
    assert.strictEqual(JSON.parse(pPub.body).code, "UNSUPPORTED_FOR_PERSONAL_ACCOUNT");

    // Brand draft queues for approval (202) and cannot be touched by Bob
    const bDraft = JSON.parse((await igStudioFn({
      httpMethod: "POST", path: "/api/studio/instagram/calendar", headers: { Authorization: `Bearer ${alice}` },
      body: JSON.stringify({ title: "Brand Launch Reel", caption: "Launch!", media_url: "https://cdn.example.com/a.mp4", account_role: "brand" }),
    })).body);
    const bobApr = await igStudioFn({
      httpMethod: "POST", path: `/api/studio/instagram/calendar/${bDraft.item.id}/submit-approval`, headers: { Authorization: `Bearer ${bob}` }, body: "{}",
    });
    assert.strictEqual(bobApr.statusCode, 404);
    const aprRes = await igStudioFn({
      httpMethod: "POST", path: `/api/studio/instagram/calendar/${bDraft.item.id}/submit-approval`, headers: { Authorization: `Bearer ${alice}` }, body: "{}",
    });
    assert.strictEqual(aprRes.statusCode, 202);
  });

  // 3. Smart Home SSRF Guard + HA Connect/Discover/Verify + Cross-User Isolation + Unified Commands
  const haEntities = {
    "light.bed_1": { entity_id: "light.bed_1", state: "off", attributes: { friendly_name: "Bedroom Smart Light", supported_color_modes: ["brightness", "rgb"] } },
    "fan.bed_fan": { entity_id: "fan.bed_fan", state: "off", attributes: { friendly_name: "Bedroom Broadlink IR Fan", supported_features: 1, percentage: 0 } },
    "switch.hall_relay": { entity_id: "switch.hall_relay", state: "off", attributes: { friendly_name: "Hall Light Relay Switch" } },
  };
  const origFetch = global.fetch;
  global.fetch = async (url, opts = {}) => {
    const u = String(url);
    if (u.startsWith("https://my-ha.ui.nabu.casa/api/config")) {
      return new Response(JSON.stringify({ location_name: "Home", version: "2026.11" }), { status: 200 });
    }
    if (u.startsWith("https://my-ha.ui.nabu.casa/api/states/")) {
      const eid = decodeURIComponent(u.split("/api/states/")[1]);
      return new Response(JSON.stringify(haEntities[eid]), { status: 200 });
    }
    if (u === "https://my-ha.ui.nabu.casa/api/states") {
      return new Response(JSON.stringify(Object.values(haEntities)), { status: 200 });
    }
    if (u.includes("/api/services/light/turn_on")) {
      const b = JSON.parse(opts.body);
      haEntities[b.entity_id].state = "on";
      return new Response(JSON.stringify([haEntities[b.entity_id]]), { status: 200 });
    }
    if (u.includes("/api/services/fan/turn_off")) {
      const b = JSON.parse(opts.body);
      haEntities[b.entity_id].state = "off";
      return new Response(JSON.stringify([haEntities[b.entity_id]]), { status: 200 });
    }
    return new Response(JSON.stringify({}), { status: 404 });
  };

  try {
    await test("Smart Home blocks local LAN SSRF on cloud, connects HA via HTTPS, encrypts token, and verifies commands", async () => {
      const ssrf = await smartHomeFn({
        httpMethod: "POST", path: "/api/smart-home/connect", headers: { Authorization: `Bearer ${alice}` },
        body: JSON.stringify({ base_url: "http://192.168.1.50:8123", access_token: "ha_secret_tok_98765" }),
      });
      assert.strictEqual(ssrf.statusCode, 400);

      const okConn = await smartHomeFn({
        httpMethod: "POST", path: "/api/smart-home/connect", headers: { Authorization: `Bearer ${alice}` },
        body: JSON.stringify({ base_url: "https://my-ha.ui.nabu.casa", access_token: "ha_secret_tok_98765" }),
      });
      assert.strictEqual(okConn.statusCode, 200);
      assert.strictEqual(JSON.parse(okConn.body).discovered_count, 3);

      // Verify zero plaintext HA tokens in Blobs test files
      for (const f of fs.readdirSync(tmpStore)) {
        const content = fs.readFileSync(path.join(tmpStore, f), "utf8");
        assert(!content.includes("ha_secret_tok_98765"), `Plaintext HA token found in ${f}`);
        assert(!content.includes("pers_tok_secret_1"), `Plaintext IG token found in ${f}`);
      }

      // Assign Bedroom room & control via Unified Command Endpoint (voice/chat)
      await smartHomeFn({
        httpMethod: "POST", path: "/api/smart-home/devices/room", headers: { Authorization: `Bearer ${alice}` },
        body: JSON.stringify({ entity_id: "light.bed_1", room_name: "Bedroom" }),
      });

      const cmdRes = JSON.parse((await commandFn({
        httpMethod: "POST", path: "/api/command", headers: { Authorization: `Bearer ${alice}` },
        body: JSON.stringify({ text: "Hey Adeet, turn on my bedroom lights.", source: "voice", use_ai_classifier: false }),
      })).body);
      assert.strictEqual(cmdRes.handled, true);
      assert.strictEqual(cmdRes.status, "success");
      assert.strictEqual(haEntities["light.bed_1"].state, "on");

      // Bob cannot see or control Alice's smart devices
      const bobDevs = JSON.parse((await smartHomeFn({
        httpMethod: "GET", path: "/api/smart-home/devices", headers: { Authorization: `Bearer ${bob}` },
      })).body);
      assert.strictEqual(bobDevs.devices.length, 0);

      // Automation approval gate
      const autReq = await automationFn({
        httpMethod: "POST", path: "/api/automation/rules", headers: { Authorization: `Bearer ${alice}` },
        body: JSON.stringify({ name: "Night Mode", proposed_by_agent: true, actions: [{ tool: "home_control_room", args: { room_name: "all", target_type: "lights", action: "turn_off" } }] }),
      });
      assert.strictEqual(autReq.statusCode, 202);
      const autRuleId = JSON.parse(autReq.body).rule.id;
      const tryEnable = await automationFn({
        httpMethod: "PATCH", path: `/api/automation/rules/${autRuleId}`, headers: { Authorization: `Bearer ${alice}` },
        body: JSON.stringify({ enabled: true }),
      });
      assert.strictEqual(tryEnable.statusCode, 403);
    });
  } finally {
    global.fetch = origFetch;
  }

  // 4. Per-User Key Vault Isolation in CJS AI Bridge & Instagram Generator (Zero Owner Fallback)
  await test("ai_bridge_cjs uses only authenticated user keys with zero owner fallback", async () => {
    const aiBridge = require(path.join(SITE_ROOT, "netlify/lib/ai_bridge_cjs.js"));
    const userKeysMod = await import("file:///" + path.join(SITE_ROOT, "netlify/lib/user_keys.mjs").replace(/\\/g, "/"));
    process.env.GEMINI_API_KEY = "owner_shared_secret_must_never_be_used";
    try {
      const noKeys = await aiBridge.loadDecryptedUserKeys("fb:user_no_keys");
      assert.deepStrictEqual(noKeys, { order: ["gemini", "groq", "openai"], disabled: {}, keys: {} });

      const unconfigured = await aiBridge.generateWithUserAiCjs("fb:user_no_keys", "hi");
      assert.strictEqual(unconfigured.status, "error");
      assert.strictEqual(unconfigured.code, "USER_API_KEY_REQUIRED");
      assert.strictEqual(unconfigured.httpStatus, 400);

      // Save Alice's key using user_keys.mjs (same flow as Settings / PUT /api/keys/gemini)
      const keysStore = await userKeysMod.getUserKeysStore();
      await userKeysMod.setUserProviderKey(keysStore, "fb:alice_adv", "gemini", "AIzaAliceTestSecretKey12345");

      const aliceKeys = await aiBridge.loadDecryptedUserKeys("fb:alice_adv");
      assert.strictEqual(aliceKeys.keys.gemini, "AIzaAliceTestSecretKey12345");
      assert.strictEqual(aliceKeys.keys.groq, undefined);

      const bobKeys = await aiBridge.loadDecryptedUserKeys("fb:bob_adv");
      assert.deepStrictEqual(bobKeys.keys, {});
    } finally {
      delete process.env.GEMINI_API_KEY;
    }
  });

  // 5. Authenticated Integrations + Instagram Studio Session Flow
  await test("Valid Bearer session unlocks both /api/integrations/platforms and /api/studio/instagram/overview", async () => {
    const integrationsFn = require(path.join(SITE_ROOT, "netlify/functions/integrations.js")).handler;
    const unauth = await integrationsFn({ httpMethod: "GET", path: "/api/integrations/platforms", headers: {} });
    assert.strictEqual(unauth.statusCode, 401);

    const integ = await integrationsFn({
      httpMethod: "GET",
      path: "/api/integrations/platforms",
      headers: { Authorization: `Bearer ${alice}` },
    });
    assert.strictEqual(integ.statusCode, 200);
    const integBody = JSON.parse(integ.body);
    assert.strictEqual(integBody.status, "success");

    const igOv = await igStudioFn({
      httpMethod: "GET",
      path: "/api/studio/instagram/overview",
      headers: { Authorization: `Bearer ${alice}` },
    });
    assert.strictEqual(igOv.statusCode, 200);
    assert.strictEqual(JSON.parse(igOv.body).status, "success");
  });

  // 6. Netlify Bundling & Static Module Resolution Audit (Prevents './oauth_common.js' missing module)
  await test("All Netlify functions use static resolvable module imports and netlify.toml routes", async () => {
    const toml = fs.readFileSync(path.join(SITE_ROOT, "netlify.toml"), "utf8");
    assert(toml.includes('included_files = ["netlify/lib/**"]'), "netlify.toml must include netlify/lib/**");
    for (const route of ["/api/studio/instagram/*", "/api/smart-home/*", "/api/automation/*", "/api/command"]) {
      assert(toml.includes(route), `Missing netlify.toml redirect for ${route}`);
    }

    const fnDir = path.join(SITE_ROOT, "netlify/functions");
    const libDir = path.join(SITE_ROOT, "netlify/lib");
    const allFiles = [
      ...fs.readdirSync(fnDir).filter((f) => /\.(js|mjs)$/.test(f)).map((f) => path.join(fnDir, f)),
      ...fs.readdirSync(libDir).filter((f) => /\.(js|mjs)$/.test(f)).map((f) => path.join(libDir, f)),
    ];

    const relRefRe = /(?:require|import\s+(?:[^'"]+\s+from\s+)?|import)\(\s*['"](\.\.?\/[^'"]+)['"]\s*\)|(?:require\s*\(\s*|from\s+)['"](\.\.?\/[^'"]+)['"]/g;
    for (const filePath of allFiles) {
      const src = fs.readFileSync(filePath, "utf8");
      const base = path.basename(filePath);
      if (filePath.startsWith(fnDir)) {
        assert(!src.includes("./oauth_common.js"), `${base} still references broken ./oauth_common.js`);
      }
      if (["chat.mjs", "chat-stream.mjs", "instagram-studio.js", "command_tools.js"].includes(base)) {
        assert(!/await\s+import\s*\(\s*['"]\.\.\//.test(src), `${base} must use static imports instead of dynamic parent import()`);
      }
      let m;
      while ((m = relRefRe.exec(src)) !== null) {
        const relTarget = m[1] || m[2];
        const resolved = path.resolve(path.dirname(filePath), relTarget);
        const candidates = [resolved, `${resolved}.js`, `${resolved}.mjs`, path.join(resolved, "index.js")];
        assert(candidates.some((c) => fs.existsSync(c)), `Unresolved relative module '${relTarget}' in ${filePath}`);
      }
    }

    // Smoke-load every Netlify function entry point
    for (const f of fs.readdirSync(fnDir).filter((x) => /\.(js|mjs)$/.test(x))) {
      const full = path.join(fnDir, f);
      if (f.endsWith(".mjs")) {
        const mod = await import("file:///" + full.replace(/\\/g, "/"));
        assert.strictEqual(typeof mod.default, "function", `${f} missing default handler`);
      } else {
        const mod = require(full);
        assert.strictEqual(typeof mod.handler, "function", `${f} missing CJS handler`);
      }
    }
  });

  console.log(`\nNETLIFY ADVANCED SUMMARY: ${passed} passed, 0 failed`);
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
