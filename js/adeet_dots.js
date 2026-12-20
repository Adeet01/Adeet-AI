/* Adeet Dots + Computer Use + Control Bar Cross-Platform UI (Windows, Android & Website) */
(function () {
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function statusBadge(st) {
    const s = String(st || 'idle').toLowerCase();
    const cls = (s === 'running' || s === 'completed') ? 'ok' : (s === 'waiting_approval' || s === 'paused' || s === 'queued' ? 'warn' : (s === 'blocked' || s === 'failed' || s === 'stopped' ? 'bad' : ''));
    return `<span class="adeet-badge ${cls}">${esc(s.replace(/_/g, ' '))}</span>`;
  }

  let activeSubTab = 'my_dots';
  let selectedDotId = '';

  async function renderDotsDashboardTab(host, apiJson) {
    const snap = await apiJson('/api/dots');
    if (snap.status !== 'success') {
      host.innerHTML = `<div class="adeet-glass-card"><b>Adeet Dots</b><p style="color:var(--mute);font-size:13px">${esc(snap.message || 'Sign in to access your personal Adeet Dots agents.')}</p></div>`;
      return;
    }

    const dots = snap.dots || [];
    const templates = snap.templates || [];
    const tasks = snap.tasks || [];
    const rules = snap.rules || [];
    const notifs = snap.notifications || [];
    const logs = snap.logs || [];
    const privacy = snap.privacy || {};
    const worker = snap.worker || {};
    if (!selectedDotId && dots.length) selectedDotId = dots[0].id;
    if (selectedDotId && !dots.some(d => d.id === selectedDotId)) selectedDotId = dots.length ? dots[0].id : '';
    const selDot = dots.find(d => d.id === selectedDotId) || null;

    const subTabs = [
      { id: 'my_dots', label: `My Dots (${dots.length})` },
      { id: 'create', label: 'Create Dot' },
      { id: 'workspace', label: 'Agent Workspace & Goals' },
      { id: 'tasks', label: `Task Monitor (${tasks.length})` },
      { id: 'timeline', label: 'Activity & Notifications' },
      { id: 'memory', label: 'Agent Memory' },
      { id: 'rules', label: `Custom Rules (${rules.length})` },
      { id: 'settings', label: 'Agent Privacy & Setup' },
    ];

    const wStatus = worker.worker_running
      ? `<span class="adeet-badge ok">Worker Active</span>`
      : `<span class="adeet-badge warn">On-Demand Tick (Scheduled Cloud)</span>`;

    let html = `
      <div class="adeet-glass-card" style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <div>
          <b>Adeet Dots — Personal AI Agents</b> ${wStatus}
          <div style="font-size:12px;color:var(--mute)">Cloud Worker: ${worker.cloud_worker_active ? 'Active' : 'Stopped'} · Local Worker: ${worker.local_worker_active ? 'Active' : 'PC Only'} · Pending Approvals: ${(snap.pending_approvals || []).length}</div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          <button type="button" class="adeet-btn" id="btnDotsRunTick">Run Worker Tick</button>
          <button type="button" class="adeet-btn primary" id="btnDotsRefreshAll">Refresh</button>
        </div>
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px" id="adeetDotsSubNav">
        ${subTabs.map(t => `<button type="button" class="adeet-btn ${t.id === activeSubTab ? 'primary' : ''}" data-dsub="${t.id}">${esc(t.label)}</button>`).join('')}
      </div>
      <div id="adeetDotsSubBody"></div>`;
    host.innerHTML = html;

    host.querySelector('#btnDotsRefreshAll').onclick = () => renderDotsDashboardTab(host, apiJson);
    host.querySelector('#btnDotsRunTick').onclick = async () => {
      await apiJson('/api/dots/worker/tick', { method: 'POST', body: JSON.stringify({}) });
      renderDotsDashboardTab(host, apiJson);
    };
    host.querySelectorAll('[data-dsub]').forEach(b => {
      b.onclick = () => { activeSubTab = b.getAttribute('data-dsub'); renderDotsDashboardTab(host, apiJson); };
    });

    const sub = host.querySelector('#adeetDotsSubBody');
    if (activeSubTab === 'my_dots') {
      if (!dots.length) {
        sub.innerHTML = `<div class="adeet-glass-card"><b>No Dots Yet</b><p style="font-size:12.5px;color:var(--mute)">Create a personal agent (Coding Assistant, Project Manager, Research Assistant, Study Assistant, Social Media, Productivity, or Smart Home) in <b>Create Dot</b>.</p></div>`;
        return;
      }
      sub.innerHTML = `<div class="adeet-grid-2">${dots.map(d => `
        <div class="adeet-glass-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
            <div><span style="font-size:18px;margin-right:6px">${esc(d.avatar || '🤖')}</span><b>${esc(d.name)}</b></div>
            ${statusBadge(d.status)}
          </div>
          <div style="font-size:12px;color:var(--mute);margin:4px 0">${esc(d.role || '')} · Target: <b>${esc(d.execution_target)}</b> · Memory: <b>${esc(d.memory_scope)}</b></div>
          <div style="font-size:12px;margin:4px 0">${esc(d.instructions || '').slice(0, 140)}</div>
          ${d.progress_summary ? `<div style="font-size:11.5px;color:var(--mute);margin:4px 0">Progress: ${esc(d.progress_summary)}</div>` : ''}
          ${d.last_error ? `<div style="font-size:11.5px;color:#b8422f;margin:4px 0">${esc(d.last_error)}</div>` : ''}
          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
            <button type="button" class="adeet-btn primary" data-open-dot="${esc(d.id)}">Open Workspace</button>
            <button type="button" class="adeet-btn" data-dot-ctrl="pause" data-dot-id="${esc(d.id)}">Pause</button>
            <button type="button" class="adeet-btn" data-dot-ctrl="resume" data-dot-id="${esc(d.id)}">Resume</button>
            <button type="button" class="adeet-btn danger" data-dot-ctrl="stop" data-dot-id="${esc(d.id)}">Stop</button>
            <button type="button" class="adeet-btn danger" data-dot-del="${esc(d.id)}">Delete</button>
          </div>
        </div>`).join('')}</div>`;
      sub.querySelectorAll('[data-open-dot]').forEach(b => b.onclick = () => { selectedDotId = b.getAttribute('data-open-dot'); activeSubTab = 'workspace'; renderDotsDashboardTab(host, apiJson); });
      sub.querySelectorAll('[data-dot-ctrl]').forEach(b => b.onclick = async () => {
        await apiJson(`/api/dots/${encodeURIComponent(b.getAttribute('data-dot-id'))}/control`, { method: 'POST', body: JSON.stringify({ action: b.getAttribute('data-dot-ctrl') }) });
        renderDotsDashboardTab(host, apiJson);
      });
      sub.querySelectorAll('[data-dot-del]').forEach(b => b.onclick = async () => {
        await apiJson(`/api/dots/${encodeURIComponent(b.getAttribute('data-dot-del'))}`, { method: 'DELETE' });
        renderDotsDashboardTab(host, apiJson);
      });
      return;
    }

    if (activeSubTab === 'create') {
      sub.innerHTML = `
        <div class="adeet-glass-card">
          <b>Create a Personal Adeet Dot</b>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:8px;margin-top:8px">
            <div>
              <label style="font-size:12px">Template Preset</label>
              <select id="dotTpl" class="adeet-field">
                <option value="">Custom Dot</option>
                ${templates.map(t => `<option value="${esc(t.template_id)}">${esc(t.avatar)} ${esc(t.name)}</option>`).join('')}
              </select>
            </div>
            <div>
              <label style="font-size:12px">Dot Name</label>
              <input id="dotName" class="adeet-field" placeholder="e.g. Project Monitor Dot">
            </div>
            <div>
              <label style="font-size:12px">Execution Environment</label>
              <select id="dotExec" class="adeet-field">
                <option value="cloud">Cloud Worker (research, web, APIs, schedule)</option>
                <option value="hybrid">Hybrid (Cloud + Local PC when online)</option>
                <option value="local">Local Desktop Worker (PC files, screen, apps)</option>
              </select>
            </div>
            <div>
              <label style="font-size:12px">Memory Scope</label>
              <select id="dotMemScope" class="adeet-field">
                <option value="isolated">Isolated (Agent notes only)</option>
                <option value="project">Project + Semantic User Memory</option>
                <option value="shared_user">Shared User Memory (cross-provider)</option>
              </select>
            </div>
          </div>
          <input id="dotRole" class="adeet-field" placeholder="Role (e.g. Coding & Project Monitoring Agent)">
          <textarea id="dotInstr" class="adeet-field" rows="3" placeholder="Personality & instructions (what this Dot monitors, rules, tone)..."></textarea>
          <input id="dotApps" class="adeet-field" placeholder="Connected apps comma-separated (e.g. github, gmail, notion, youtube, home_assistant)">
          <label style="display:flex;align-items:center;gap:6px;margin-top:8px;font-size:12.5px">
            <input type="checkbox" id="dotAllowDesktop"> Allow Local Desktop Control (still requires Privacy Settings consent & Approvals)
          </label>
          <div style="margin-top:10px;display:flex;gap:8px;align-items:center">
            <button type="button" class="adeet-btn primary" id="btnCreateDotSubmit">Create Dot</button>
            <span id="dotCreateMsg" style="font-size:12px;color:var(--mute)"></span>
          </div>
        </div>`;
      sub.querySelector('#dotTpl').onchange = (e) => {
        const t = templates.find(x => x.template_id === e.target.value);
        if (!t) return;
        sub.querySelector('#dotName').value = t.name || '';
        sub.querySelector('#dotRole').value = t.role || '';
        sub.querySelector('#dotInstr').value = t.instructions || '';
        sub.querySelector('#dotExec').value = t.execution_target || 'cloud';
        sub.querySelector('#dotApps').value = (t.connected_apps || []).join(', ');
      };
      sub.querySelector('#btnCreateDotSubmit').onclick = async () => {
        const apps = sub.querySelector('#dotApps').value.split(',').map(x => x.trim().toLowerCase()).filter(Boolean);
        const r = await apiJson('/api/dots', {
          method: 'POST',
          body: JSON.stringify({
            template_id: sub.querySelector('#dotTpl').value,
            name: sub.querySelector('#dotName').value,
            role: sub.querySelector('#dotRole').value,
            instructions: sub.querySelector('#dotInstr').value,
            execution_target: sub.querySelector('#dotExec').value,
            memory_scope: sub.querySelector('#dotMemScope').value,
            connected_apps: apps,
            permissions: { allow_desktop: sub.querySelector('#dotAllowDesktop').checked },
          }),
        });
        if (r.status === 'success' && r.dot) {
          selectedDotId = r.dot.id;
          activeSubTab = 'workspace';
          renderDotsDashboardTab(host, apiJson);
        } else {
          sub.querySelector('#dotCreateMsg').textContent = r.message || 'Create failed.';
        }
      };
      return;
    }

    if (activeSubTab === 'workspace') {
      if (!selDot) {
        sub.innerHTML = `<div class="adeet-glass-card">Create or select a Dot first.</div>`;
        return;
      }
      const det = await apiJson(`/api/dots/${encodeURIComponent(selDot.id)}`);
      const d = det.dot || selDot;
      const dTasks = det.tasks || [];
      sub.innerHTML = `
        <div class="adeet-glass-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
            <div>
              <select id="wsDotSel" class="adeet-field" style="width:auto;margin-top:0">
                ${dots.map(x => `<option value="${esc(x.id)}" ${x.id === d.id ? 'selected' : ''}>${esc(x.avatar)} ${esc(x.name)}</option>`).join('')}
              </select>
              ${statusBadge(d.status)}
            </div>
            <div style="font-size:12px;color:var(--mute)">Apps: ${esc((d.connected_apps || []).join(', ') || 'None')}</div>
          </div>
          <div style="margin-top:10px">
            <b>Assign a Goal</b>
            <textarea id="wsGoalTxt" class="adeet-field" rows="2" placeholder="e.g. Monitor my Adeet AI project, identify problems, prepare fixes and tell me what needs attention."></textarea>
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px">
              <label style="font-size:12px"><input type="checkbox" id="wsAutoRun" checked> Run immediately</label>
              <label style="font-size:12px"><input type="checkbox" id="wsUseAi"> AI-assisted planner</label>
              <button type="button" class="adeet-btn primary" id="btnWsAssignGoal">Assign Goal & Plan</button>
              <span id="wsGoalMsg" style="font-size:12px;color:var(--mute)"></span>
            </div>
          </div>
        </div>
        <div class="adeet-glass-card">
          <b>Agent Instructions & Responsibilities</b>
          <textarea id="wsEditInstr" class="adeet-field" rows="2">${esc(d.instructions || '')}</textarea>
          <button type="button" class="adeet-btn" style="margin-top:8px" id="btnWsSaveInstr">Save Instructions</button>
        </div>
        ${dots.length > 1 ? `
        <div class="adeet-glass-card">
          <b>Delegate to Another Dot</b>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:6px">
            <select id="wsDelTarget" class="adeet-field" style="flex:1;margin-top:0">${dots.filter(x => x.id !== d.id).map(x => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('')}</select>
            <input id="wsDelObj" class="adeet-field" style="flex:2;margin-top:0" placeholder="Delegated objective">
            <button type="button" class="adeet-btn" id="btnWsDelegate">Delegate</button>
          </div>
        </div>` : ''}
        <div class="adeet-glass-card">
          <b>Recent Tasks for ${esc(d.name)}</b>
          ${dTasks.length ? dTasks.map(t => `
            <div style="border-top:1px solid var(--line,rgba(0,0,0,.1));padding:8px 0;margin-top:6px">
              <div style="display:flex;justify-content:space-between;gap:8px"><b>${esc(t.title)}</b> ${statusBadge(t.status)}</div>
              <div style="font-size:12px;color:var(--mute)">Step ${Number(t.current_step_index || 0)}/${(t.steps || []).length} · Progress: ${Number(t.progress_pct || 0)}% ${t.blocker ? '· ' + esc(t.blocker) : ''}</div>
              ${t.result_summary ? `<div style="font-size:12px;margin-top:4px">${esc(t.result_summary)}</div>` : ''}
            </div>`).join('') : '<p style="font-size:12px;color:var(--mute)">No goals assigned yet.</p>'}
        </div>`;
      sub.querySelector('#wsDotSel').onchange = (e) => { selectedDotId = e.target.value; renderDotsDashboardTab(host, apiJson); };
      sub.querySelector('#btnWsAssignGoal').onclick = async () => {
        const g = sub.querySelector('#wsGoalTxt').value.trim();
        if (!g) return;
        const r = await apiJson(`/api/dots/${encodeURIComponent(d.id)}/goals`, {
          method: 'POST',
          body: JSON.stringify({ goal: g, auto_run: sub.querySelector('#wsAutoRun').checked, use_ai_planner: sub.querySelector('#wsUseAi').checked }),
        });
        if (r.status === 'success') renderDotsDashboardTab(host, apiJson);
        else sub.querySelector('#wsGoalMsg').textContent = r.message || 'Failed';
      };
      sub.querySelector('#btnWsSaveInstr').onclick = async () => {
        await apiJson(`/api/dots/${encodeURIComponent(d.id)}`, { method: 'PATCH', body: JSON.stringify({ instructions: sub.querySelector('#wsEditInstr').value }) });
        renderDotsDashboardTab(host, apiJson);
      };
      const delBtn = sub.querySelector('#btnWsDelegate');
      if (delBtn) delBtn.onclick = async () => {
        await apiJson('/api/dots/delegate', { method: 'POST', body: JSON.stringify({ from_dot_id: d.id, to_dot_id: sub.querySelector('#wsDelTarget').value, objective: sub.querySelector('#wsDelObj').value }) });
        renderDotsDashboardTab(host, apiJson);
      };
      return;
    }

    if (activeSubTab === 'tasks') {
      sub.innerHTML = `<div class="adeet-glass-card"><b>Active, Waiting & Completed Tasks</b>
        ${tasks.length ? tasks.map(t => `
          <div style="border-top:1px solid var(--line,rgba(0,0,0,.1));padding:8px 0;margin-top:6px">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
              <div><b>${esc(t.title)}</b> <span style="font-size:11.5px;color:var(--mute)">(${esc(t.execution_target)})</span></div>
              <div>${statusBadge(t.status)} <span style="font-size:11.5px">${Number(t.progress_pct || 0)}%</span></div>
            </div>
            ${t.blocker ? `<div style="font-size:12px;color:#b8422f;margin:4px 0">${esc(t.blocker)}</div>` : ''}
            ${t.result_summary ? `<div style="font-size:12px;color:var(--mute);margin:4px 0">${esc(t.result_summary)}</div>` : ''}
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
              <button type="button" class="adeet-btn" data-tctrl="run_now" data-tid="${esc(t.id)}">Run Now</button>
              <button type="button" class="adeet-btn" data-tctrl="pause" data-tid="${esc(t.id)}">Pause</button>
              <button type="button" class="adeet-btn" data-tctrl="resume" data-tid="${esc(t.id)}">Resume</button>
              <button type="button" class="adeet-btn danger" data-tctrl="cancel" data-tid="${esc(t.id)}">Cancel</button>
            </div>
          </div>`).join('') : '<p style="font-size:12.5px;color:var(--mute)">No tasks in queue.</p>'}
      </div>`;
      sub.querySelectorAll('[data-tctrl]').forEach(b => b.onclick = async () => {
        await apiJson(`/api/dots/tasks/${encodeURIComponent(b.getAttribute('data-tid'))}/control`, { method: 'POST', body: JSON.stringify({ action: b.getAttribute('data-tctrl') }) });
        renderDotsDashboardTab(host, apiJson);
      });
      return;
    }

    if (activeSubTab === 'timeline') {
      sub.innerHTML = `
        <div class="adeet-grid-2">
          <div class="adeet-glass-card">
            <b>Notifications</b>
            ${notifs.length ? notifs.map(n => `<div style="padding:6px 0;border-bottom:1px solid var(--line,rgba(0,0,0,.08))"><b>${esc(n.title)}</b><div style="font-size:12px;color:var(--mute)">${esc(n.body)}</div></div>`).join('') : '<p style="font-size:12px;color:var(--mute)">No notifications yet.</p>'}
          </div>
          <div class="adeet-glass-card">
            <b>Execution Timeline & Audit Logs</b>
            ${logs.length ? logs.slice(0, 25).map(l => `<div style="padding:5px 0;border-bottom:1px solid var(--line,rgba(0,0,0,.08));font-size:12px"><span class="adeet-badge">${esc(l.worker_type)}</span> ${esc(l.message)}</div>`).join('') : '<p style="font-size:12px;color:var(--mute)">No activity recorded yet.</p>'}
          </div>
        </div>`;
      return;
    }

    if (activeSubTab === 'memory') {
      if (!selDot) { sub.innerHTML = `<div class="adeet-glass-card">Select a Dot first.</div>`; return; }
      const mres = await apiJson(`/api/dots/${encodeURIComponent(selDot.id)}/memory`);
      const mem = mres.memory || {};
      const notes = mem.agent_notes || [];
      sub.innerHTML = `
        <div class="adeet-glass-card">
          <b>Agent Memory — ${esc(selDot.name)}</b>
          <div style="font-size:12px;color:var(--mute);margin:4px 0">Persistent retrieval memory isolated per user & Dot across all AI providers (no model-weight training). Sensitive secrets/OTPs are automatically blocked.</div>
          <div style="display:flex;gap:8px;margin-top:8px">
            <input id="dotMemInput" class="adeet-field" style="flex:1;margin-top:0" placeholder="Add preference, project context, or instruction note">
            <button type="button" class="adeet-btn primary" id="btnDotMemAdd">Save Note</button>
          </div>
          <div id="dotMemMsg" style="font-size:12px;color:#b8422f;margin-top:4px"></div>
          <div style="margin-top:10px">
            ${notes.length ? notes.map(n => `
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid var(--line,rgba(0,0,0,.08))">
                <div><span class="adeet-badge">${esc(n.category)}</span> <span style="font-size:12.5px">${esc(n.content)}</span></div>
                <button type="button" class="adeet-btn danger" data-mem-del="${esc(n.id)}">Delete</button>
              </div>`).join('') : '<p style="font-size:12px;color:var(--mute)">No saved Dot memory entries yet.</p>'}
          </div>
        </div>`;
      sub.querySelector('#btnDotMemAdd').onclick = async () => {
        const res = await apiJson(`/api/dots/${encodeURIComponent(selDot.id)}/memory`, { method: 'POST', body: JSON.stringify({ content: sub.querySelector('#dotMemInput').value }) });
        if (res.status === 'success') renderDotsDashboardTab(host, apiJson);
        else sub.querySelector('#dotMemMsg').textContent = res.message || 'Rejected';
      };
      sub.querySelectorAll('[data-mem-del]').forEach(b => b.onclick = async () => {
        await apiJson(`/api/dots/${encodeURIComponent(selDot.id)}/memory/${encodeURIComponent(b.getAttribute('data-mem-del'))}`, { method: 'DELETE' });
        renderDotsDashboardTab(host, apiJson);
      });
      return;
    }

    if (activeSubTab === 'rules') {
      sub.innerHTML = `
        <div class="adeet-glass-card">
          <b>Create Agent Automation Rule</b>
          <input id="dRuleName" class="adeet-field" placeholder="e.g. Every morning summarize enabled project notifications">
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:6px">
            <select id="dRuleTrig" class="adeet-field" style="flex:1;margin-top:0">
              <option value="event">Event Triggered</option>
              <option value="schedule">Scheduled</option>
              <option value="condition">Conditional</option>
              <option value="manual">Manual</option>
            </select>
            <input id="dRuleEvt" class="adeet-field" style="flex:1;margin-top:0" placeholder="Event name (e.g. task_completed, service_error)">
            <button type="button" class="adeet-btn primary" id="btnDRuleAdd">Create Rule</button>
          </div>
        </div>
        <div class="adeet-glass-card">
          <b>Configured Rules</b>
          ${rules.length ? rules.map(r => `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid var(--line,rgba(0,0,0,.08))">
              <div><b>${esc(r.name)}</b> <span class="adeet-badge">${esc(r.trigger_type)}</span></div>
              <button type="button" class="adeet-btn danger" data-rdel="${esc(r.id)}">Delete</button>
            </div>`).join('') : '<p style="font-size:12px;color:var(--mute)">No Dot rules yet.</p>'}
        </div>`;
      sub.querySelector('#btnDRuleAdd').onclick = async () => {
        await apiJson('/api/dots/rules', {
          method: 'POST',
          body: JSON.stringify({
            name: sub.querySelector('#dRuleName').value,
            dot_id: selectedDotId || '',
            trigger_type: sub.querySelector('#dRuleTrig').value,
            trigger_config: { event: sub.querySelector('#dRuleEvt').value.trim() },
          }),
        });
        renderDotsDashboardTab(host, apiJson);
      };
      sub.querySelectorAll('[data-rdel]').forEach(b => b.onclick = async () => {
        await apiJson(`/api/dots/rules/${encodeURIComponent(b.getAttribute('data-rdel'))}`, { method: 'DELETE' });
        renderDotsDashboardTab(host, apiJson);
      });
      return;
    }

    if (activeSubTab === 'settings') {
      sub.innerHTML = `
        <div class="adeet-glass-card">
          <b>First-Run Agent & Privacy Setup</b>
          <p style="font-size:12px;color:var(--mute)">Privacy-preserving defaults are active. Screen capture and desktop control remain off until you explicitly enable them.</p>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:8px">
            <label><input type="checkbox" id="pDesk" ${privacy.desktop_control_enabled ? 'checked' : ''}> Enable Desktop Control</label>
            <label><input type="checkbox" id="pShowCursor" ${privacy.show_ai_cursor !== false ? 'checked' : ''}> Show AI cursor</label>
            <label><input type="checkbox" id="pScreen" ${privacy.screen_capture_enabled ? 'checked' : ''}> Enable On-Demand Screen Capture</label>
            <label><input type="checkbox" id="pVoice" ${privacy.voice_access_enabled ? 'checked' : ''}> Enable Voice Computer Control</label>
            <label><input type="checkbox" id="pLocalStt" ${privacy.local_stt_only !== false ? 'checked' : ''}> Keep Speech-to-Text Local</label>
            <label><input type="checkbox" id="pShareUi" ${privacy.share_ui_tree_to_cloud ? 'checked' : ''}> Allow Cloud Vision/UI Context</label>
            <label><input type="checkbox" id="pBg" ${privacy.background_agents_enabled !== false ? 'checked' : ''}> Background Agent Worker</label>
            <label><input type="checkbox" id="pNotif" ${privacy.notifications_enabled !== false ? 'checked' : ''}> Agent Notifications</label>
            <label><input type="checkbox" id="pStartup" ${privacy.startup_launch_enabled ? 'checked' : ''}> Launch at Startup</label>
          </div>
          <div style="margin-top:8px;display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            <label style="font-size:12px">Floating Bar Shortcut:</label>
            <input id="pShortcut" class="adeet-field" style="width:160px;margin-top:0" value="${esc(privacy.floating_shortcut || 'Ctrl+Space')}">
            <button type="button" class="adeet-btn primary" id="btnSaveDotsPrivacy">Save Privacy & Setup</button>
            <span id="pSavedMsg" style="font-size:12px;color:var(--mute)"></span>
          </div>
        </div>`;
      sub.querySelector('#btnSaveDotsPrivacy').onclick = async () => {
        const res = await apiJson('/api/dots/privacy', {
          method: 'PUT',
          body: JSON.stringify({
            desktop_control_enabled: sub.querySelector('#pDesk').checked,
            show_ai_cursor: sub.querySelector('#pShowCursor').checked,
            screen_capture_enabled: sub.querySelector('#pScreen').checked,
            voice_access_enabled: sub.querySelector('#pVoice').checked,
            local_stt_only: sub.querySelector('#pLocalStt').checked,
            share_ui_tree_to_cloud: sub.querySelector('#pShareUi').checked,
            background_agents_enabled: sub.querySelector('#pBg').checked,
            notifications_enabled: sub.querySelector('#pNotif').checked,
            startup_launch_enabled: sub.querySelector('#pStartup').checked,
            floating_shortcut: sub.querySelector('#pShortcut').value.trim() || 'Ctrl+Space',
            first_run_completed: true,
          }),
        });
        sub.querySelector('#pSavedMsg').textContent = res.status === 'success' ? 'Saved.' : (res.message || 'Error');
      };
    }
  }

  async function renderComputerUseTab(host, apiJson) {
    const st = await apiJson('/api/computer-use/status');
    const ind = st.indicator || {};
    const cb = st.control_bar || {};
    const isAndroid = !!(window.AdeetNative && window.AdeetNative.isAndroidDevice && window.AdeetNative.isAndroidDevice());
    let phoneStatus = {};
    if (isAndroid && window.AdeetNative.getPhoneAgentStatusJson) {
      try { phoneStatus = JSON.parse(window.AdeetNative.getPhoneAgentStatusJson() || '{}'); } catch (e) {}
    }

    host.innerHTML = `
      <div class="adeet-glass-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <div>
            <b>Adeet Computer Use &amp; Floating Control Bar</b>
            <span class="adeet-badge ${ind.desktop_control_enabled ? 'ok' : 'warn'}">${ind.desktop_control_enabled ? 'Desktop Control Ready' : 'Desktop Control Off / Local Worker Required'}</span>
            ${!isAndroid ? `<span class="adeet-badge ${cb.registered ? 'ok' : 'warn'}">${cb.registered ? ('Hotkey: ' + esc(cb.active_shortcut || cb.requested_shortcut || 'Ctrl+Space')) : 'Hotkey Offline — Use Button'}</span>` : ''}
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            ${!isAndroid ? `<button type="button" class="adeet-btn primary" id="btnCuLaunchBar">Toggle Floating Bar (${esc(cb.active_shortcut || 'Ctrl+Space')})</button>` : ''}
            <button type="button" class="adeet-btn danger" id="btnCuStopAll">Emergency Stop</button>
          </div>
        </div>
        ${!isAndroid && cb.error ? `<div style="font-size:11.5px;color:#b8422f;margin-top:4px">${esc(cb.error)}</div>` : ''}
        <div style="font-size:12px;color:var(--mute);margin-top:6px">${esc(ind.privacy_disclosure || st.message || 'Local UI Automation & OCR run locally before any cloud call.')}</div>
      </div>

      ${!isAndroid ? `
      <div class="adeet-glass-card">
        <b>Screen Understanding &amp; Command Runner</b>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          <input id="cuCmdInput" class="adeet-field" style="flex:1;margin-top:0" placeholder="Try: 'open chrome', 'show numbers', 'find the search button', 'click 2', 'scroll down'">
          <button type="button" class="adeet-btn primary" id="btnCuRunCmd">Execute</button>
          <button type="button" class="adeet-btn" id="btnCuNumbers">Show Numbers</button>
          <button type="button" class="adeet-btn" id="btnCuInspect">Inspect Screen (UIA + OCR)</button>
        </div>
        <pre id="cuOut" style="white-space:pre-wrap;font-size:12px;margin-top:10px;background:rgba(0,0,0,.06);padding:10px;border-radius:10px;max-height:280px;overflow:auto">Ready.</pre>
      </div>` : `
      <div class="adeet-glass-card">
        <b>Android Phone Agent &amp; Accessibility Setup</b>
        <p style="font-size:12px;color:var(--mute)">${esc(phoneStatus.accessibilityDisclosure || '')}</p>
        <div style="display:flex;gap:6px;flex-wrap:wrap;margin:8px 0">
          <span class="adeet-badge ${phoneStatus.accessibilityEnabled ? 'ok' : 'warn'}">Accessibility: ${phoneStatus.accessibilityEnabled ? 'Enabled' : 'Optional / Off'}</span>
          <span class="adeet-badge ${phoneStatus.audioPermissionGranted ? 'ok' : 'warn'}">Mic: ${phoneStatus.audioPermissionGranted ? 'Granted' : 'Needed'}</span>
          <span class="adeet-badge ${phoneStatus.overlayGranted ? 'ok' : 'warn'}">Overlay: ${phoneStatus.overlayGranted ? 'Granted' : 'Optional'}</span>
          <span class="adeet-badge ${phoneStatus.activeControlIndicator ? 'ok' : ''}">Indicator: ${phoneStatus.activeControlIndicator ? 'Active' : 'Idle'}</span>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          <button type="button" class="adeet-btn" id="btnAndAcc">Enable Accessibility (System Settings)</button>
          <button type="button" class="adeet-btn" id="btnAndMic">Request Mic</button>
          <button type="button" class="adeet-btn" id="btnAndNotif">Notification Access</button>
        </div>
        <div style="font-size:11.5px;color:var(--mute);margin-top:6px">${esc(phoneStatus.limitationsNote || '')}</div>
      </div>
      <div class="adeet-glass-card">
        <b>Pair with Adeet AI Desktop PC</b>
        <div style="font-size:12px;color:var(--mute);margin:4px 0">Status: ${phoneStatus.pairedDesktopConfigured ? esc(phoneStatus.pairedDesktopLabel + ' (' + phoneStatus.pairedDesktopUrl + ')') : 'Not Paired'}</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:6px">
          <input id="andPairUrl" class="adeet-field" style="flex:2;margin-top:0" placeholder="http://192.168.x.x:5000" value="${esc(phoneStatus.pairedDesktopUrl || '')}">
          <input id="andPairLabel" class="adeet-field" style="flex:1;margin-top:0" placeholder="Laptop Name" value="${esc(phoneStatus.pairedDesktopLabel || 'My Laptop')}">
          <button type="button" class="adeet-btn primary" id="btnAndSavePair">Save PC Link</button>
        </div>
      </div>`}
    `;

    const stopBtn = host.querySelector('#btnCuStopAll');
    if (stopBtn) stopBtn.onclick = async () => {
      if (isAndroid && window.AdeetNative.triggerEmergencyStopAll) window.AdeetNative.triggerEmergencyStopAll();
      else await apiJson('/api/computer-use/stop', { method: 'POST', body: JSON.stringify({}) });
      renderComputerUseTab(host, apiJson);
    };

    if (!isAndroid) {
      const barBtn = host.querySelector('#btnCuLaunchBar');
      if (barBtn) barBtn.onclick = () => apiJson('/api/ui/control-bar', { method: 'POST', body: JSON.stringify({ action: 'toggle' }) });
      const outEl = host.querySelector('#cuOut');
      host.querySelector('#btnCuRunCmd').onclick = async () => {
        const res = await apiJson('/api/computer-use/command', { method: 'POST', body: JSON.stringify({ command: host.querySelector('#cuCmdInput').value }) });
        outEl.textContent = JSON.stringify(res, null, 2);
      };
      host.querySelector('#btnCuNumbers').onclick = async () => {
        const res = await apiJson('/api/computer-use/numbers', { method: 'POST', body: JSON.stringify({ action: 'show' }) });
        outEl.textContent = JSON.stringify(res, null, 2);
      };
      host.querySelector('#btnCuInspect').onclick = async () => {
        const res = await apiJson('/api/computer-use/inspect', { method: 'POST', body: JSON.stringify({ include_screenshot: true, run_ocr: true }) });
        outEl.textContent = JSON.stringify(res, null, 2);
      };
    } else {
      host.querySelector('#btnAndAcc').onclick = () => window.AdeetNative.requestPermissionByKey('accessibility');
      host.querySelector('#btnAndMic').onclick = () => window.AdeetNative.requestPermissionByKey('microphone');
      host.querySelector('#btnAndNotif').onclick = () => window.AdeetNative.requestPermissionByKey('notification_access');
      host.querySelector('#btnAndSavePair').onclick = () => {
        const u = host.querySelector('#andPairUrl').value.trim();
        const l = host.querySelector('#andPairLabel').value.trim() || 'My Laptop';
        window.AdeetNative.savePairedDesktopJson(u ? JSON.stringify({ base_url: u, device_name: l }) : '');
        renderComputerUseTab(host, apiJson);
      };
    }
  }

  window.AdeetDotsUI = {
    renderDotsDashboardTab,
    renderComputerUseTab,
  };
})();
