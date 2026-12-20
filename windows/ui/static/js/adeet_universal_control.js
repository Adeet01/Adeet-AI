/* Adeet AI — Universal App Control Dashboard Module
 * Shared cleanly across Windows Desktop, Android, and Website Studio.
 * Provides all 10 sections:
 *  1. App Directory (paginated)   2. Connected Apps       3. App Search (`search_apps`)
 *  4. Connection Manager          5. Permissions Center   6. Command History
 *  7. Automation Builder          8. Workflow Monitor     9. Integration Diagnostics
 * 10. Developer Integration Settings
 */
(function () {
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  let subSec = 'directory';
  let curPage = 1;
  let curCat = 'all';

  function statusBadge(st) {
    const s = String(st || 'unknown').toLowerCase();
    const cls = (s === 'connected' || s === 'installed' || s === 'connected_authorized' || s === 'installed_local' || s === 'success')
      ? 'ok'
      : (s === 'awaiting_configuration' || s === 'disconnected' || s === 'waiting_for_approval' || s === 'confirmation_required' ? 'warn' : (s === 'error' || s === 'unsupported' ? 'bad' : ''));
    return `<span class="adeet-badge ${cls}">${esc(s.replace(/_/g, ' ').toUpperCase())}</span>`;
  }

  function formatPerms(app) {
    const p = Array.isArray(app.required_permissions) ? app.required_permissions : [];
    return p.length ? p.join(', ') : 'None (URI / Local Launch)';
  }

  async function renderUniversalControlTab(body, apiJson) {
    const plat = (window.AdeetNative && window.AdeetNative.isAndroidDevice && window.AdeetNative.isAndroidDevice()) ? 'android' : 'windows';
    const [appsRes, diagRes] = await Promise.all([
      apiJson(`/api/universal/apps?page=${curPage}&page_size=12&category=${encodeURIComponent(curCat)}&platform=${plat}`),
      apiJson('/api/universal/diagnostics'),
    ]);

    if (appsRes.status !== 'success') {
      const isAuth = appsRes._http === 401 || appsRes.code === 'AUTH_REQUIRED';
      body.innerHTML = `
        <div class="adeet-glass-card">
          <b>Universal App Control Unavailable</b>
          <p style="font-size:12.5px;color:var(--mute);margin:8px 0">${esc(appsRes.message || 'Sign in to Adeet AI to access the Universal App Controller.')}</p>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            ${isAuth ? '<button type="button" class="adeet-btn primary" id="btnUnivSignIn">Sign In / Refresh Session</button>' : ''}
            <button type="button" class="adeet-btn" id="btnUnivRetry">Retry</button>
          </div>
        </div>`;
      const sBtn = document.getElementById('btnUnivSignIn');
      if (sBtn) sBtn.onclick = () => {
        const cBtn = document.getElementById('btnCloseAdeetSuite');
        if (cBtn) cBtn.click();
        if (typeof window.openAuthScreen === 'function') window.openAuthScreen('signin', 'Sign in to access Universal App Control.', true);
      };
      const rBtn = document.getElementById('btnUnivRetry');
      if (rBtn) rBtn.onclick = () => renderUniversalControlTab(body, apiJson);
      return;
    }

    const summary = appsRes.summary || { registered_count: 60, max_capacity: 250, categories: [] };
    const apps = appsRes.apps || [];
    const cats = summary.categories || [];
    const diag = diagRes.status === 'success' ? diagRes : {};

    const navSections = [
      { id: 'directory', label: '1. App Directory' },
      { id: 'connected', label: '2. Connected Apps' },
      { id: 'search', label: '3. App Search' },
      { id: 'connections', label: '4. Connection Manager' },
      { id: 'permissions', label: '5. Permissions Center' },
      { id: 'history', label: '6. Command History' },
      { id: 'builder', label: '7. Automation Builder' },
      { id: 'monitor', label: '8. Workflow Monitor' },
      { id: 'diagnostics', label: '9. Integration Diagnostics' },
      { id: 'developer', label: '10. Developer Settings' },
    ];

    let html = `
      <div class="adeet-glass-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <div>
            <b>Universal App Control (${esc(summary.registered_count || apps.length)} / ${esc(summary.max_capacity || 250)} Registry Slots)</b>
            <div style="font-size:12px;color:var(--mute)">Dynamic discovery, 4-tier routing (API · Browser · Desktop · Android), risk gating &amp; verified audit history.</div>
          </div>
          <span class="adeet-badge ok">Lazy Schema Engine Active</span>
        </div>
        <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:10px">
          ${navSections.map(s => `<button type="button" class="adeet-tab-btn ${subSec === s.id ? 'active' : ''}" data-usec="${s.id}" style="font-size:11.5px;padding:5px 9px">${esc(s.label)}</button>`).join('')}
        </div>
      </div>

      <div class="adeet-glass-card">
        <b>Run Universal Natural-Language Command</b>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:6px">
          <input id="univCmdInp" class="adeet-field" style="flex:1;min-width:220px;margin-top:0" placeholder="e.g. Check my GitHub repository and summarize recent commits">
          <button type="button" class="adeet-btn primary" id="btnUnivRunCmd">Execute Command</button>
        </div>
        <div id="univCmdOut" style="font-size:12.5px;margin-top:8px;white-space:pre-wrap"></div>
      </div>`;

    if (subSec === 'directory') {
      html += `
        <div class="adeet-glass-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px">
            <b>App Directory (Page ${appsRes.page} of ${appsRes.total_pages} · ${appsRes.total} apps)</b>
            <select id="univCatFilter" class="adeet-field" style="width:auto;margin-top:0;padding:5px 8px">
              <option value="all" ${curCat === 'all' ? 'selected' : ''}>All Categories</option>
              ${cats.map(c => `<option value="${esc(c.id)}" ${curCat === c.id ? 'selected' : ''}>${esc(c.label)}</option>`).join('')}
            </select>
          </div>
          <div class="adeet-grid-2">
            ${apps.map(a => `
              <div style="padding:10px;border:1px solid var(--glass-border,rgba(35,31,26,.12));border-radius:12px">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                  <b>${esc(a.app_name)}</b>
                  ${statusBadge(a.availability || a.connection_status)}
                </div>
                <div style="font-size:11.5px;color:var(--mute);margin:4px 0">${esc(a.category)} · Tier: ${esc(a.control_tier)} · Risk: ${esc(a.risk_level)}</div>
                <p style="font-size:12px;margin:4px 0">${esc(a.description)}</p>
                <div style="font-size:11px;color:var(--mute)"><b>Capabilities:</b> ${esc((a.supported_actions || []).join(', '))}</div>
                <div style="font-size:11px;color:var(--mute)"><b>Permissions:</b> ${esc(formatPerms(a))}</div>
                <div style="font-size:11px;color:var(--mute)"><b>Last verified:</b> ${esc(a.last_verified_at || 'Not run yet')}</div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
                  <button type="button" class="adeet-btn" data-utest="${esc(a.app_id)}">Test Connection</button>
                  <button type="button" class="adeet-btn" data-usch="${esc(a.app_id)}">Inspect Schema</button>
                </div>
              </div>`).join('')}
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-top:10px">
            <button type="button" class="adeet-btn" id="btnUnivPrev" ${appsRes.page <= 1 ? 'disabled' : ''}>Previous</button>
            <span style="font-size:12px;color:var(--mute)">Page ${appsRes.page} / ${appsRes.total_pages}</span>
            <button type="button" class="adeet-btn" id="btnUnivNext" ${appsRes.page >= appsRes.total_pages ? 'disabled' : ''}>Next</button>
          </div>
          <div id="univSchemaBox" style="font-size:12px;margin-top:8px;white-space:pre-wrap"></div>
        </div>`;
    } else if (subSec === 'connected' || subSec === 'connections') {
      const allConn = await apiJson(`/api/universal/apps?page=1&page_size=60&platform=${plat}`);
      const items = (allConn.apps || []).filter(a => subSec === 'connections' || a.availability === 'connected_authorized' || a.availability === 'installed_local');
      html += `
        <div class="adeet-glass-card">
          <b>${subSec === 'connected' ? 'Connected & Installed Apps' : 'Connection Manager'} (${items.length})</b>
          ${items.map(a => `
            <div style="padding:8px 0;border-bottom:1px solid var(--glass-border,rgba(35,31,26,.1));display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
              <div>
                <b>${esc(a.app_name)}</b> ${statusBadge(a.availability || a.connection_status)}
                <div style="font-size:11.5px;color:var(--mute)">Auth: ${esc(a.authentication_type)} · Perms: ${esc(formatPerms(a))} · Expiry: ${esc(a.token_expires_at || 'N/A')}</div>
              </div>
              <div style="display:flex;gap:5px;flex-wrap:wrap">
                <button type="button" class="adeet-btn" data-utest="${esc(a.app_id)}">Test</button>
                ${a.availability === 'connected_authorized' ? `<button type="button" class="adeet-btn danger" data-udisc="${esc(a.app_id)}">Disconnect</button>` : ''}
              </div>
            </div>`).join('') || '<p style="font-size:12.5px;color:var(--mute)">No authorized external accounts connected yet.</p>'}
        </div>`;
    } else if (subSec === 'search') {
      html += `
        <div class="adeet-glass-card">
          <b>Dynamic App Discovery (search_apps · Top 1-3 Relevant Integrations)</b>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
            <input id="univSearchInp" class="adeet-field" style="flex:1;margin-top:0" placeholder="Search apps or tasks (e.g. email, notion, vs code, playlist, lights)">
            <button type="button" class="adeet-btn primary" id="btnUnivSearch">Search</button>
          </div>
          <div id="univSearchOut" style="margin-top:10px"></div>
        </div>`;
    } else if (subSec === 'permissions') {
      const aprs = await apiJson('/api/automation/approvals');
      const items = aprs.approvals || [];
      html += `
        <div class="adeet-glass-card">
          <b>Permissions Center &amp; Risk Policy</b>
          <p style="font-size:12px;color:var(--mute);margin:6px 0">Low-risk reads/opens run directly; Medium/High writes require explicit confirmation. Payments, purchases, and bank/financial transfers are permanently blocked.</p>
          <div><b>Pending Approvals (${items.filter(x => x.status === 'pending').length})</b></div>
          ${items.slice(0, 10).map(a => `
            <div style="padding:8px 0;border-bottom:1px solid var(--glass-border,rgba(35,31,26,.1))">
              <b>${esc(a.title)}</b> ${statusBadge(a.status)}
              <div style="font-size:11.5px;color:var(--mute);margin:4px 0">${esc(JSON.stringify(a.preview || {}))}</div>
              ${a.status === 'pending' ? `<button type="button" class="adeet-btn primary" data-uapr-ok="${esc(a.id)}">Approve &amp; Execute</button> <button type="button" class="adeet-btn danger" data-uapr-no="${esc(a.id)}">Reject</button>` : ''}
            </div>`).join('') || '<p style="font-size:12px;color:var(--mute)">No pending approval prompts.</p>'}
        </div>`;
    } else if (subSec === 'history') {
      const hRes = await apiJson('/api/universal/history?limit=30');
      const hist = hRes.history || [];
      html += `
        <div class="adeet-glass-card">
          <b>Command History (${hist.length})</b>
          ${hist.map(h => `
            <div style="padding:7px 0;border-bottom:1px solid var(--glass-border,rgba(35,31,26,.1));font-size:12px">
              <b>${esc(h.app_id)}.${esc(h.action)}</b> [${esc(h.control_tier)}] · Risk: ${esc(h.risk_level)} · ${statusBadge(h.execution_status)} · Verified: ${h.verified ? 'Yes' : 'No'} · <span style="color:var(--mute)">${esc(h.created_at)}</span>
              ${h.error_info ? `<div style="color:#b8422f">${esc(h.error_info)}</div>` : ''}
            </div>`).join('') || '<p style="font-size:12.5px;color:var(--mute)">No Universal App Control commands recorded yet.</p>'}
        </div>`;
    } else if (subSec === 'builder' || subSec === 'monitor') {
      const wfRes = await apiJson('/api/universal/workflows');
      const wfs = wfRes.workflows || [];
      const runs = wfRes.runs || [];
      html += subSec === 'builder' ? `
        <div class="adeet-glass-card">
          <b>Universal Automation Builder</b>
          <input id="uwfName" class="adeet-field" placeholder="Workflow name (e.g. School email reminder prep)">
          <div class="adeet-grid-2">
            <select id="uwfTrig" class="adeet-field">
              <option value="schedule">Scheduled Workflow</option>
              <option value="event">Event-Triggered (e.g. Email Received)</option>
              <option value="device_state">Device-State Workflow</option>
              <option value="notification">Notification Workflow</option>
              <option value="social_prep">Social Content Prep Workflow</option>
              <option value="manual">Manual Workflow</option>
            </select>
            <input id="uwfTime" class="adeet-field" type="time" value="09:00">
          </div>
          <div class="adeet-grid-2">
            <input id="uwfApp" class="adeet-field" value="google_tasks" placeholder="Target app_id (e.g. google_tasks, smart_lights, instagram)">
            <input id="uwfAction" class="adeet-field" value="create_reminder" placeholder="Action (e.g. create_reminder, prepare_caption)">
          </div>
          <button type="button" class="adeet-btn primary" id="btnUwfCreate" style="margin-top:8px">Save Workflow</button>
          <div id="uwfMsg" style="font-size:12px;margin-top:6px"></div>
        </div>` : '';
      html += `
        <div class="adeet-glass-card">
          <b>Workflow Monitor (${wfs.length} Workflows · ${runs.length} Recent Runs)</b>
          ${wfs.map(w => `
            <div style="padding:8px 0;border-bottom:1px solid var(--glass-border,rgba(35,31,26,.1));display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
              <div>
                <b>${esc(w.name)}</b> ${statusBadge(w.enabled ? 'connected' : 'disconnected')}
                <div style="font-size:11.5px;color:var(--mute)">Trigger: ${esc((w.trigger && w.trigger.type) || 'manual')} · Last status: ${esc(w.last_status || 'Never run')}</div>
              </div>
              <div style="display:flex;gap:5px;flex-wrap:wrap">
                <button type="button" class="adeet-btn" data-uwf-test="${esc(w.id)}">Test</button>
                <button type="button" class="adeet-btn primary" data-uwf-run="${esc(w.id)}">Run</button>
                <button type="button" class="adeet-btn danger" data-uwf-del="${esc(w.id)}">Delete</button>
              </div>
            </div>`).join('') || '<p style="font-size:12px;color:var(--mute)">No universal workflows yet.</p>'}
        </div>`;
    } else if (subSec === 'diagnostics') {
      html += `
        <div class="adeet-glass-card">
          <b>Integration Diagnostics</b>
          <div style="font-size:12.5px;margin-top:6px;line-height:1.6">
            <div>Registered Apps: <b>${esc(summary.registered_count)}</b> / ${esc(summary.max_capacity || 250)}</div>
            <div>Lazy Schemas Cached in RAM: <b>${esc(diag.lazy_schema_cache_loaded != null ? diag.lazy_schema_cache_loaded : 0)}</b></div>
            <div>Background Scheduler Active: <b>${diag.scheduler_active ? 'Running' : 'On-demand / Serverless'}</b></div>
            <div>Pending Approvals: <b>${esc(diag.pending_approvals_count || 0)}</b></div>
          </div>
          <div style="margin-top:10px"><b>Recent Failures:</b></div>
          ${(diag.recent_failures || []).map(f => `<div style="font-size:12px;color:#b8422f">${esc(f.app_id)}.${esc(f.action)}: ${esc(f.error_info)}</div>`).join('') || '<p style="font-size:12px;color:var(--mute)">Zero recent failures.</p>'}
        </div>`;
    } else if (subSec === 'developer') {
      html += `
        <div class="adeet-glass-card">
          <b>Developer Integration Settings — Register Custom Connector</b>
          <div class="adeet-grid-2">
            <input id="devAppId" class="adeet-field" placeholder="app_id (e.g. linear_app)">
            <input id="devAppName" class="adeet-field" placeholder="Display Name (e.g. Linear)">
          </div>
          <div class="adeet-grid-2">
            <select id="devAppCat" class="adeet-field">
              ${cats.map(c => `<option value="${esc(c.id)}">${esc(c.label)}</option>`).join('')}
            </select>
            <input id="devAppUrl" class="adeet-field" placeholder="Endpoint / URL reference (https://...)">
          </div>
          <button type="button" class="adeet-btn primary" id="btnDevRegister" style="margin-top:8px">Register Integration</button>
          <div id="devRegMsg" style="font-size:12px;margin-top:6px"></div>
        </div>`;
    }

    body.innerHTML = html;

    body.querySelectorAll('[data-usec]').forEach(b => {
      b.onclick = () => { subSec = b.getAttribute('data-usec'); renderUniversalControlTab(body, apiJson); };
    });
    const runBtn = document.getElementById('btnUnivRunCmd');
    if (runBtn) {
      runBtn.onclick = async () => {
        const txt = (document.getElementById('univCmdInp')?.value || '').trim();
        const out = document.getElementById('univCmdOut');
        if (!txt) return;
        out.textContent = 'Understanding & discovering integration...';
        const r = await apiJson('/api/universal/execute', { method: 'POST', body: JSON.stringify({ text: txt, source: 'dashboard', platform: plat }) });
        out.textContent = r.reply || r.message || JSON.stringify(r, null, 2);
      };
    }
    const catSel = document.getElementById('univCatFilter');
    if (catSel) catSel.onchange = () => { curCat = catSel.value; curPage = 1; renderUniversalControlTab(body, apiJson); };
    const pBtn = document.getElementById('btnUnivPrev');
    if (pBtn) pBtn.onclick = () => { if (curPage > 1) { curPage--; renderUniversalControlTab(body, apiJson); } };
    const nBtn = document.getElementById('btnUnivNext');
    if (nBtn) nBtn.onclick = () => { if (curPage < appsRes.total_pages) { curPage++; renderUniversalControlTab(body, apiJson); } };
    body.querySelectorAll('[data-utest]').forEach(b => {
      b.onclick = async () => {
        const aid = b.getAttribute('data-utest');
        const r = await apiJson(`/api/universal/apps/${encodeURIComponent(aid)}/test`, { method: 'POST', body: JSON.stringify({ platform: plat }) });
        alert(`${aid}: ${(r.connection_test && (r.connection_test.availability || r.connection_test.connection_status)) || r.message || 'Checked'}`);
      };
    });
    body.querySelectorAll('[data-udisc]').forEach(b => {
      b.onclick = async () => {
        const aid = b.getAttribute('data-udisc');
        if (!confirm(`Disconnect ${aid}?`)) return;
        await apiJson(`/api/universal/apps/${encodeURIComponent(aid)}/disconnect`, { method: 'POST', body: '{}' });
        renderUniversalControlTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-usch]').forEach(b => {
      b.onclick = async () => {
        const aid = b.getAttribute('data-usch');
        const r = await apiJson(`/api/universal/apps/${encodeURIComponent(aid)}/schema`);
        const box = document.getElementById('univSchemaBox');
        if (box) box.textContent = JSON.stringify(r.schema || r, null, 2);
      };
    });
    const sBtn = document.getElementById('btnUnivSearch');
    if (sBtn) sBtn.onclick = async () => {
      const q = (document.getElementById('univSearchInp')?.value || '').trim();
      const out = document.getElementById('univSearchOut');
      const r = await apiJson(`/api/universal/search?q=${encodeURIComponent(q)}&limit=3&platform=${plat}`);
      out.innerHTML = (r.matches || []).map(m => `<div style="padding:8px 0;border-bottom:1px solid var(--glass-border,rgba(35,31,26,.1))"><b>${esc(m.app_name)}</b> ${statusBadge(m.availability || m.connection_status)} · <span style="font-size:11.5px;color:var(--mute)">Tier: ${esc(m.control_tier)} · Score: ${esc(m._match_score)}</span><div style="font-size:12px">${esc(m.description)}</div></div>`).join('') || '<span style="color:var(--mute)">No matches found.</span>';
    };
    body.querySelectorAll('[data-uapr-ok]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/automation/approvals/${b.getAttribute('data-uapr-ok')}/decide`, { method: 'POST', body: JSON.stringify({ approve: true }) });
        renderUniversalControlTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-uapr-no]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/automation/approvals/${b.getAttribute('data-uapr-no')}/decide`, { method: 'POST', body: JSON.stringify({ approve: false }) });
        renderUniversalControlTab(body, apiJson);
      };
    });
    const wfBtn = document.getElementById('btnUwfCreate');
    if (wfBtn) wfBtn.onclick = async () => {
      const r = await apiJson('/api/universal/workflows', {
        method: 'POST',
        body: JSON.stringify({
          name: document.getElementById('uwfName').value.trim(),
          trigger: { type: document.getElementById('uwfTrig').value },
          schedule: { time: document.getElementById('uwfTime').value || '09:00', frequency: 'daily' },
          actions: [{ app_id: document.getElementById('uwfApp').value.trim(), action: document.getElementById('uwfAction').value.trim(), args: { title: document.getElementById('uwfName').value.trim() } }],
        }),
      });
      document.getElementById('uwfMsg').textContent = r.status === 'success' ? 'Workflow saved.' : (r.message || r.status);
      renderUniversalControlTab(body, apiJson);
    };
    body.querySelectorAll('[data-uwf-test]').forEach(b => {
      b.onclick = async () => {
        const r = await apiJson(`/api/universal/workflows/${b.getAttribute('data-uwf-test')}/test`, { method: 'POST', body: '{}' });
        alert(`Dry-run: ${r.status}`);
      };
    });
    body.querySelectorAll('[data-uwf-run]').forEach(b => {
      b.onclick = async () => {
        const r = await apiJson(`/api/universal/workflows/${b.getAttribute('data-uwf-run')}/run`, { method: 'POST', body: '{}' });
        alert(`Execution: ${r.status}`);
        renderUniversalControlTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-uwf-del]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/universal/workflows/${b.getAttribute('data-uwf-del')}`, { method: 'DELETE' });
        renderUniversalControlTab(body, apiJson);
      };
    });
    const devBtn = document.getElementById('btnDevRegister');
    if (devBtn) devBtn.onclick = async () => {
      const r = await apiJson('/api/universal/apps/register', {
        method: 'POST',
        body: JSON.stringify({
          app_id: document.getElementById('devAppId').value.trim(),
          app_name: document.getElementById('devAppName').value.trim(),
          category: document.getElementById('devAppCat').value,
          endpoint_reference: document.getElementById('devAppUrl').value.trim(),
        }),
      });
      document.getElementById('devRegMsg').textContent = r.status === 'success' ? `Registered ${r.app.app_name}` : (r.message || r.status);
    };
  }

  window.AdeetUniversalControlUI = { renderUniversalControlTab };
})();
