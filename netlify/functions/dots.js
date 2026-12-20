/**
 * Netlify Serverless Function: Adeet Dots Personal Agent Platform API
 */

const crypto = require("crypto");
const { getStoreAdapter, jsonResp, preflightResp, verifyCaller } = require("../lib/oauth_common");
const { listApprovals, redactSecrets } = require("../lib/advanced_store");
const {
  DOT_TEMPLATES,
  SECRET_RE,
  addLog,
  getWorkerMeta,
  loadState,
  planGoalSteps,
  runQueuedTasksForUser,
  saveState,
} = require("../lib/dots_store");

function parsePath(event) {
  const raw = String((event && (event.rawUrl || event.path)) || "");
  let pathname = raw;
  try { if (raw.startsWith("http")) pathname = new URL(raw).pathname; } catch (_) {}
  pathname = pathname.replace(/^\/\.netlify\/functions\/dots/, "").replace(/^\/api\/dots/, "");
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
    const state = await loadState(store, user.uid);

    if (route === "/" && method === "GET") {
      return jsonResp(200, {
        status: "success",
        dots: state.dots,
        templates: DOT_TEMPLATES,
        tasks: state.tasks.slice(0, 60),
        pending_approvals: await listApprovals(store, user.uid, "pending"),
        rules: state.rules,
        notifications: state.notifications.slice(0, 30),
        logs: state.logs.slice(0, 50),
        privacy: state.privacy,
        worker: getWorkerMeta(state),
      });
    }

    if (route === "/" && method === "POST") {
      const tpl = DOT_TEMPLATES.find((t) => t.template_id === String(body.template_id || "").toLowerCase()) || {};
      const name = String(redactSecrets(body.name || tpl.name || "")).trim().slice(0, 100);
      if (!name) return jsonResp(400, { status: "error", message: "Dot name is required." });
      const dot = {
        id: `dot_${crypto.randomBytes(5).toString("hex")}`,
        name,
        avatar: String(body.avatar || tpl.avatar || "🤖").slice(0, 16),
        role: String(redactSecrets(body.role || tpl.role || "Personal Assistant")).slice(0, 160),
        personality: String(redactSecrets(body.personality || "Focused, transparent, privacy-first.")).slice(0, 400),
        instructions: String(redactSecrets(body.instructions || tpl.instructions || "")).slice(0, 2000),
        responsibilities: Array.isArray(body.responsibilities) ? body.responsibilities.slice(0, 20) : [],
        connected_apps: Array.isArray(body.connected_apps) ? body.connected_apps : (tpl.connected_apps || []),
        permissions: Object.assign({ allow_web: true, allow_connected_apps: true, allow_desktop: false, allow_notifications: true, allow_delegation: true, max_steps: 12, time_budget_seconds: 240 }, body.permissions || {}),
        memory_scope: ["isolated", "project", "shared_user"].includes(body.memory_scope) ? body.memory_scope : "isolated",
        execution_target: ["cloud", "local", "hybrid"].includes(body.execution_target) ? body.execution_target : (tpl.execution_target || "cloud"),
        status: "idle",
        notifications_enabled: body.notifications_enabled !== false,
        progress_summary: "",
        last_error: "",
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      };
      state.dots.unshift(dot);
      addLog(state, dot.id, "", "info", "cloud", `Created Dot '${dot.name}' (${dot.execution_target}).`);
      await saveState(store, user.uid, state);
      return jsonResp(201, { status: "success", dot });
    }

    if (route === "/privacy") {
      if (method === "GET") return jsonResp(200, { status: "success", privacy: state.privacy });
      for (const k of Object.keys(state.privacy)) {
        if (k in body) state.privacy[k] = typeof state.privacy[k] === "boolean" ? Boolean(body[k]) : String(body[k]).slice(0, 40);
      }
      await saveState(store, user.uid, state);
      return jsonResp(200, { status: "success", privacy: state.privacy });
    }

    if (route === "/worker/tick") {
      if (method === "GET") return jsonResp(200, { status: "success", worker: getWorkerMeta(state) });
      return jsonResp(200, await runQueuedTasksForUser(store, user.uid, 5));
    }

    if (route === "/tasks" && method === "GET") {
      const list = qs.dot_id ? state.tasks.filter((t) => t.dot_id === qs.dot_id) : state.tasks;
      return jsonResp(200, { status: "success", tasks: list.slice(0, 60), worker: getWorkerMeta(state) });
    }

    const taskCtrl = route.match(/^\/tasks\/([^/]+)\/control$/);
    if (taskCtrl && method === "POST") {
      const task = state.tasks.find((t) => t.id === taskCtrl[1]);
      if (!task) return jsonResp(404, { status: "error", message: "Task not found." });
      const act = String(body.action || "").toLowerCase();
      if (act === "pause") { task.pause_requested = true; task.status = "paused"; }
      else if (act === "resume") { task.pause_requested = false; task.status = "queued"; }
      else if (act === "cancel") { task.cancel_requested = true; task.status = "cancelled"; }
      else if (act === "run_now") { task.pause_requested = false; task.status = "queued"; task.next_run_ms = 0; }
      task.updated_at = new Date().toISOString();
      await saveState(store, user.uid, state);
      if (act === "run_now") return jsonResp(200, await runQueuedTasksForUser(store, user.uid, 3));
      return jsonResp(200, { status: "success", task });
    }

    if (route === "/rules") {
      if (method === "GET") return jsonResp(200, { status: "success", rules: state.rules });
      if (method === "POST") {
        const name = String(redactSecrets(body.name || "")).trim().slice(0, 160);
        if (!name) return jsonResp(400, { status: "error", message: "Rule name required." });
        const rule = {
          id: `drule_${crypto.randomBytes(5).toString("hex")}`,
          dot_id: String(body.dot_id || ""),
          name,
          trigger_type: String(body.trigger_type || "event"),
          trigger_config: body.trigger_config || {},
          actions: Array.isArray(body.actions) ? redactSecrets(body.actions) : [],
          enabled: body.enabled !== false,
          created_at: new Date().toISOString(),
        };
        state.rules.unshift(rule);
        await saveState(store, user.uid, state);
        return jsonResp(201, { status: "success", rule });
      }
    }

    const ruleItem = route.match(/^\/rules\/([^/]+)$/);
    if (ruleItem && method === "DELETE") {
      state.rules = state.rules.filter((r) => r.id !== ruleItem[1]);
      await saveState(store, user.uid, state);
      return jsonResp(200, { status: "success", deleted_id: ruleItem[1] });
    }

    if (route === "/notifications" && method === "GET") {
      return jsonResp(200, { status: "success", notifications: state.notifications });
    }

    const dotGoal = route.match(/^\/([^/]+)\/goals$/);
    if (dotGoal && method === "POST") {
      const dot = state.dots.find((d) => d.id === dotGoal[1]);
      if (!dot) return jsonResp(404, { status: "error", message: "Dot not found." });
      const gtxt = String(redactSecrets(body.goal || body.goal_text || "")).trim().slice(0, 1000);
      if (!gtxt) return jsonResp(400, { status: "error", message: "Goal is required." });
      const steps = planGoalSteps(gtxt, dot);
      const gid = `dgoal_${crypto.randomBytes(5).toString("hex")}`;
      const tid = `dtask_${crypto.randomBytes(5).toString("hex")}`;
      const goal = { id: gid, dot_id: dot.id, goal_text: gtxt, plan: steps, status: "queued", progress_pct: 0, created_at: new Date().toISOString() };
      const task = { id: tid, dot_id: dot.id, goal_id: gid, title: gtxt.slice(0, 180), steps, current_step_index: 0, execution_target: dot.execution_target, status: "queued", progress_pct: 0, schedule_interval_sec: Number(body.schedule_interval_sec || 0), created_at: new Date().toISOString(), updated_at: new Date().toISOString() };
      state.goals.unshift(goal);
      state.tasks.unshift(task);
      addLog(state, dot.id, tid, "info", "cloud", `Planned ${steps.length} step(s) for goal: ${gtxt.slice(0, 140)}`);
      await saveState(store, user.uid, state);
      const execution = body.auto_run !== false ? await runQueuedTasksForUser(store, user.uid, 2) : null;
      return jsonResp(201, { status: "success", goal, task, execution });
    }

    const dotCtrl = route.match(/^\/([^/]+)\/control$/);
    if (dotCtrl && method === "POST") {
      const dot = state.dots.find((d) => d.id === dotCtrl[1]);
      if (!dot) return jsonResp(404, { status: "error", message: "Dot not found." });
      const act = String(body.action || "").toLowerCase();
      if (act === "pause") dot.status = "paused";
      else if (act === "resume") dot.status = "idle";
      else if (act === "stop") {
        dot.status = "stopped";
        state.tasks.filter((t) => t.dot_id === dot.id && ["queued", "running", "paused", "waiting_approval"].includes(t.status)).forEach((t) => { t.status = "cancelled"; t.cancel_requested = true; });
      }
      dot.updated_at = new Date().toISOString();
      await saveState(store, user.uid, state);
      return jsonResp(200, { status: "success", dot });
    }

    const dotMem = route.match(/^\/([^/]+)\/memory$/);
    if (dotMem) {
      const dotId = dotMem[1];
      if (method === "GET") {
        return jsonResp(200, { status: "success", memory: { dot_id: dotId, agent_notes: state.memory.filter((m) => m.dot_id === dotId) } });
      }
      if (method === "POST") {
        const txt = String(redactSecrets(body.content || "")).trim();
        if (!txt) return jsonResp(400, { status: "error", message: "Memory content required." });
        if (SECRET_RE.test(txt)) return jsonResp(400, { status: "rejected", code: "SENSITIVE_SECRET_BLOCKED", message: "Refused sensitive credential in agent memory." });
        const note = { id: `dmem_${crypto.randomBytes(5).toString("hex")}`, dot_id: dotId, category: body.category || "context", content: txt.slice(0, 1500), created_at: new Date().toISOString() };
        state.memory.unshift(note);
        await saveState(store, user.uid, state);
        return jsonResp(201, { status: "success", id: note.id, note });
      }
    }

    const dotMemItem = route.match(/^\/([^/]+)\/memory\/([^/]+)$/);
    if (dotMemItem) {
      const [_, dotId, noteId] = dotMemItem;
      if (method === "DELETE") {
        state.memory = state.memory.filter((m) => !(m.dot_id === dotId && m.id === noteId));
        await saveState(store, user.uid, state);
        return jsonResp(200, { status: "success", deleted_id: noteId });
      }
      if (method === "PATCH" || method === "PUT") {
        const n = state.memory.find((m) => m.dot_id === dotId && m.id === noteId);
        if (!n) return jsonResp(404, { status: "error", message: "Memory entry not found." });
        const txt = String(redactSecrets(body.content || "")).trim();
        if (SECRET_RE.test(txt)) return jsonResp(400, { status: "rejected", message: "Refused sensitive content." });
        n.content = txt.slice(0, 1500);
        await saveState(store, user.uid, state);
        return jsonResp(200, { status: "success", note: n });
      }
    }

    const dotItem = route.match(/^\/([^/]+)$/);
    if (dotItem) {
      const dot = state.dots.find((d) => d.id === dotItem[1]);
      if (!dot) return jsonResp(404, { status: "error", message: "Dot not found." });
      if (method === "GET") {
        return jsonResp(200, {
          status: "success",
          dot,
          tasks: state.tasks.filter((t) => t.dot_id === dot.id),
          memory: { dot_id: dot.id, agent_notes: state.memory.filter((m) => m.dot_id === dot.id) },
          logs: state.logs.filter((l) => l.dot_id === dot.id),
        });
      }
      if (method === "DELETE") {
        state.dots = state.dots.filter((d) => d.id !== dot.id);
        await saveState(store, user.uid, state);
        return jsonResp(200, { status: "success", deleted_id: dot.id });
      }
      if (method === "PATCH" || method === "PUT") {
        Object.assign(dot, redactSecrets({
          name: body.name || dot.name,
          instructions: body.instructions !== undefined ? body.instructions : dot.instructions,
          role: body.role || dot.role,
          execution_target: body.execution_target || dot.execution_target,
        }));
        dot.updated_at = new Date().toISOString();
        await saveState(store, user.uid, state);
        return jsonResp(200, { status: "success", dot });
      }
    }

    return jsonResp(404, { status: "error", message: `Unknown Dots route: ${route}` });
  } catch (e) {
    return jsonResp(500, { status: "error", message: e.message || "Dots backend error." });
  }
};
