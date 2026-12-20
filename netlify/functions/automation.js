/**
 * Netlify Serverless Function: Automation Center & Approval Queue API
 * Routes: /api/automation/rules, /api/automation/rules/:id, /api/automation/rules/:id/run,
 *         /api/automation/history, /api/approvals, /api/approvals/:id/decide
 */

const crypto = require("crypto");
const { getStoreAdapter, jsonResp, preflightResp, verifyCaller } = require("../lib/oauth_common");
const {
  appendHistory,
  appendIntegrationEvent,
  decideApproval,
  enqueueApproval,
  getAutomations,
  listApprovals,
  listHistory,
  redactSecrets,
  saveAutomations,
} = require("../lib/advanced_store");
const { controlDevice, controlRoom, discoverDevices } = require("../lib/smart_home_common");
const { loadState: loadDotsState, saveState: saveDotsState, runQueuedTasksForUser } = require("../lib/dots_store");

function parsePath(event) {
  const raw = String((event && (event.rawUrl || event.path)) || "");
  let pathname = raw;
  try { if (raw.startsWith("http")) pathname = new URL(raw).pathname; } catch (_) {}
  pathname = pathname
    .replace(/^\/\.netlify\/functions\/automation/, "")
    .replace(/^\/api\/automation/, "");
  return "/" + pathname.replace(/^\/+|\/+$/g, "");
}

exports.handler = async (event) => {
  if (event.httpMethod === "OPTIONS") return preflightResp();
  const user = await verifyCaller(event);
  if (!user) return jsonResp(401, { status: "error", code: "AUTH_REQUIRED", message: "Authentication required." });

  const store = await getStoreAdapter(event);
  const route = parsePath(event);
  const method = (event.httpMethod || "GET").toUpperCase();
  const qs = event.queryStringParameters || {};
  let body = {};
  try { body = JSON.parse(event.body || "{}"); } catch (_) {}

  try {
    if (route === "/rules" && method === "GET") {
      return jsonResp(200, { status: "success", rules: await getAutomations(store, user.uid) });
    }

    if (route === "/rules" && method === "POST") {
      const name = String(body.name || "").trim().slice(0, 160);
      if (!name) return jsonResp(400, { status: "error", message: "Automation rule name is required." });
      const proposed = Boolean(body.proposed_by_agent);
      const acts = Array.isArray(body.actions) ? redactSecrets(body.actions) : [];
      const disruptive = proposed || acts.some((a) => String((a && a.tool) || "").startsWith("instagram_publish") || String((a && a.tool) || "") === "home_control_room");
      const reqApr = body.requires_approval !== undefined ? Boolean(body.requires_approval) : disruptive;
      const enabled = (reqApr || proposed) ? false : (body.enabled !== undefined ? Boolean(body.enabled) : true);
      const rule = {
        id: `aut_${crypto.randomBytes(6).toString("hex")}`,
        name,
        description: String(body.description || "").slice(0, 500),
        category: String(body.category || "general").slice(0, 40),
        trigger_type: String(body.trigger_type || "schedule"),
        schedule: body.schedule || { time: "22:00", frequency: "daily" },
        condition: body.condition || {},
        actions: acts,
        requires_approval: reqApr,
        approved_by_user: !reqApr,
        enabled,
        proposed_by_agent: proposed,
        last_run_at: "",
        last_status: "idle",
        last_error: "",
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      };
      const rules = await getAutomations(store, user.uid);
      rules.unshift(rule);
      await saveAutomations(store, user.uid, rules);

      let approval = null;
      if (reqApr) {
        approval = await enqueueApproval(store, user.uid, {
          action_type: "automation_enable",
          target_id: rule.id,
          title: `Approve Automation: ${rule.name}`,
          preview: { rule_id: rule.id, trigger_type: rule.trigger_type, schedule: rule.schedule, actions: rule.actions },
          risk_level: proposed ? "medium" : "low",
          requested_by: proposed ? "agent" : "user",
        });
      }
      return jsonResp(reqApr ? 202 : 200, {
        status: reqApr ? "confirmation_required" : "success",
        requires_confirmation: reqApr,
        rule,
        approval,
      });
    }

    const patchRule = route.match(/^\/rules\/([^/]+)$/);
    if (patchRule && (method === "PATCH" || method === "PUT")) {
      const rules = await getAutomations(store, user.uid);
      const idx = rules.findIndex((r) => r.id === patchRule[1]);
      if (idx < 0) return jsonResp(404, { status: "error", message: "Automation rule not found." });
      const cur = rules[idx];
      if (body.enabled === true && cur.requires_approval && !cur.approved_by_user) {
        return jsonResp(403, { status: "error", code: "APPROVAL_REQUIRED", message: "Approve this automation in the Approval Center before enabling it." });
      }
      rules[idx] = Object.assign({}, cur, {
        name: body.name ? String(body.name).slice(0, 160) : cur.name,
        description: body.description !== undefined ? String(body.description).slice(0, 500) : cur.description,
        schedule: body.schedule || cur.schedule,
        actions: Array.isArray(body.actions) ? redactSecrets(body.actions) : cur.actions,
        enabled: body.enabled !== undefined ? Boolean(body.enabled) : cur.enabled,
        updated_at: new Date().toISOString(),
      });
      await saveAutomations(store, user.uid, rules);
      return jsonResp(200, { status: "success", rule: rules[idx] });
    }

    if (patchRule && method === "DELETE") {
      const rules = await getAutomations(store, user.uid);
      const next = rules.filter((r) => r.id !== patchRule[1]);
      if (next.length === rules.length) return jsonResp(404, { status: "error", message: "Automation rule not found." });
      await saveAutomations(store, user.uid, next);
      return jsonResp(200, { status: "success", deleted: patchRule[1] });
    }

    const runMatch = route.match(/^\/rules\/([^/]+)\/run$/);
    if (runMatch && method === "POST") {
      const rules = await getAutomations(store, user.uid);
      const rule = rules.find((r) => r.id === runMatch[1]);
      if (!rule) return jsonResp(404, { status: "error", message: "Automation rule not found." });
      if (rule.requires_approval && !rule.approved_by_user) {
        return jsonResp(403, { status: "error", code: "APPROVAL_REQUIRED", message: "Automation awaits approval." });
      }
      const steps = [];
      let failed = false;
      let firstErr = "";
      for (const act of rule.actions || []) {
        const tool = String((act && act.tool) || "");
        const args = (act && act.args) || {};
        let res;
        if (tool === "home_control_room") res = await controlRoom(store, user.uid, args.room_name || "all", args.target_type || "lights", args.action || "turn_off", args.params || {}, "automation");
        else if (tool === "home_control_device") res = await controlDevice(store, user.uid, args.entity_id || args.device || "", args.action || "toggle", args.params || {}, "automation");
        else if (tool === "device_availability_check") res = await discoverDevices(store, user.uid);
        else if (tool === "reminder_notify") res = { status: "success", message: args.note || `Reminder: ${rule.name}` };
        else res = { status: "error", message: `Unsupported automation action tool: ${tool}` };
        if (res.status !== "success") { failed = true; if (!firstErr) firstErr = res.message || "Failed"; }
        steps.push({ tool, result: res });
      }
      rule.last_run_at = new Date().toISOString();
      rule.last_status = failed ? "failed" : "success";
      rule.last_error = firstErr;
      await saveAutomations(store, user.uid, rules);
      if (failed) await appendIntegrationEvent(store, user.uid, "automation", "automation_failed", "warning", { rule_id: rule.id, error: firstErr });
      await appendHistory(store, user.uid, { source: "automation", tool_name: `automation:${rule.name}`, target_type: "automation_rule", target_id: rule.id, status: rule.last_status, verified: !failed, error_message: firstErr });
      return jsonResp(failed ? 400 : 200, { status: rule.last_status, rule_id: rule.id, steps, error: firstErr });
    }

    if (route === "/history" && method === "GET") {
      return jsonResp(200, { status: "success", history: await listHistory(store, user.uid, Number(qs.limit || 50)) });
    }

    if (route === "/approvals" && method === "GET") {
      return jsonResp(200, { status: "success", approvals: await listApprovals(store, user.uid, qs.status || null) });
    }

    const aprDec = route.match(/^\/approvals\/([^/]+)\/decide$/);
    if (aprDec && method === "POST") {
      const apr = await decideApproval(store, user.uid, aprDec[1], Boolean(body.approve), body.note || "");
      if (!apr) return jsonResp(404, { status: "error", message: "Approval item not found." });
      if (apr.status === "approved" && apr.action_type === "automation_enable") {
        const rules = await getAutomations(store, user.uid);
        const r = rules.find((x) => x.id === apr.target_id);
        if (r) {
          r.approved_by_user = true;
          r.enabled = true;
          r.updated_at = new Date().toISOString();
          await saveAutomations(store, user.uid, rules);
        }
      } else if (apr.action_type === "dot_task_step") {
        const dstate = await loadDotsState(store, user.uid);
        const dt = dstate.tasks.find((t) => t.id === apr.target_id);
        if (dt) {
          if (apr.status === "approved") {
            dt._approved_step_index = dt.current_step_index;
            dt.status = "queued";
            dt.blocker = "";
            await saveDotsState(store, user.uid, dstate);
            await runQueuedTasksForUser(store, user.uid, 2);
          } else {
            dt.status = "cancelled";
            dt.blocker = "Rejected in Approval Center.";
            await saveDotsState(store, user.uid, dstate);
          }
        }
      }
      return jsonResp(200, { status: "success", approval: apr });
    }

    return jsonResp(404, { status: "error", message: `Unknown automation route: ${route}` });
  } catch (e) {
    return jsonResp(500, { status: "error", message: e.message || "Automation error." });
  }
};
