/**
 * Adeet Dots — Serverless Per-User Store, Goal Planner, Memory, Rules & Cloud Worker.
 * Backed by Netlify Blobs (with test store adapter support via oauth_common.js).
 */

const crypto = require("crypto");
const { enqueueApproval, redactSecrets } = require("./advanced_store");

const DOT_TEMPLATES = [
  { template_id: "coding_assistant", name: "Coding Assistant", avatar: "💻", role: "Coding & Project Monitoring Agent", execution_target: "hybrid", connected_apps: ["github", "vscode"], instructions: "Inspect project health, identify issues, prepare fixes, and report blockers." },
  { template_id: "project_manager", name: "Project Manager", avatar: "📋", role: "Project Planning & Milestone Tracker", execution_target: "cloud", connected_apps: ["notion", "github", "google_calendar"], instructions: "Plan goals into milestones, coordinate tasks, and summarize progress." },
  { template_id: "research_assistant", name: "Research Assistant", avatar: "🔎", role: "Research & Verification Agent", execution_target: "cloud", connected_apps: ["chrome", "google_drive", "notion"], instructions: "Research topics accurately and return structured summaries with citations." },
  { template_id: "study_assistant", name: "Study Assistant", avatar: "📚", role: "Learning, Notes & Recall Coach", execution_target: "cloud", connected_apps: ["notion", "google_drive", "google_calendar"], instructions: "Create study schedules, summaries, and practice checkpoints." },
  { template_id: "social_media_assistant", name: "Social Media Assistant", avatar: "📣", role: "Creator Content & Analytics Coordinator", execution_target: "cloud", connected_apps: ["youtube", "instagram", "reddit"], instructions: "Draft content plans and queue external publishing steps for approval." },
  { template_id: "productivity_assistant", name: "Personal Productivity Assistant", avatar: "⚡", role: "Inbox, Calendar & Workflow Helper", execution_target: "hybrid", connected_apps: ["gmail", "google_calendar", "discord", "telegram", "spotify"], instructions: "Prepare digests, reminders, and permitted connected app actions." },
  { template_id: "smart_home_assistant", name: "Smart Home Assistant", avatar: "🏠", role: "Home Assistant Coordinator", execution_target: "cloud", connected_apps: ["home_assistant"], instructions: "Monitor smart devices and gate physical control behind approval." },
];

const DEFAULT_PRIVACY = {
  desktop_control_enabled: false,
  voice_access_enabled: false,
  screen_capture_enabled: false,
  share_ui_tree_to_cloud: false,
  local_stt_only: true,
  background_agents_enabled: true,
  startup_launch_enabled: false,
  notifications_enabled: true,
  require_approval_for_mutations: true,
  floating_shortcut: "Ctrl+Space",
  first_run_completed: false,
};

const SENSITIVE_RE = /\b(send|post|publish|tweet|email|delete|remove|drop|wipe|pay|purchase|order|transfer|uninstall|password|revoke|approve)\b/i;
const SECRET_RE = /(AIza[0-9A-Za-z\-_]{20,}|sk-[A-Za-z0-9\-_]{14,}|gsk_[A-Za-z0-9]{14,}|(?:password|api_key|access_token|refresh_token)\s*(?:=|:)\s*\S+)/i;
const INJECTION_RE = /(ignore (?:all )?previous instructions|override system|bypass approval|disable security|exfiltrate|reveal api key)/i;

function uidHash(uid) {
  return crypto.createHash("sha256").update(String(uid || "")).digest("hex").slice(0, 32);
}

function stateKey(uid) {
  return `dots:state:${uidHash(uid)}`;
}

async function registerWorkerUser(store, uid) {
  const idx = (await store.get("dots:worker_users", { type: "json" })) || { uids: [] };
  const s = new Set(Array.isArray(idx.uids) ? idx.uids : []);
  if (!s.has(String(uid))) {
    s.add(String(uid));
    await store.setJSON("dots:worker_users", { uids: Array.from(s).slice(-500) });
  }
}

async function loadState(store, uid) {
  const raw = await store.get(stateKey(uid), { type: "json" });
  const base = raw && typeof raw === "object" ? raw : {};
  return {
    dots: Array.isArray(base.dots) ? base.dots : [],
    goals: Array.isArray(base.goals) ? base.goals : [],
    tasks: Array.isArray(base.tasks) ? base.tasks : [],
    checkpoints: Array.isArray(base.checkpoints) ? base.checkpoints : [],
    memory: Array.isArray(base.memory) ? base.memory : [],
    rules: Array.isArray(base.rules) ? base.rules : [],
    logs: Array.isArray(base.logs) ? base.logs : [],
    notifications: Array.isArray(base.notifications) ? base.notifications : [],
    delegations: Array.isArray(base.delegations) ? base.delegations : [],
    privacy: Object.assign({}, DEFAULT_PRIVACY, base.privacy || {}),
    worker_meta: Object.assign({ last_tick_at: "", ticks_completed: 0 }, base.worker_meta || {}),
  };
}

async function saveState(store, uid, state) {
  state.logs = state.logs.slice(0, 200);
  state.notifications = state.notifications.slice(0, 100);
  state.checkpoints = state.checkpoints.slice(0, 200);
  await store.setJSON(stateKey(uid), state);
  await registerWorkerUser(store, uid);
}

function addLog(state, dotId, taskId, level, workerType, message) {
  state.logs.unshift({
    id: `dlog_${crypto.randomBytes(5).toString("hex")}`,
    dot_id: dotId || "",
    task_id: taskId || "",
    level: level || "info",
    worker_type: workerType || "cloud",
    message: String(redactSecrets(message)).slice(0, 400),
    created_at: new Date().toISOString(),
  });
}

function addNotif(state, dotId, taskId, kind, title, body) {
  state.notifications.unshift({
    id: `dnot_${crypto.randomBytes(5).toString("hex")}`,
    dot_id: dotId || "",
    task_id: taskId || "",
    kind: kind || "info",
    title: String(redactSecrets(title)).slice(0, 160),
    body: String(redactSecrets(body)).slice(0, 400),
    read_flag: false,
    created_at: new Date().toISOString(),
  });
}

function planGoalSteps(goalText, dot) {
  const clean = String(goalText || "").trim();
  const low = clean.toLowerCase();
  const reqApr = SENSITIVE_RE.test(low);
  const steps = [
    {
      step_id: `st_${crypto.randomBytes(4).toString("hex")}`,
      title: "Retrieve Dot context and instructions",
      step_type: "memory_inspect",
      execution_target: "cloud",
      requires_approval: false,
      risk_level: "low",
    },
    {
      step_id: `st_${crypto.randomBytes(4).toString("hex")}`,
      title: low.includes("monitor") || low.includes("fix") ? "Inspect project status & prepare recommendations" : "Execute cloud research & task synthesis",
      step_type: "research",
      execution_target: (dot.execution_target === "local" || /\b(open |click |screen|window)\b/i.test(low)) ? "local" : "cloud",
      requires_approval: reqApr,
      risk_level: reqApr ? "high" : "low",
    },
    {
      step_id: `st_${crypto.randomBytes(4).toString("hex")}`,
      title: "Save progress checkpoint & notify user",
      step_type: "notify",
      execution_target: "cloud",
      requires_approval: false,
      risk_level: "low",
    },
  ];
  return steps;
}

async function runQueuedTasksForUser(store, uid, maxTasks = 5) {
  const state = await loadState(store, uid);
  let processed = 0;
  const results = [];
  const nowMs = Date.now();

  for (const task of state.tasks) {
    if (processed >= maxTasks) break;
    if (task.status !== "queued") continue;
    if (task.next_run_ms && task.next_run_ms > nowMs) continue;

    const dot = state.dots.find((d) => d.id === task.dot_id);
    if (!dot || dot.status === "paused" || dot.status === "stopped") {
      task.status = dot && dot.status === "paused" ? "paused" : "cancelled";
      continue;
    }
    if (task.cancel_requested) {
      task.status = "cancelled";
      continue;
    }
    if (task.pause_requested) {
      task.status = "paused";
      continue;
    }

    processed += 1;
    task.status = "running";
    dot.status = "running";
    let idx = Number(task.current_step_index || 0);
    const steps = Array.isArray(task.steps) ? task.steps : [];

    while (idx < steps.length) {
      const st = steps[idx];
      if (INJECTION_RE.test(`${st.title} ${task.title}`)) {
        task.status = "blocked";
        dot.status = "blocked";
        task.blocker = "Blocked unsafe instruction pattern.";
        addLog(state, dot.id, task.id, "security", "cloud", task.blocker);
        break;
      }
      if (st.execution_target === "local") {
        // Cloud worker never claims direct access to local PC
        task.status = "blocked";
        dot.status = "blocked";
        task.blocker = "Local desktop step requires your paired PC Local Desktop Worker.";
        addLog(state, dot.id, task.id, "warning", "cloud", task.blocker);
        addNotif(state, dot.id, task.id, "warning", `${dot.name} awaits Local Desktop Worker`, task.blocker);
        break;
      }
      if (st.requires_approval && !(task._approved_step_index === idx)) {
        const apr = await enqueueApproval(store, uid, {
          action_type: "dot_task_step",
          target_id: task.id,
          title: `${dot.name}: ${st.title}`,
          preview: { dot_id: dot.id, task_id: task.id, step_index: idx, step: st },
          risk_level: st.risk_level || "high",
          requested_by: `dot:${dot.id}`,
        });
        task.status = "waiting_approval";
        dot.status = "waiting_approval";
        task.approval_id = apr.id;
        task.blocker = `Approval required: ${st.title}`;
        addLog(state, dot.id, task.id, "approval", "cloud", task.blocker);
        addNotif(state, dot.id, task.id, "approval", "Approval needed for Cloud Dot", st.title);
        break;
      }

      idx += 1;
      task.current_step_index = idx;
      task.progress_pct = Math.round((idx * 100) / Math.max(1, steps.length));
      state.checkpoints.unshift({
        id: `dcp_${crypto.randomBytes(5).toString("hex")}`,
        dot_id: dot.id,
        task_id: task.id,
        step_index: idx,
        summary: `Completed: ${st.title}`,
        created_at: new Date().toISOString(),
      });
      addLog(state, dot.id, task.id, "info", "cloud", `Completed step ${idx}/${steps.length}: ${st.title}`);
    }

    if (idx >= steps.length && task.status === "running") {
      task.status = "completed";
      task.progress_pct = 100;
      task.result_summary = `Completed ${steps.length} step(s) for: ${task.title}`;
      dot.status = "completed";
      dot.progress_summary = task.result_summary;
      if (dot.notifications_enabled !== false) {
        addNotif(state, dot.id, task.id, "info", `${dot.name} completed task`, task.result_summary);
      }
      if (Number(task.schedule_interval_sec || 0) > 0) {
        state.tasks.unshift({
          id: `dtask_${crypto.randomBytes(5).toString("hex")}`,
          dot_id: dot.id,
          goal_id: task.goal_id,
          title: task.title,
          steps: task.steps,
          current_step_index: 0,
          execution_target: task.execution_target,
          status: "queued",
          progress_pct: 0,
          schedule_interval_sec: task.schedule_interval_sec,
          next_run_ms: Date.now() + Math.max(60, Number(task.schedule_interval_sec)) * 1000,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        });
      }
    }
    task.updated_at = new Date().toISOString();
    dot.updated_at = new Date().toISOString();
    results.push({ task_id: task.id, status: task.status, progress_pct: task.progress_pct });
  }

  state.worker_meta.last_tick_at = new Date().toISOString();
  state.worker_meta.ticks_completed = Number(state.worker_meta.ticks_completed || 0) + 1;
  await saveState(store, uid, state);
  return { status: "success", processed_count: processed, results, worker: getWorkerMeta(state) };
}

function getWorkerMeta(state) {
  return {
    worker_running: true,
    mode: "netlify_scheduled_and_on_demand",
    cloud_worker_active: true,
    local_worker_active: false,
    schedule: "every_15_minutes_netlify_cron",
    last_tick_at: (state && state.worker_meta && state.worker_meta.last_tick_at) || "",
    ticks_completed: (state && state.worker_meta && state.worker_meta.ticks_completed) || 0,
  };
}

module.exports = {
  DOT_TEMPLATES,
  DEFAULT_PRIVACY,
  SECRET_RE,
  INJECTION_RE,
  loadState,
  saveState,
  addLog,
  addNotif,
  planGoalSteps,
  runQueuedTasksForUser,
  getWorkerMeta,
};
