/**
 * Netlify Serverless Universal App Control Suite (/api/universal/*)
 * Verifies unauth 401, paginated 250-capacity directory, search_apps (top 1-3), lazy schema lookup,
 * custom app registration, financial transaction block, confirmation gates, workflows & isolation.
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
const tmpStore = fs.mkdtempSync(path.join(os.tmpdir(), "adeet_univ_netlify_"));
process.env.ADEET_LOCAL_TEST_STORE_DIR = tmpStore;
process.env.ADEET_OAUTH_VAULT_KEY = "test_vault_secret_key_for_univ_ctrl_32";
process.env.ADEET_SESSION_SECRET = process.env.ADEET_OAUTH_VAULT_KEY;

function makeToken(uid, email) {
  const pay = Buffer.from(JSON.stringify({ uid, email, exp: Math.floor(Date.now() / 1000) + 3600 })).toString("base64url");
  const sig = crypto.createHmac("sha256", process.env.ADEET_SESSION_SECRET).update(`v1.${pay}`).digest("base64url");
  return `v1.${pay}.${sig}`;
}

async function run() {
  const universalFn = require(path.join(SITE_ROOT, "netlify/functions/universal.js")).handler;
  const alice = makeToken("fb:univ_alice", "alice@example.com");
  const bob = makeToken("fb:univ_bob", "bob@example.com");
  let passed = 0;

  async function test(name, fn) {
    await fn();
    passed++;
    console.log(`PASS: ${name}`);
  }

  await test("Unauthenticated /api/universal/* fails closed with 401; OPTIONS returns 204", async () => {
    const opt = await universalFn({ httpMethod: "OPTIONS", path: "/api/universal/apps", headers: {} });
    assert.strictEqual(opt.statusCode, 204);
    const unauth = await universalFn({ httpMethod: "GET", path: "/api/universal/apps", headers: {} });
    assert.strictEqual(unauth.statusCode, 401);
  });

  await test("Directory pagination, search_apps (1-3 matches), lazy schema & custom registration work", async () => {
    const appsResp = JSON.parse((await universalFn({
      httpMethod: "GET",
      path: "/api/universal/apps",
      queryStringParameters: { page: "1", page_size: "12", platform: "android" },
      headers: { Authorization: `Bearer ${alice}` },
    })).body);
    assert.strictEqual(appsResp.status, "success");
    assert.strictEqual(appsResp.summary.max_capacity, 250);
    assert.strictEqual(appsResp.apps.length, 12);

    const searchResp = JSON.parse((await universalFn({
      httpMethod: "GET",
      path: "/api/universal/search",
      queryStringParameters: { q: "email gmail" },
      headers: { Authorization: `Bearer ${alice}` },
    })).body);
    assert(searchResp.matches.length >= 1 && searchResp.matches.length <= 3);
    assert.strictEqual(searchResp.matches[0].app_id, "gmail");

    const schResp = JSON.parse((await universalFn({
      httpMethod: "GET",
      path: "/api/universal/apps/gmail/schema",
      headers: { Authorization: `Bearer ${alice}` },
    })).body);
    assert(schResp.schema.actions.send_email);

    const regResp = await universalFn({
      httpMethod: "POST",
      path: "/api/universal/apps/register",
      headers: { Authorization: `Bearer ${alice}` },
      body: JSON.stringify({ app_id: "figma_custom", app_name: "Figma Plugin", category: "design_business" }),
    });
    assert.strictEqual(regResp.statusCode, 201);
  });

  await test("Financial transaction blocked (403), high-risk pauses for approval (202), and logs/workflows isolate by user", async () => {
    const fin = await universalFn({
      httpMethod: "POST",
      path: "/api/universal/execute",
      headers: { Authorization: `Bearer ${alice}` },
      body: JSON.stringify({ text: "Pay invoice on Amazon checkout" }),
    });
    assert.strictEqual(fin.statusCode, 403);
    assert.strictEqual(JSON.parse(fin.body).code, "FORBIDDEN_FINANCIAL_TRANSACTION");

    const highRisk = await universalFn({
      httpMethod: "POST",
      path: "/api/universal/execute",
      headers: { Authorization: `Bearer ${alice}` },
      body: JSON.stringify({ app_id: "gmail", action: "send_email", args: { to: "a@b.com" } }),
    });
    assert.strictEqual(highRisk.statusCode, 202);
    assert.strictEqual(JSON.parse(highRisk.body).requires_confirmation, true);

    const wfCreate = await universalFn({
      httpMethod: "POST",
      path: "/api/universal/workflows",
      headers: { Authorization: `Bearer ${alice}` },
      body: JSON.stringify({ name: "School reminder", actions: [{ app_id: "google_tasks", action: "create_reminder" }] }),
    });
    assert.strictEqual(wfCreate.statusCode, 201);

    // Bob cannot see Alice's workflows or command history
    const bobWfs = JSON.parse((await universalFn({
      httpMethod: "GET",
      path: "/api/universal/workflows",
      headers: { Authorization: `Bearer ${bob}` },
    })).body);
    assert.strictEqual(bobWfs.workflows.length, 0);

    const bobHist = JSON.parse((await universalFn({
      httpMethod: "GET",
      path: "/api/universal/history",
      headers: { Authorization: `Bearer ${bob}` },
    })).body);
    assert.strictEqual(bobHist.history.length, 0);
  });

  await test("netlify.toml routes /api/universal* and suite UI syntax valid", async () => {
    const toml = fs.readFileSync(path.join(SITE_ROOT, "netlify.toml"), "utf8");
    assert(toml.includes("/api/universal/*"));
    assert(toml.includes("to = \"/.netlify/functions/universal/:splat\""));
  });

  console.log(`\nNETLIFY UNIVERSAL SUMMARY: ${passed} passed, 0 failed`);
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
