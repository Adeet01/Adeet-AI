/* Adeet AI — Advanced Capabilities UI Module (Instagram Studio, Smart Home & Device Manager,
 * Automation Center, Approval Center). Shared seamlessly by Windows Desktop, Android, and Website.
 * Consumes ONLY real backend responses — never fabricates device states or Instagram analytics.
 */
(function () {
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  let igSubSection = 'accounts';
  let igRoleMode = 'brand';
  let lastGenerated = null;

  function statusBadge(status) {
    const s = String(status || 'unknown').toLowerCase();
    const map = {
      published: 'ok',
      connected: 'ok',
      success: 'ok',
      approved: 'ok',
      on: 'ok',
      scheduled: 'warn',
      awaiting_approval: 'warn',
      pending: 'warn',
      drafted: '',
      off: '',
      failed: 'bad',
      unsupported: 'bad',
      unavailable: 'bad',
      rejected: 'bad',
      error: 'bad',
    };
    return `<span class="adeet-badge ${map[s] || ''}">${esc(s.toUpperCase())}</span>`;
  }

  function isBlockingLoadError(res) {
    if (!res || res.status === 'success') return false;
    return res.httpStatus === 401
      || res.error_code === 'AUTH_REQUIRED'
      || res.error_code === 'BACKEND_ROUTE_NOT_DEPLOYED';
  }

  function renderAuthOrErrorCard(body, title, res, retryFn) {
    const isAuth = res && (res.httpStatus === 401 || res.error_code === 'AUTH_REQUIRED');
    const msg = (res && res.message) || (isAuth ? 'Sign in to Adeet AI (valid Bearer session required).' : 'Service temporarily unavailable.');
    body.innerHTML = `
      <div class="adeet-glass-card">
        <b>${esc(title)}</b>
        <p style="font-size:12.5px;color:var(--mute);margin:8px 0">${esc(msg)}</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          ${isAuth ? '<button type="button" class="adeet-btn primary" id="btnAdvSignInRefresh">Sign In / Refresh Session</button>' : ''}
          <button type="button" class="adeet-btn" id="btnAdvRetryLoad">Retry</button>
        </div>
      </div>`;
    const authBtn = document.getElementById('btnAdvSignInRefresh');
    if (authBtn) {
      authBtn.onclick = () => {
        const closeBtn = document.getElementById('btnCloseAdeetSuite');
        if (closeBtn) closeBtn.click();
        else {
          const bd = document.getElementById('adeetSuiteBackdrop');
          if (bd) bd.classList.remove('open');
        }
        if (typeof window.openAuthScreen === 'function') {
          window.openAuthScreen('signin', 'Sign in once to refresh your Adeet AI session.', true);
        } else if (typeof window.AdeetSuiteOpenTab === 'function') {
          window.AdeetSuiteOpenTab('social');
        }
      };
    }
    const retryBtn = document.getElementById('btnAdvRetryLoad');
    if (retryBtn && typeof retryFn === 'function') {
      retryBtn.onclick = () => retryFn();
    }
  }

  async function renderInstagramStudioTab(body, apiJson) {
    const over = await apiJson('/api/studio/instagram/overview');
    if (over.status !== 'success') {
      renderAuthOrErrorCard(body, 'Instagram Studio Unavailable', over, () => renderInstagramStudioTab(body, apiJson));
      return;
    }

    const myIg = over.my_instagram || { connected: false, accounts: [], capabilities: {} };
    const brandIg = over.brand_instagram || { connected: false, accounts: [], capabilities: {} };
    const calendar = Array.isArray(over.calendar) ? over.calendar : [];
    const pendingApr = Array.isArray(over.pending_approvals) ? over.pending_approvals : [];

    const sections = [
      { id: 'accounts', label: '1. Connected Accounts' },
      { id: 'generator', label: '2. Content Generator' },
      { id: 'image', label: '3. Image Studio' },
      { id: 'video', label: '4. Video Studio' },
      { id: 'reels', label: '5. Reels Studio' },
      { id: 'caption', label: '6. Caption Generator' },
      { id: 'hashtags', label: '7. Hashtag Generator' },
      { id: 'calendar', label: '8. Content Calendar' },
      { id: 'queue', label: '9. Publishing Queue' },
      { id: 'approvals', label: `10. Approval Center (${pendingApr.length})` },
      { id: 'analytics', label: '11. Analytics' },
      { id: 'history', label: '12. Publishing History' },
    ];

    const activeCaps = igRoleMode === 'personal' ? (myIg.capabilities || {}) : (brandIg.capabilities || {});
    let html = `
      <div class="adeet-glass-card" style="margin-bottom:10px">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <div>
            <b>Instagram AI Manager &amp; Studio</b>
            <div style="font-size:12px;color:var(--mute)">Strict separation: <b>My Instagram (Personal)</b> vs <b>Adeet AI Instagram (Brand Professional)</b>. Human approval required before any publish.</div>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            <button type="button" class="adeet-btn ${igRoleMode === 'personal' ? 'primary' : ''}" id="btnIgRolePers">My Instagram (Personal)</button>
            <button type="button" class="adeet-btn ${igRoleMode === 'brand' ? 'primary' : ''}" id="btnIgRoleBrand">Adeet AI Instagram (Brand)</button>
          </div>
        </div>
        ${activeCaps.requires_professional_notice ? `<div style="margin-top:8px;padding:8px 10px;border-radius:10px;background:rgba(212,112,77,0.12);font-size:12px">${esc(activeCaps.requires_professional_notice)}</div>` : ''}
        <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:10px">
          ${sections.map(s => `<button type="button" class="adeet-tab-btn ${igSubSection === s.id ? 'active' : ''}" data-ig-sec="${s.id}" style="font-size:11.5px;padding:5px 9px">${esc(s.label)}</button>`).join('')}
        </div>
      </div>`;

    if (igSubSection === 'accounts') {
      html += `
        <div class="adeet-grid-2">
          <div class="adeet-glass-card">
            <div style="display:flex;justify-content:space-between;align-items:center"><b>A. My Instagram (Personal)</b>${statusBadge(myIg.connected ? 'connected' : 'disconnected')}</div>
            <p style="font-size:12px;color:var(--mute);margin:6px 0">Connect via Official Meta Authorization (where supported). Personal accounts allow caption/hashtag prep, Reel drafting, and comment reply drafts — direct publishing &amp; Insights are restricted by Meta.</p>
            <div style="font-size:11.5px;margin:6px 0"><b>Supported:</b> ${esc((myIg.capabilities.supported || []).join(', '))}</div>
            <div style="font-size:11.5px;color:#b8422f;margin-bottom:8px"><b>Unsupported (Personal):</b> ${esc((myIg.capabilities.unsupported || []).join(', ') || 'None')}</div>
            ${(myIg.accounts || []).map(a => `<div class="adeet-acct-row"><span class="adeet-acct-label">${esc(a.account_label)}</span><button type="button" class="adeet-btn danger" data-ig-disc="${esc(a.id)}">Disconnect</button></div>`).join('')}
            <button type="button" class="adeet-btn primary" id="btnConnIgPersonal" style="margin-top:8px">Connect My Instagram</button>
          </div>
          <div class="adeet-glass-card">
            <div style="display:flex;justify-content:space-between;align-items:center"><b>B. Adeet AI Instagram (Brand)</b>${statusBadge(brandIg.connected ? 'connected' : 'disconnected')}</div>
            <p style="font-size:12px;color:var(--mute);margin:6px 0">Brand Professional (Business/Creator) account linked to Facebook Page. Supports AI workflow, calendar scheduling, Insights, comments, and approval-gated Meta Graph publishing.</p>
            <div style="font-size:11.5px;margin:6px 0"><b>Supported:</b> ${esc((brandIg.capabilities.supported || []).join(', '))}</div>
            ${(brandIg.accounts || []).map(a => `<div class="adeet-acct-row"><span class="adeet-acct-label">${esc(a.account_label)}</span><button type="button" class="adeet-btn danger" data-ig-disc="${esc(a.id)}">Disconnect</button></div>`).join('')}
            <button type="button" class="adeet-btn primary" id="btnConnIgBrand" style="margin-top:8px">Connect Brand Instagram (Meta Graph)</button>
          </div>
        </div>
        <div id="igAuthNote" style="font-size:12px;color:var(--mute);margin-top:8px"></div>`;
    } else if (['generator', 'image', 'video', 'reels', 'caption', 'hashtags'].includes(igSubSection)) {
      const defKind = igSubSection === 'image' ? 'PHOTO' : (igSubSection === 'caption' ? 'POST' : (igSubSection === 'hashtags' ? 'POST' : 'REELS'));
      html += `
        <div class="adeet-glass-card">
          <b>${esc(sections.find(s => s.id === igSubSection).label)} (${igRoleMode === 'personal' ? 'My Instagram Personal Prep' : 'Adeet AI Brand'})</b>
          <input id="igGenTopic" class="adeet-field" placeholder="Topic / campaign idea (e.g. Launching Adeet AI Smart Home Voice Control)">
          <div class="adeet-grid-2">
            <select id="igGenKind" class="adeet-field">
              <option value="REELS" ${defKind === 'REELS' ? 'selected' : ''}>Reel / Vertical Video</option>
              <option value="PHOTO" ${defKind === 'PHOTO' ? 'selected' : ''}>Image Post</option>
              <option value="CAROUSEL">Carousel Post</option>
              <option value="VIDEO">Video Post</option>
              <option value="POST" ${defKind === 'POST' ? 'selected' : ''}>Caption / Hashtags Only</option>
            </select>
            <input id="igGenTone" class="adeet-field" value="modern, clear, authentic" placeholder="Tone & style">
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
            <button type="button" class="adeet-btn primary" id="btnIgGenerate">Generate with AI Provider</button>
            ${igSubSection === 'video' || igSubSection === 'reels' ? `<button type="button" class="adeet-btn" id="btnOpenVidStudio">Open Video Editor Tab</button>` : ''}
          </div>
          <div id="igGenOut" style="margin-top:10px"></div>
        </div>
        <div class="adeet-glass-card">
          <b>Save Post / Reel Draft or Schedule (${igRoleMode === 'personal' ? 'Draft Only — Personal' : 'Brand Queue & Calendar'})</b>
          <input id="igDraftTitle" class="adeet-field" value="${esc((lastGenerated && lastGenerated.hook) || '')}" placeholder="Post or Reel title">
          <textarea id="igDraftCap" class="adeet-field" rows="3" placeholder="Caption">${esc((lastGenerated && lastGenerated.caption) || '')}</textarea>
          <div class="adeet-grid-2">
            <input id="igDraftTags" class="adeet-field" value="${esc(lastGenerated && Array.isArray(lastGenerated.hashtags) ? lastGenerated.hashtags.join(', ') : '')}" placeholder="Hashtags comma-separated">
            <input id="igDraftUrl" class="adeet-field" placeholder="Public HTTPS image/video URL (required by Meta Graph API)">
            <input id="igDraftDate" class="adeet-field" type="date">
            <input id="igDraftSched" class="adeet-field" type="datetime-local">
          </div>
          <button type="button" class="adeet-btn primary" id="btnIgSaveCalendar" style="margin-top:8px">Save to Content Calendar</button>
          <div id="igSaveMsg" style="font-size:12px;margin-top:6px"></div>
        </div>`;
    } else if (['calendar', 'queue', 'history'].includes(igSubSection)) {
      const filtered = igSubSection === 'queue'
        ? calendar.filter(c => ['drafted', 'awaiting_approval', 'scheduled', 'failed', 'unsupported'].includes(c.publish_status))
        : (igSubSection === 'history' ? calendar.filter(c => ['published', 'failed', 'unsupported'].includes(c.publish_status)) : calendar);
      html += `
        <div class="adeet-glass-card">
          <b>${esc(sections.find(s => s.id === igSubSection).label)}</b>
          ${filtered.map(c => `
            <div style="padding:10px 0;border-bottom:1px solid var(--glass-border)">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                <div><b>${esc(c.title)}</b> <span class="adeet-badge">${esc(c.account_role)} · ${esc(c.content_kind)}</span> ${statusBadge(c.publish_status)}</div>
                <span style="font-size:11.5px;color:var(--mute)">${esc(c.scheduled_for || c.calendar_date || c.created_at || '')}</span>
              </div>
              <div style="font-size:12.5px;margin:4px 0;white-space:pre-wrap">${esc((c.caption || '').slice(0, 260))}</div>
              ${c.error_message ? `<div style="font-size:12px;color:#b8422f">${esc(c.error_message)}</div>` : ''}
              ${c.external_post_id ? `<div style="font-size:11.5px;color:#1f8a4c">Published Media ID: ${esc(c.external_post_id)}</div>` : ''}
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
                ${c.publish_status !== 'published' && c.account_role !== 'personal' ? `<button type="button" class="adeet-btn" data-ig-submit-apr="${esc(c.id)}">Submit for Approval</button><button type="button" class="adeet-btn primary" data-ig-pub="${esc(c.id)}">Confirm &amp; Publish Now</button>` : ''}
                ${c.account_role === 'personal' ? `<span class="adeet-badge bad">Manual Post Required (Personal Account)</span>` : ''}
                <button type="button" class="adeet-btn danger" data-ig-del="${esc(c.id)}">Delete</button>
              </div>
            </div>`).join('') || '<p style="font-size:12.5px;color:var(--mute)">No Instagram content items yet.</p>'}
        </div>`;
    } else if (igSubSection === 'approvals') {
      html += `
        <div class="adeet-glass-card">
          <b>Instagram Publishing Approval Center</b>
          ${pendingApr.map(a => `
            <div style="padding:10px 0;border-bottom:1px solid var(--glass-border)">
              <div><b>${esc(a.title)}</b> ${statusBadge(a.status)}</div>
              <pre style="white-space:pre-wrap;font-size:11.5px;color:var(--mute);margin:6px 0">${esc(JSON.stringify(a.preview || {}, null, 2))}</pre>
              <div style="display:flex;gap:6px">
                <button type="button" class="adeet-btn primary" data-apr-ok="${esc(a.id)}">Approve &amp; Publish</button>
                <button type="button" class="adeet-btn danger" data-apr-no="${esc(a.id)}">Reject</button>
              </div>
            </div>`).join('') || '<p style="font-size:12.5px;color:var(--mute)">No Instagram publishing approvals pending.</p>'}
        </div>`;
    } else if (igSubSection === 'analytics') {
      const ins = await apiJson(`/api/studio/instagram/insights?account_role=${encodeURIComponent(igRoleMode)}`);
      const media = await apiJson(`/api/studio/instagram/media?account_role=${encodeURIComponent(igRoleMode)}`);
      html += `
        <div class="adeet-glass-card">
          <b>Instagram Analytics &amp; Comment Management (${igRoleMode === 'personal' ? 'Personal — Restricted' : 'Brand Professional'})</b>
          ${ins.status === 'success'
            ? (ins.insights || []).map(m => `<div style="padding:6px 0;border-bottom:1px solid var(--glass-border);font-size:12.5px"><b>${esc(m.title || m.name)}</b>: ${esc(JSON.stringify(m.values || []))}</div>`).join('') || '<p style="font-size:12.5px;color:var(--mute)">Meta returned no insights metrics yet.</p>'
            : `<p style="font-size:12.5px;color:#b8422f">${esc(ins.message || 'Insights unavailable.')}</p>`}
        </div>
        <div class="adeet-glass-card">
          <b>Recent Media &amp; Comments</b>
          ${(media.media || []).map(m => `
            <div style="padding:8px 0;border-bottom:1px solid var(--glass-border);font-size:12.5px">
              <div><b>${esc(m.media_type)}</b> · Likes: ${esc(m.like_count ?? 0)} · Comments: ${esc(m.comments_count ?? 0)}</div>
              <div>${esc((m.caption || '').slice(0, 140))}</div>
              <button type="button" class="adeet-btn" data-ig-load-cmt="${esc(m.id)}" style="margin-top:4px">Load Comments &amp; Reply</button>
              <div id="igCmtBox_${esc(m.id)}" style="margin-top:6px"></div>
            </div>`).join('') || `<p style="font-size:12.5px;color:var(--mute)">${esc(media.note || media.message || 'No live media synced.')}</p>`}
        </div>`;
    }

    body.innerHTML = html;
    document.getElementById('btnIgRolePers').onclick = () => { igRoleMode = 'personal'; renderInstagramStudioTab(body, apiJson); };
    document.getElementById('btnIgRoleBrand').onclick = () => { igRoleMode = 'brand'; renderInstagramStudioTab(body, apiJson); };
    body.querySelectorAll('[data-ig-sec]').forEach(b => { b.onclick = () => { igSubSection = b.getAttribute('data-ig-sec'); renderInstagramStudioTab(body, apiJson); }; });

    const connPers = document.getElementById('btnConnIgPersonal');
    if (connPers) connPers.onclick = async () => {
      const r = await apiJson('/api/integrations/instagram_personal/connect', { method: 'POST', body: '{}' });
      if (r.auth_url) window.open(r.auth_url, '_blank');
      else document.getElementById('igAuthNote').textContent = r.message || 'OAuth failed.';
    };
    const connBrand = document.getElementById('btnConnIgBrand');
    if (connBrand) connBrand.onclick = async () => {
      const r = await apiJson('/api/integrations/instagram/connect', { method: 'POST', body: '{}' });
      if (r.auth_url) window.open(r.auth_url, '_blank');
      else document.getElementById('igAuthNote').textContent = r.message || 'OAuth failed.';
    };
    body.querySelectorAll('[data-ig-disc]').forEach(b => {
      b.onclick = async () => {
        if (!confirm('Disconnect this Instagram account?')) return;
        await apiJson(`/api/integrations/accounts/${b.getAttribute('data-ig-disc')}/disconnect`, { method: 'DELETE' });
        renderInstagramStudioTab(body, apiJson);
      };
    });
    const btnGen = document.getElementById('btnIgGenerate');
    if (btnGen) btnGen.onclick = async () => {
      const out = document.getElementById('igGenOut');
      out.textContent = 'Generating with configured AI provider...';
      const r = await apiJson('/api/studio/instagram/generate', {
        method: 'POST',
        body: JSON.stringify({
          topic: document.getElementById('igGenTopic').value,
          content_kind: document.getElementById('igGenKind').value,
          account_role: igRoleMode,
          tone: document.getElementById('igGenTone').value,
        }),
      });
      if (r.status !== 'success') { out.innerHTML = `<span class="adeet-badge bad">ERROR</span> ${esc(r.message)}`; return; }
      lastGenerated = r.generated;
      if (document.getElementById('igDraftTitle')) document.getElementById('igDraftTitle').value = r.generated.hook || '';
      if (document.getElementById('igDraftCap')) document.getElementById('igDraftCap').value = r.generated.caption || '';
      if (document.getElementById('igDraftTags')) document.getElementById('igDraftTags').value = (r.generated.hashtags || []).join(', ');
      out.innerHTML = `<div style="font-size:12.5px;white-space:pre-wrap"><b>Hook:</b> ${esc(r.generated.hook)}\n<b>Image Brief:</b> ${esc(r.generated.image_brief)}\n<b>Video Script:</b> ${esc(JSON.stringify(r.generated.video_script || [], null, 2))}</div>`;
    };
    const btnOpenVid = document.getElementById('btnOpenVidStudio');
    if (btnOpenVid && window.AdeetSuite) btnOpenVid.onclick = () => window.AdeetSuite.open('video');

    const btnSaveCal = document.getElementById('btnIgSaveCalendar');
    if (btnSaveCal) btnSaveCal.onclick = async () => {
      const r = await apiJson('/api/studio/instagram/calendar', {
        method: 'POST',
        body: JSON.stringify({
          title: document.getElementById('igDraftTitle').value,
          caption: document.getElementById('igDraftCap').value,
          hashtags: document.getElementById('igDraftTags').value.split(',').map(x => x.trim()).filter(Boolean),
          media_url: document.getElementById('igDraftUrl').value,
          calendar_date: document.getElementById('igDraftDate').value,
          scheduled_for: document.getElementById('igDraftSched').value || null,
          content_kind: document.getElementById('igGenKind') ? document.getElementById('igGenKind').value : 'REELS',
          account_role: igRoleMode,
        }),
      });
      document.getElementById('igSaveMsg').textContent = r.status === 'success' ? `Saved (${r.publish_status || r.item?.publish_status})` : (r.message || 'Save failed');
    };
    body.querySelectorAll('[data-ig-submit-apr]').forEach(b => {
      b.onclick = async () => {
        const r = await apiJson(`/api/studio/instagram/calendar/${b.getAttribute('data-ig-submit-apr')}/submit-approval`, { method: 'POST', body: '{}' });
        alert(r.message || 'Submitted to Approval Center.');
        renderInstagramStudioTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-ig-pub]').forEach(b => {
      b.onclick = async () => {
        if (!confirm('Approve and publish this Instagram post now through official Meta Graph API?')) return;
        const r = await apiJson('/api/studio/instagram/publish', { method: 'POST', body: JSON.stringify({ item_id: b.getAttribute('data-ig-pub'), confirmed: true }) });
        alert(r.status === 'success' ? `Published! Media ID: ${r.id}` : (r.message || 'Publish failed'));
        renderInstagramStudioTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-ig-del]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/studio/instagram/calendar/${b.getAttribute('data-ig-del')}`, { method: 'DELETE' });
        renderInstagramStudioTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-apr-ok]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/automation/approvals/${b.getAttribute('data-apr-ok')}/decide`, { method: 'POST', body: JSON.stringify({ approve: true }) });
        renderInstagramStudioTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-apr-no]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/automation/approvals/${b.getAttribute('data-apr-no')}/decide`, { method: 'POST', body: JSON.stringify({ approve: false }) });
        renderInstagramStudioTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-ig-load-cmt]').forEach(b => {
      b.onclick = async () => {
        const mid = b.getAttribute('data-ig-load-cmt');
        const box = document.getElementById('igCmtBox_' + mid);
        const r = await apiJson(`/api/studio/instagram/comments?media_id=${encodeURIComponent(mid)}`);
        if (r.status !== 'success') { box.textContent = r.message || 'Comments unavailable'; return; }
        box.innerHTML = (r.comments || []).map(c => `
          <div style="padding:4px 0;font-size:12px">
            <b>@${esc(c.username || 'user')}</b>: ${esc(c.text)}
            <div style="display:flex;gap:4px;margin-top:3px">
              <input id="igRep_${esc(c.id)}" class="adeet-field" style="margin-top:0" placeholder="Reply text">
              <button type="button" class="adeet-btn" data-ig-rep="${esc(c.id)}">Reply</button>
            </div>
          </div>`).join('') || 'No comments yet.';
        box.querySelectorAll('[data-ig-rep]').forEach(rb => {
          rb.onclick = async () => {
            const cid = rb.getAttribute('data-ig-rep');
            const msg = document.getElementById('igRep_' + cid).value;
            if (!confirm(`Confirm sending Instagram reply:\n"${msg}"`)) return;
            const res = await apiJson('/api/studio/instagram/comments/reply', { method: 'POST', body: JSON.stringify({ comment_id: cid, message: msg, confirmed: true, account_role: igRoleMode }) });
            alert(res.status === 'success' ? 'Reply sent!' : (res.message || 'Failed'));
          };
        });
      };
    });
  }

  async function renderSmartHomeTab(body, apiJson) {
    const st = await apiJson('/api/smart-home/status');
    if (isBlockingLoadError(st)) {
      renderAuthOrErrorCard(body, 'Smart Home Unavailable', st, () => renderSmartHomeTab(body, apiJson));
      return;
    }
    const [devsRes, roomsRes, fanCompat, histRes] = await Promise.all([
      apiJson('/api/smart-home/devices'),
      apiJson('/api/smart-home/rooms'),
      apiJson('/api/smart-home/fans/compatibility'),
      apiJson('/api/smart-home/history?limit=15'),
    ]);
    const rooms = roomsRes.rooms || [];
    const devs = devsRes.devices || [];
    const unavailableDevs = devs.filter(d => !d.available);

    body.innerHTML = `
      <div class="adeet-glass-card">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
          <div>
            <b>Home Assistant Integration &amp; Device Manager</b>
            <div style="font-size:12px;color:var(--mute)">Encrypted Long-Lived Access Token vault. Cloud/Mobile uses Nabu Casa HTTPS; Windows Desktop also supports local LAN http://homeassistant.local:8123.</div>
          </div>
          ${statusBadge(st.connected ? 'connected' : 'disconnected')}
        </div>
        <div class="adeet-grid-2" style="margin-top:8px">
          <input id="haUrlInp" class="adeet-field" value="${esc(st.base_url || '')}" placeholder="Home Assistant URL (https://...ui.nabu.casa or http://homeassistant.local:8123)">
          <input id="haTokInp" type="password" class="adeet-field" placeholder="${st.connected ? 'Token saved in encrypted vault (enter new to update)' : 'Home Assistant Long-Lived Access Token'}">
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          <button type="button" class="adeet-btn primary" id="btnHaConnect">${st.connected ? 'Reconnect / Update' : 'Connect Home Assistant'}</button>
          <button type="button" class="adeet-btn" id="btnHaDiscover">Discover Devices</button>
          ${st.connected ? `<button type="button" class="adeet-btn danger" id="btnHaDisconnect">Disconnect</button>` : ''}
        </div>
        <div id="haConnMsg" style="font-size:12px;color:var(--mute);margin-top:6px"></div>
        ${st.electrical_safety_notice ? `<div style="margin-top:8px;padding:8px 10px;border-radius:10px;background:rgba(212,112,77,0.12);font-size:12px"><b>Electrical Safety Notice:</b> ${esc(st.electrical_safety_notice)}</div>` : ''}
        ${unavailableDevs.length ? `<div style="margin-top:8px;padding:8px 10px;border-radius:10px;background:rgba(239,68,68,0.12);font-size:12px"><b>Unavailable Devices (${unavailableDevs.length}):</b> ${esc(unavailableDevs.map(d => d.name).join(', '))}</div>` : ''}
      </div>

      <div class="adeet-glass-card">
        <b>Rooms &amp; Group Controls</b>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          <input id="newRoomName" class="adeet-field" style="max-width:220px;margin-top:0" placeholder="New room (e.g. Bedroom)">
          <button type="button" class="adeet-btn primary" id="btnAddRoom">Add Room</button>
          <button type="button" class="adeet-btn" id="btnAllLightsOff">Switch Off All Lights</button>
        </div>
        <div style="margin-top:8px">
          ${rooms.map(rm => `
            <div class="adeet-acct-row" style="margin-top:6px">
              <span><b>${esc(rm.name)}</b></span>
              <span style="display:flex;gap:5px;flex-wrap:wrap">
                <button type="button" class="adeet-btn" data-rm-ctrl="${esc(rm.name)}" data-rm-act="turn_on">Lights On</button>
                <button type="button" class="adeet-btn" data-rm-ctrl="${esc(rm.name)}" data-rm-act="turn_off">Lights Off</button>
                <button type="button" class="adeet-btn danger" data-rm-del="${esc(rm.id)}">Remove</button>
              </span>
            </div>`).join('') || '<p style="font-size:12px;color:var(--mute);margin-top:8px">No rooms defined yet.</p>'}
        </div>
      </div>

      <div class="adeet-glass-card">
        <b>Discovered Devices (${devs.length}) — Verified Live Controls</b>
        ${devs.map(d => `
          <div style="padding:10px 0;border-bottom:1px solid var(--glass-border)">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
              <div>
                <b>${esc(d.name)}</b> <span class="adeet-badge">${esc(d.domain)} · ${esc(d.hardware_type)}</span>
                ${statusBadge(d.available ? (d.state?.state || 'on') : 'unavailable')}
                <div style="font-size:11.5px;color:var(--mute)">${esc(d.external_entity_id)} · Room: ${esc(d.room_name || 'Unassigned')}</div>
                ${d.bridge_info && d.bridge_info.bridge_hint ? `<div style="font-size:11.5px;color:var(--mute)">Bridge: ${esc(d.bridge_info.bridge_hint)}</div>` : ''}
              </div>
              <div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center">
                <select class="adeet-field" style="width:auto;margin-top:0;padding:4px 6px" data-dev-room-sel="${esc(d.external_entity_id)}">
                  <option value="">Assign Room...</option>
                  ${rooms.map(r => `<option value="${esc(r.name)}" ${d.room_id === r.id ? 'selected' : ''}>${esc(r.name)}</option>`).join('')}
                </select>
                <button type="button" class="adeet-btn" data-dev-ctrl="${esc(d.external_entity_id)}" data-dev-act="turn_on">On</button>
                <button type="button" class="adeet-btn" data-dev-ctrl="${esc(d.external_entity_id)}" data-dev-act="turn_off">Off</button>
                ${d.domain === 'fan' && d.capabilities?.fan_speed ? `<input type="number" min="0" max="100" step="25" placeholder="%" style="width:62px;padding:4px" id="fanPct_${esc(d.id)}"><button type="button" class="adeet-btn" data-fan-pct="${esc(d.external_entity_id)}" data-inp="fanPct_${esc(d.id)}">Speed</button>` : ''}
                ${d.domain === 'light' && d.capabilities?.brightness ? `<input type="number" min="1" max="100" step="10" placeholder="Bri%" style="width:62px;padding:4px" id="liBri_${esc(d.id)}"><button type="button" class="adeet-btn" data-li-bri="${esc(d.external_entity_id)}" data-inp="liBri_${esc(d.id)}">Set</button>` : ''}
              </div>
            </div>
          </div>`).join('') || '<p style="font-size:12.5px;color:var(--mute)">No devices discovered yet. Connect Home Assistant and click Discover Devices.</p>'}
      </div>

      <div class="adeet-glass-card">
        <b>Remote-Controlled Fan Hardware Compatibility</b>
        <div style="font-size:12px;color:var(--mute);margin:6px 0">
          IR Remote Fans -> Broadlink / Tuya IR Bridge · RF Remote Fans -> Bond / Sonoff 433MHz RF Bridge · Proprietary Remotes require official HA bridge or smart fan switch.
        </div>
        ${(fanCompat.fans || []).map(f => `<div style="font-size:12.5px;padding:4px 0"><b>${esc(f.name)}</b>: ${esc(f.detected_protocol)} · ${statusBadge(f.available ? 'available' : 'unavailable')}</div>`).join('') || '<p style="font-size:12px;color:var(--mute)">No fans discovered.</p>'}
      </div>

      <div class="adeet-glass-card">
        <b>Recent Smart Home Action History</b>
        ${(histRes.history || []).slice(0, 8).map(h => `<div style="font-size:12px;padding:4px 0;border-bottom:1px solid var(--glass-border)"><b>${esc(h.tool_name)}</b> (${esc(h.target_id)}) ${statusBadge(h.status)} · Verified: ${h.verified ? 'Yes' : 'No'} · <span style="color:var(--mute)">${esc(h.created_at)}</span></div>`).join('') || '<p style="font-size:12px;color:var(--mute)">No actions logged yet.</p>'}
      </div>`;

    document.getElementById('btnHaConnect').onclick = async () => {
      const msg = document.getElementById('haConnMsg');
      msg.textContent = 'Verifying Home Assistant token...';
      const r = await apiJson('/api/smart-home/connect', {
        method: 'POST',
        body: JSON.stringify({ base_url: document.getElementById('haUrlInp').value, access_token: document.getElementById('haTokInp').value }),
      });
      if (r.status === 'success') renderSmartHomeTab(body, apiJson);
      else msg.innerHTML = `<span style="color:#b8422f">${esc(r.message || 'Connection failed')}</span>`;
    };
    document.getElementById('btnHaDiscover').onclick = async () => {
      const r = await apiJson('/api/smart-home/discover', { method: 'POST', body: '{}' });
      if (r.status !== 'success') alert(r.message || 'Discovery failed');
      renderSmartHomeTab(body, apiJson);
    };
    const discBtn = document.getElementById('btnHaDisconnect');
    if (discBtn) discBtn.onclick = async () => {
      if (!confirm('Disconnect Home Assistant and erase stored token?')) return;
      await apiJson('/api/smart-home/disconnect', { method: 'POST', body: '{}' });
      renderSmartHomeTab(body, apiJson);
    };
    document.getElementById('btnAddRoom').onclick = async () => {
      const name = document.getElementById('newRoomName').value.trim();
      if (!name) return;
      await apiJson('/api/smart-home/rooms', { method: 'POST', body: JSON.stringify({ name }) });
      renderSmartHomeTab(body, apiJson);
    };
    document.getElementById('btnAllLightsOff').onclick = async () => {
      const r = await apiJson('/api/smart-home/control-room', { method: 'POST', body: JSON.stringify({ room_name: 'all', target_type: 'lights', action: 'turn_off' }) });
      alert(r.message || r.status);
      renderSmartHomeTab(body, apiJson);
    };
    body.querySelectorAll('[data-rm-ctrl]').forEach(b => {
      b.onclick = async () => {
        const r = await apiJson('/api/smart-home/control-room', { method: 'POST', body: JSON.stringify({ room_name: b.getAttribute('data-rm-ctrl'), target_type: 'lights', action: b.getAttribute('data-rm-act') }) });
        alert(r.message || r.status);
        renderSmartHomeTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-rm-del]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/smart-home/rooms/${b.getAttribute('data-rm-del')}`, { method: 'DELETE' });
        renderSmartHomeTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-dev-room-sel]').forEach(sel => {
      sel.onchange = async () => {
        await apiJson('/api/smart-home/devices/room', { method: 'POST', body: JSON.stringify({ entity_id: sel.getAttribute('data-dev-room-sel'), room_name: sel.value }) });
        renderSmartHomeTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-dev-ctrl]').forEach(b => {
      b.onclick = async () => {
        const r = await apiJson('/api/smart-home/control', { method: 'POST', body: JSON.stringify({ entity_id: b.getAttribute('data-dev-ctrl'), action: b.getAttribute('data-dev-act') }) });
        alert(r.message || r.status);
        renderSmartHomeTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-fan-pct]').forEach(b => {
      b.onclick = async () => {
        const val = document.getElementById(b.getAttribute('data-inp')).value;
        const r = await apiJson('/api/smart-home/control', { method: 'POST', body: JSON.stringify({ entity_id: b.getAttribute('data-fan-pct'), action: 'set_percentage', params: { percentage: Number(val) } }) });
        alert(r.message || r.status);
        renderSmartHomeTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-li-bri]').forEach(b => {
      b.onclick = async () => {
        const val = document.getElementById(b.getAttribute('data-inp')).value;
        const r = await apiJson('/api/smart-home/control', { method: 'POST', body: JSON.stringify({ entity_id: b.getAttribute('data-li-bri'), action: 'set_brightness', params: { brightness_pct: Number(val) } }) });
        alert(r.message || r.status);
        renderSmartHomeTab(body, apiJson);
      };
    });
  }

  async function renderAutomationCenterTab(body, apiJson) {
    const rulesRes = await apiJson('/api/automation/rules');
    if (isBlockingLoadError(rulesRes)) {
      renderAuthOrErrorCard(body, 'Automation Center Unavailable', rulesRes, () => renderAutomationCenterTab(body, apiJson));
      return;
    }
    const histRes = await apiJson('/api/automation/history?limit=25');
    const rules = rulesRes.rules || [];
    const history = histRes.history || [];

    body.innerHTML = `
      <div class="adeet-glass-card">
        <b>Create Automation Rule</b>
        <input id="autName" class="adeet-field" placeholder="Rule name (e.g. Night Mode, Bedroom Lights Schedule)">
        <div class="adeet-grid-2">
          <select id="autPreset" class="adeet-field">
            <option value="night_mode">Night Mode (Switch off all lights)</option>
            <option value="bedroom_lights">Bedroom Lights Scheduled On/Off</option>
            <option value="ig_daily_draft">Daily Instagram Content Draft</option>
            <option value="reel_reminder">Reminder to Approve Pending Reel</option>
            <option value="device_unavailable">Notify When Device Unavailable</option>
          </select>
          <input id="autTime" class="adeet-field" type="time" value="22:30">
        </div>
        <button type="button" class="adeet-btn primary" id="btnAutCreate" style="margin-top:8px">Save Automation (Respects Approval Gate)</button>
        <div id="autCreateMsg" style="font-size:12px;margin-top:6px"></div>
      </div>

      <div class="adeet-glass-card">
        <b>Automations (${rules.length})</b>
        ${rules.map(r => `
          <div style="padding:10px 0;border-bottom:1px solid var(--glass-border)">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
              <div>
                <b>${esc(r.name)}</b> <span class="adeet-badge">${esc(r.trigger_type)} · ${esc(r.schedule?.time || '')}</span>
                ${statusBadge(r.enabled ? 'on' : (r.requires_approval && !r.approved_by_user ? 'awaiting_approval' : 'off'))}
              </div>
              <div style="display:flex;gap:5px;flex-wrap:wrap">
                <button type="button" class="adeet-btn" data-aut-tog="${esc(r.id)}" data-aut-en="${r.enabled ? '1' : '0'}">${r.enabled ? 'Disable' : 'Enable'}</button>
                <button type="button" class="adeet-btn primary" data-aut-run="${esc(r.id)}">Run Now</button>
                <button type="button" class="adeet-btn danger" data-aut-del="${esc(r.id)}">Delete</button>
              </div>
            </div>
            ${r.last_error ? `<div style="font-size:11.5px;color:#b8422f;margin-top:4px">Last error: ${esc(r.last_error)}</div>` : ''}
          </div>`).join('') || '<p style="font-size:12.5px;color:var(--mute)">No automation rules created yet.</p>'}
      </div>

      <div class="adeet-glass-card">
        <b>Action &amp; Automation History</b>
        ${history.slice(0, 12).map(h => `<div style="font-size:12px;padding:5px 0;border-bottom:1px solid var(--glass-border)"><b>${esc(h.tool_name)}</b> [${esc(h.source)}] ${statusBadge(h.status)} · ${esc(h.created_at)}</div>`).join('') || '<p style="font-size:12px;color:var(--mute)">No execution history yet.</p>'}
      </div>`;

    document.getElementById('btnAutCreate').onclick = async () => {
      const preset = document.getElementById('autPreset').value;
      const time = document.getElementById('autTime').value || '22:00';
      const name = document.getElementById('autName').value.trim() || preset.replace('_', ' ');
      const actionMap = {
        night_mode: { trigger_type: 'schedule', actions: [{ tool: 'home_control_room', args: { room_name: 'all', target_type: 'lights', action: 'turn_off' } }], proposed_by_agent: true },
        bedroom_lights: { trigger_type: 'schedule', actions: [{ tool: 'home_control_room', args: { room_name: 'Bedroom', target_type: 'lights', action: 'turn_on' } }], proposed_by_agent: false },
        ig_daily_draft: { trigger_type: 'schedule', actions: [{ tool: 'instagram_create_daily_draft', args: { topic: 'Adeet AI daily innovation', content_kind: 'REELS' } }], proposed_by_agent: false },
        reel_reminder: { trigger_type: 'reminder', actions: [{ tool: 'reminder_notify', args: { note: 'Review and approve your pending Instagram Reel in the Approval Center.' } }], proposed_by_agent: false },
        device_unavailable: { trigger_type: 'device_unavailable', actions: [{ tool: 'device_availability_check', args: {} }], proposed_by_agent: false },
      };
      const cfg = actionMap[preset] || actionMap.night_mode;
      const r = await apiJson('/api/automation/rules', {
        method: 'POST',
        body: JSON.stringify({ name, trigger_type: cfg.trigger_type, schedule: { time, frequency: 'daily' }, actions: cfg.actions, proposed_by_agent: cfg.proposed_by_agent }),
      });
      document.getElementById('autCreateMsg').textContent = r.message || r.status;
      renderAutomationCenterTab(body, apiJson);
    };
    body.querySelectorAll('[data-aut-tog]').forEach(b => {
      b.onclick = async () => {
        const nextEn = b.getAttribute('data-aut-en') !== '1';
        const r = await apiJson(`/api/automation/rules/${b.getAttribute('data-aut-tog')}`, { method: 'PATCH', body: JSON.stringify({ enabled: nextEn }) });
        if (r.status !== 'success') alert(r.message || 'Action blocked');
        renderAutomationCenterTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-aut-run]').forEach(b => {
      b.onclick = async () => {
        const r = await apiJson(`/api/automation/rules/${b.getAttribute('data-aut-run')}/run`, { method: 'POST', body: '{}' });
        alert(r.error || `Run finished: ${r.status}`);
        renderAutomationCenterTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-aut-del]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/automation/rules/${b.getAttribute('data-aut-del')}`, { method: 'DELETE' });
        renderAutomationCenterTab(body, apiJson);
      };
    });
  }

  async function renderApprovalCenterTab(body, apiJson) {
    const res = await apiJson('/api/automation/approvals');
    if (isBlockingLoadError(res)) {
      renderAuthOrErrorCard(body, 'Approval Center Unavailable', res, () => renderApprovalCenterTab(body, apiJson));
      return;
    }
    const items = res.approvals || [];
    body.innerHTML = `
      <div class="adeet-glass-card">
        <b>Central Approval Queue (${items.filter(x => x.status === 'pending').length} Pending)</b>
        <p style="font-size:12px;color:var(--mute);margin:6px 0">Publishing to Instagram, live replies, and AI-proposed automations require explicit human confirmation before execution.</p>
        ${items.map(a => `
          <div style="padding:10px 0;border-bottom:1px solid var(--glass-border)">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
              <b>${esc(a.title)}</b> ${statusBadge(a.status)}
            </div>
            <pre style="white-space:pre-wrap;font-size:11.5px;color:var(--mute);margin:6px 0">${esc(JSON.stringify(a.preview || {}, null, 2))}</pre>
            ${a.status === 'pending' ? `
              <div style="display:flex;gap:6px">
                <button type="button" class="adeet-btn primary" data-c-apr-ok="${esc(a.id)}">Approve &amp; Execute</button>
                <button type="button" class="adeet-btn danger" data-c-apr-no="${esc(a.id)}">Reject</button>
              </div>` : `<div style="font-size:11.5px;color:var(--mute)">Decided: ${esc(a.decided_at || '')}</div>`}
          </div>`).join('') || '<p style="font-size:12.5px;color:var(--mute)">Approval queue is clear.</p>'}
      </div>`;

    body.querySelectorAll('[data-c-apr-ok]').forEach(b => {
      b.onclick = async () => {
        const r = await apiJson(`/api/automation/approvals/${b.getAttribute('data-c-apr-ok')}/decide`, { method: 'POST', body: JSON.stringify({ approve: true }) });
        alert(r.status === 'success' ? 'Approved and processed.' : (r.message || 'Error'));
        renderApprovalCenterTab(body, apiJson);
      };
    });
    body.querySelectorAll('[data-c-apr-no]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/automation/approvals/${b.getAttribute('data-c-apr-no')}/decide`, { method: 'POST', body: JSON.stringify({ approve: false }) });
        renderApprovalCenterTab(body, apiJson);
      };
    });
  }

  window.AdeetAdvancedUI = {
    renderInstagramStudioTab,
    renderSmartHomeTab,
    renderAutomationCenterTab,
    renderApprovalCenterTab,
  };
})();
