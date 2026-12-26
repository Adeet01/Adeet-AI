/**
 * Netlify Serverless Function: Social OAuth Connection Center
 * Endpoints:
 *   GET  /api/integrations/platforms
 *   GET  /api/integrations/accounts
 *   POST /api/integrations/:platform/connect
 *   GET  /api/integrations/:platform/callback
 *   POST /api/integrations/accounts/:id/sync
 *   DELETE|POST /api/integrations/accounts/:id/disconnect
 */

const {
  PLATFORMS,
  disconnectAndRevokeAccount,
  escHtml,
  getPlatformCreds,
  getStoreAdapter,
  handleOAuthCallback,
  htmlResp,
  isApprovedOrigin,
  jsonResp,
  listUserAccounts,
  preflightResp,
  startOAuthFlow,
  syncAccount,
  verifyCaller,
} = require("../lib/oauth_common");

function parsePath(event) {
  let p = String((event && event.path) || "");
  p = p.replace(/^\/\.netlify\/functions\/integrations/, "").replace(/^\/api\/integrations/, "");
  return "/" + p.replace(/^\/+|\/+$/g, "");
}

function renderCallbackHtml(ok, platformId, platformName, detailMsg, targetOrigin = "", androidReturnUrl = "") {
  const accent = ok ? "#1f8a4c" : "#b8422f";
  const badge = ok ? "Connected" : "Authorization Failed";
  const safeOrigin = targetOrigin && isApprovedOrigin(targetOrigin) ? targetOrigin : "";
  const postScript = safeOrigin
    ? `try{if(window.opener){window.opener.postMessage({type:'adeet_oauth_done',platform:${JSON.stringify(String(platformId || ""))},ok:${ok ? "true" : "false"}},${JSON.stringify(safeOrigin)});}}catch(e){}`
    : "";
  const returnActionHtml = androidReturnUrl
    ? `<a class="btn" href="${escHtml(androidReturnUrl)}">Return to Adeet AI</a>`
    : `<button class="btn" onclick="${escHtml(postScript)} window.close();">Return to Adeet AI</button>`;
  const autoReturnScript = androidReturnUrl
    ? `<script>${postScript} setTimeout(function(){ window.location.href = ${JSON.stringify(androidReturnUrl)}; }, 450);</script>`
    : (postScript ? `<script>${postScript}</script>` : "");
  return `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${escHtml(platformName)} — Adeet AI</title>
<style>
  body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px;
    background:#f8f3ea;color:#231f1a;font-family:'Inter',system-ui,sans-serif;}
  .card{max-width:440px;width:100%;background:#fffaf1;border:1px solid #e4d9c4;border-radius:22px;padding:26px;box-shadow:0 16px 40px rgba(35,31,26,.09);}
  .badge{display:inline-block;padding:4px 11px;border-radius:999px;font-size:12px;font-weight:700;background:${accent}20;color:${accent};}
  h2{margin:12px 0 8px;font-size:21px;} p{margin:0 0 14px;line-height:1.5;color:#655b4e;overflow-wrap:anywhere;}
  .btn{display:inline-block;padding:10px 18px;border-radius:999px;background:#d4704d;color:#fff;text-decoration:none;font-weight:600;font-size:14px;border:0;cursor:pointer;}
</style></head><body><div class="card">
  <span class="badge">${badge}</span>
  <h2>${escHtml(platformName)}</h2>
  <p>${escHtml(detailMsg)}</p>
  ${returnActionHtml}
</div>
${autoReturnScript}
</body></html>`;
}

exports.handler = async (event) => {
  if (event.httpMethod === "OPTIONS") return preflightResp();

  const route = parsePath(event);
  const method = (event.httpMethod || "GET").toUpperCase();
  const store = await getStoreAdapter(event);

  try {
    // Public OAuth redirect callback validated strictly by single-use state token (contains bound uid)
    const cbMatch = route.match(/^\/([a-z0-9_-]+)\/callback$/i);
    if (method === "GET" && cbMatch) {
      const pid = cbMatch[1].toLowerCase();
      const qs = event.queryStringParameters || {};
      const res = await handleOAuthCallback(store, pid, qs.state || "", qs.code || "", qs.error || "");
      const disp = (PLATFORMS[pid] && PLATFORMS[pid].display_name) || pid;
      const p = res.payload || {};
      const targetOrigin = p.callback_origin || "";
      const androidReturnUrl = (p.client_context === "android" && p.state)
        ? `com.adeet.ai://oauth2redirect?integration=${encodeURIComponent(pid)}&state=${encodeURIComponent(p.state)}&ok=${res.statusCode === 200 ? "1" : "0"}`
        : "";
      if (res.statusCode === 200) {
        const acctLabel = (p.account && p.account.account_label) || disp;
        return htmlResp(200, renderCallbackHtml(true, pid, disp, `Connected ${acctLabel}. You can close this window and return to Adeet AI.`, targetOrigin, androidReturnUrl));
      }
      return htmlResp(res.statusCode, renderCallbackHtml(false, pid, disp, p.message || "OAuth verification failed.", targetOrigin, androidReturnUrl));
    }

    // All remaining endpoints require verified caller identity
    const user = await verifyCaller(event);
    if (!user) {
      return jsonResp(401, {
        status: "error",
        code: "AUTH_REQUIRED",
        message: "Sign in to Adeet AI (valid Bearer session/Firebase token required) to manage Social OAuth accounts.",
      });
    }

    if (method === "GET" && route === "/platforms") {
      const accts = await listUserAccounts(store, user.uid);
      const byPlat = {};
      for (const a of accts) {
        if (!byPlat[a.platform]) byPlat[a.platform] = [];
        byPlat[a.platform].push(a);
      }
      const platforms = Object.keys(PLATFORMS).map((pid) => {
        const spec = PLATFORMS[pid];
        const creds = getPlatformCreds(pid);
        const list = byPlat[pid] || [];
        return {
          platform: pid,
          display_name: spec.display_name,
          oauth_configured: Boolean(creds.client_id && creds.client_secret),
          required_env_vars: spec.required_env_vars,
          supports_multi_account: spec.supports_multi_account,
          default_scopes: spec.default_scopes,
          eligibility_note: spec.eligibility_note,
          connected_count: list.length,
          accounts: list,
        };
      });
      return jsonResp(200, { status: "success", user_uid: user.uid, platforms });
    }

    if (method === "GET" && route === "/accounts") {
      const plat = (event.queryStringParameters && event.queryStringParameters.platform) || null;
      const accounts = await listUserAccounts(store, user.uid, plat);
      return jsonResp(200, { status: "success", accounts });
    }

    const connMatch = route.match(/^\/([a-z0-9_-]+)\/connect$/i);
    if (method === "POST" && connMatch) {
      let body = {};
      try { body = JSON.parse(event.body || "{}"); } catch (_) {}
      const out = await startOAuthFlow(event, store, user, connMatch[1], body);
      return jsonResp(out.statusCode, out.payload);
    }

    const syncMatch = route.match(/^\/accounts\/([^/]+)\/sync$/i);
    if (method === "POST" && syncMatch) {
      const res = await syncAccount(store, user.uid, syncMatch[1]);
      return jsonResp(res.status === "success" ? 200 : 400, res);
    }

    const discMatch = route.match(/^\/accounts\/([^/]+)\/disconnect$/i);
    if ((method === "DELETE" || method === "POST") && discMatch) {
      const res = await disconnectAndRevokeAccount(store, user.uid, discMatch[1]);
      return jsonResp(res.status === "success" ? 200 : 404, res);
    }

    return jsonResp(404, { status: "error", message: `Unknown integrations route: ${route}` });
  } catch (e) {
    const code = e && e.code === "SERVER_VAULT_UNCONFIGURED" ? 500 : 400;
    return jsonResp(code, { status: "error", code: e.code || "INTEGRATION_ERROR", message: e.message || "Unexpected error." });
  }
};
