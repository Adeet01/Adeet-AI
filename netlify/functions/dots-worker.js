/**
 * Netlify Scheduled Background Worker for Adeet Dots (Cloud Worker).
 * Executes queued cloud Dot tasks across users even when website tabs are closed.
 * Never touches local PCs or unapproved external mutations.
 */

const { getStoreAdapter, jsonResp } = require("../lib/oauth_common");
const { runQueuedTasksForUser } = require("../lib/dots_store");

exports.handler = async (event) => {
  try {
    const store = await getStoreAdapter(event);
    const idx = (await store.get("dots:worker_users", { type: "json" })) || { uids: [] };
    const uids = Array.isArray(idx.uids) ? idx.uids : [];
    let totalProcessed = 0;
    for (const uid of uids.slice(-100)) {
      const res = await runQueuedTasksForUser(store, uid, 3);
      totalProcessed += Number(res.processed_count || 0);
    }
    return jsonResp(200, { status: "success", users_checked: uids.length, tasks_processed: totalProcessed });
  } catch (e) {
    return jsonResp(500, { status: "error", message: e.message || "Dots worker tick error." });
  }
};
