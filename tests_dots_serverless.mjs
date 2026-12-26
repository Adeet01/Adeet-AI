import assert from "node:assert/strict";
import crypto from "node:crypto";
import { createRequire } from "node:module";

process.env.ADEET_TEST_VAULT_KEY = "test_vault_key_for_dots_serverless_suite_1234";
process.env.ADEET_SESSION_SECRET = "test_independent_session_secret_dots_serverless_32b";
const require = createRequire(import.meta.url);
const dotsFn = require("./netlify/functions/dots.js");
const workerFn = require("./netlify/functions/dots-worker.js");
const cuFn = require("./netlify/functions/computer-use.js");
const autoFn = require("./netlify/functions/automation.js");

function makeMemoryStore() {
  const mem = new Map();
  return {
    async get(k, opts) {
      const v = mem.get(k);
      if (v === undefined) return null;
      return opts && opts.type === "json" ? JSON.parse(JSON.stringify(v)) : v;
    },
    async setJSON(k, v) {
      mem.set(k, JSON.parse(JSON.stringify(v)));
    },
    async delete(k) {
      mem.delete(k);
    },
  };
}

function makeFakeHmacToken(uid, email) {
  const payload = Buffer.from(JSON.stringify({ uid, email, exp: Math.floor(Date.now() / 1000) + 3600 })).toString("base64url");
  const sig = crypto.createHmac("sha256", process.env.ADEET_SESSION_SECRET).update(`v1.${payload}`).digest("base64url");
  return `v1.${payload}.${sig}`;
}

async function run() {
  const store = makeMemoryStore();
  const u1Tok = makeFakeHmacToken("uid_dots_1", "u1@example.com");
  const u2Tok = makeFakeHmacToken("uid_dots_2", "u2@example.com");

  const mkEvt = (path, method, tok, body = null) => ({
    httpMethod: method,
    path,
    headers: tok ? { authorization: `Bearer ${tok}` } : {},
    queryStringParameters: {},
    body: body ? JSON.stringify(body) : "",
    __testStore: store,
  });

  // 1. Unauthenticated blocked
  const unauth = await dotsFn.handler(mkEvt("/api/dots", "GET", ""));
  assert.equal(unauth.statusCode, 401);

  // 2. Create Dot for User 1
  const created = await dotsFn.handler(mkEvt("/api/dots", "POST", u1Tok, { template_id: "project_manager", name: "Cloud PM Dot" }));
  assert.equal(created.statusCode, 201);
  const dot = JSON.parse(created.body).dot;
  assert.equal(dot.name, "Cloud PM Dot");

  // 3. User 2 cannot read User 1's Dot
  const u2List = JSON.parse((await dotsFn.handler(mkEvt("/api/dots", "GET", u2Tok))).body);
  assert.equal(u2List.dots.length, 0);

  // 4. Memory secret rejection & note CRUD
  const badMem = await dotsFn.handler(mkEvt(`/api/dots/${dot.id}/memory`, "POST", u1Tok, { content: "api_key=sk-1234567890abcdef1234" }));
  assert.equal(badMem.statusCode, 400);
  const okMem = await dotsFn.handler(mkEvt(`/api/dots/${dot.id}/memory`, "POST", u1Tok, { content: "Weekly release target is Friday." }));
  assert.equal(okMem.statusCode, 201);

  // 5. Assign goal that triggers Approval Queue ('send'), then approve via automation.js -> completes!
  const goalRes = JSON.parse((await dotsFn.handler(mkEvt(`/api/dots/${dot.id}/goals`, "POST", u1Tok, { goal: "Review project and send digest" }))).body);
  assert.equal(goalRes.status, "success");
  const tid = goalRes.task.id;
  const aprList = JSON.parse((await autoFn.handler(mkEvt("/api/automation/approvals", "GET", u1Tok))).body);
  const dotApr = (aprList.approvals || []).find((a) => a.action_type === "dot_task_step" && a.target_id === tid);
  assert.ok(dotApr, "Expected pending approval in Approval Center");

  const aprDone = JSON.parse((await autoFn.handler(mkEvt(`/api/automation/approvals/${dotApr.id}/decide`, "POST", u1Tok, { approve: true }))).body);
  assert.equal(aprDone.status, "success");

  const tasksAfter = JSON.parse((await dotsFn.handler(mkEvt("/api/dots/tasks", "GET", u1Tok))).body);
  const finalTask = tasksAfter.tasks.find((t) => t.id === tid);
  assert.equal(finalTask.status, "completed");

  // 6. Scheduled cloud worker tick processes queued goal even with no UI open
  const qRes = await dotsFn.handler(mkEvt(`/api/dots/${dot.id}/goals`, "POST", u1Tok, { goal: "Research release notes", auto_run: false }));
  assert.equal(qRes.statusCode, 201);
  const wRes = JSON.parse((await workerFn.handler({ __testStore: store })).body);
  assert.equal(wRes.status, "success");
  assert.ok(wRes.tasks_processed >= 1);

  // 7. Computer Use boundary on serverless refuses direct local capture
  const cuStatus = await cuFn.handler(mkEvt("/api/computer-use/status", "GET", u1Tok));
  assert.equal(cuStatus.statusCode, 200);
  const cuAct = await cuFn.handler(mkEvt("/api/computer-use/inspect", "POST", u1Tok, {}));
  assert.equal(cuAct.statusCode, 403);

  console.log("ALL 7 SERVERLESS DOTS & COMPUTER-USE BOUNDARY TESTS PASSED");
}

run().catch((e) => {
  console.error(e);
  process.exit(1);
});
