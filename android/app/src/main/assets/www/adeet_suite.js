/* Adeet AI — Unified Cross-Platform Interactive Suite (Windows + Android)
 * Covers: Social OAuth Center, Gmail, Publishing Center (YouTube/Instagram/Reddit),
 * AI Video Studio, Live Web Browsing, Android Task/Overlay/Capabilities/Permissions,
 * Multi-Device Sessions + OTP, Owner Security + 24h Broadcast Center.
 */
(function () {
  if (window.__adeetSuiteInitialized) return;
  window.__adeetSuiteInitialized = true;

  const PROD_BACKEND_URL = 'https://adeet-ai-official.netlify.app';
  const CLOUD_OAUTH_PREFIXES = ['/api/integrations/', '/api/gmail/', '/api/youtube/', '/api/instagram/', '/api/reddit/', '/api/publishing/', '/api/studio/instagram/', '/api/smart-home/', '/api/automation/', '/api/approvals/', '/api/command', '/api/universal/', '/api/universal', '/api/dots/', '/api/dots', '/api/computer-use/'];
  const isNativeAndroid = !!(window.AdeetNative && window.AdeetNative.isAndroidDevice && window.AdeetNative.isAndroidDevice());
  let activeTab = 'social';
  let browseSessionId = '';
  let backendState = { status: 'checking', url: PROD_BACKEND_URL, source: 'production_default', latencyMs: null, lastOk: '', error: '' };
  let healthDebounceTimer = null;
  let pendingOAuthPlatform = '';

  function isCloudRoute(path) {
    const p = String(path || '');
    return CLOUD_OAUTH_PREFIXES.some((prefix) => p.startsWith(prefix));
  }

  function isNetlifyServerlessUrl(url) {
    return /^https:\/\/adeet-ai-official\.netlify\.app$/i.test(String(url || '').trim());
  }

  function isServerlessSupportedPath(path) {
    const p = String(path || '');
    return p === '/api/health'
      || isCloudRoute(p)
      || p.startsWith('/api/browse/')
      || p.startsWith('/api/updates/')
      || p.startsWith('/api/releases');
  }

  function getBackendConfigInfo() {
    if (isNativeAndroid && window.AdeetNative && window.AdeetNative.getBackendConfigStatusJson) {
      try {
        const parsed = JSON.parse(window.AdeetNative.getBackendConfigStatusJson() || '{}');
        if (parsed && parsed.url) return parsed;
      } catch (e) {}
    }
    const localU = (localStorage.getItem('adeet_m_backend') || '').trim();
    if (isNativeAndroid) {
      const natU = (window.AdeetNative && window.AdeetNative.getBackendUrl) ? (window.AdeetNative.getBackendUrl() || '').trim() : '';
      const u = natU || localU || PROD_BACKEND_URL;
      return { configured: true, url: u, source: natU ? 'android_config' : (localU ? 'local_storage' : 'production_default') };
    }
    return { configured: true, url: localU || PROD_BACKEND_URL, source: localU ? 'user_override' : 'production_default' };
  }

  function apiBase(path) {
    const info = getBackendConfigInfo();
    if (isNativeAndroid) {
      return (info.url || PROD_BACKEND_URL).replace(/\/$/, '');
    }
    const winCloud = (localStorage.getItem('adeet_m_backend') || '').trim().replace(/\/$/, '');
    if (isCloudRoute(path) || path === '/api/health') {
      return (winCloud || PROD_BACKEND_URL).replace(/\/$/, '');
    }
    return winCloud || '';
  }

  function decodeJwtExpMs(tok) {
    try {
      const parts = String(tok || '').split('.');
      if (parts.length !== 3) return 0;
      let b64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
      while (b64.length % 4) b64 += '=';
      const p = JSON.parse(atob(b64));
      return typeof p.exp === 'number' ? p.exp * 1000 : 0;
    } catch (e) { return 0; }
  }

  async function resolveBearerTokenAsync(forceRefresh = false) {
    if (isNativeAndroid && typeof window.__adeetGetFreshIdToken === 'function') {
      try {
        const fresh = await window.__adeetGetFreshIdToken(Boolean(forceRefresh));
        if (fresh) return fresh;
      } catch (e) {}
    }
    if (isNativeAndroid && window.AdeetNative) {
      try {
        if (window.AdeetNative.getAuthBundle) {
          const rawB = window.AdeetNative.getAuthBundle();
          if (rawB) {
            const b = JSON.parse(rawB);
            const expMs = decodeJwtExpMs(b && b.idToken) || (b && b.expiresAt) || 0;
            if (b && b.idToken && (!expMs || Date.now() < expMs - 30000)) {
              return b.idToken;
            }
          }
        }
      } catch (e) {}
      if (window.AdeetNative.getSessionToken) {
        const tk = window.AdeetNative.getSessionToken();
        const expMs = decodeJwtExpMs(tk);
        if (tk && (!expMs || Date.now() < expMs)) return tk;
      }
    }
    try {
      if (typeof firebase !== 'undefined' && firebase.apps && firebase.apps.length && firebase.auth().currentUser) {
        return await firebase.auth().currentUser.getIdToken(Boolean(forceRefresh));
      }
    } catch (e) {}
    return '';
  }

  function authHeaders(extra, bearerToken) {
    const h = Object.assign({ 'Content-Type': 'application/json' }, extra || {});
    if (bearerToken) {
      h['Authorization'] = 'Bearer ' + bearerToken;
    } else if (isNativeAndroid && window.AdeetNative && window.AdeetNative.getSessionToken) {
      const tk = window.AdeetNative.getSessionToken();
      const expMs = decodeJwtExpMs(tk);
      if (tk && (!expMs || Date.now() < expMs)) h['Authorization'] = 'Bearer ' + tk;
    }
    return h;
  }

  function classifyNetworkError(err, url) {
    if (err && err.name === 'AbortError') return `Request timed out reaching ${url || 'backend'}. Check internet connection and retry.`;
    const msg = String((err && err.message) || err || '');
    if (/failed to fetch|networkerror|load failed/i.test(msg)) {
      return `Network or CORS error reaching ${url || 'backend'}. Check connection or verify Netlify Functions are deployed at adeet-ai-official.netlify.app.`;
    }
    return msg || 'Backend request failed';
  }

  async function fetchWithRetry(url, opts, retries = 2, timeoutMs = 5000) {
    const backoffs = [400, 1200];
    let lastErr = null;
    for (let attempt = 0; attempt <= retries; attempt++) {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), timeoutMs);
      try {
        const res = await fetch(url, Object.assign({ signal: ctrl.signal }, opts || {}));
        clearTimeout(timer);
        if (res.status < 500 || attempt === retries) return res;
      } catch (e) {
        clearTimeout(timer);
        lastErr = e;
        if (attempt === retries) throw e;
      }
      await new Promise(r => setTimeout(r, backoffs[Math.min(attempt, backoffs.length - 1)]));
    }
    throw lastErr || new Error('Request failed');
  }

  async function checkBackendHealth(renderAfter = true) {
    const info = getBackendConfigInfo();
    const base = apiBase('/api/health');
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      backendState = {
        status: 'offline',
        url: base || PROD_BACKEND_URL,
        source: info.source || 'production_default',
        latencyMs: null,
        lastOk: backendState.lastOk || '',
        error: 'Device is offline. Connection will resume automatically when internet access returns.',
      };
      if (renderAfter) renderBackendStatusBar();
      return backendState;
    }
    backendState = Object.assign({}, backendState, { status: 'checking', url: base || PROD_BACKEND_URL, source: info.source || 'production_default', error: '' });
    if (renderAfter) renderBackendStatusBar();
    const t0 = performance.now();
    const targetUrl = (base || PROD_BACKEND_URL) + '/api/health';
    try {
      const tok = await resolveBearerTokenAsync();
      const hdrs = authHeaders(null, tok);
      const r = await fetchWithRetry(targetUrl, { credentials: base ? 'omit' : 'include', headers: hdrs }, 2, 6000);
      const ctype = (r.headers && r.headers.get ? r.headers.get('content-type') : '') || '';
      if (!ctype.toLowerCase().includes('application/json')) {
        throw new Error(`Endpoint returned non-JSON HTTP ${r.status} (${targetUrl}).`);
      }
      const d = await r.json().catch(() => ({}));
      const ms = Math.round(performance.now() - t0);
      if (r.ok && (d.status === 'ok' || d.status === 'success')) {
        backendState = {
          status: 'connected',
          url: base || PROD_BACKEND_URL,
          source: info.source || 'production_default',
          latencyMs: ms,
          lastOk: new Date().toLocaleTimeString(),
          error: '',
          health: d,
        };
      } else {
        backendState = {
          status: 'error',
          url: base || PROD_BACKEND_URL,
          source: info.source || 'production_default',
          latencyMs: ms,
          lastOk: backendState.lastOk || '',
          error: (d && d.message) ? d.message : `Health check returned HTTP ${r.status}`,
        };
      }
    } catch (e) {
      const offlineNow = (typeof navigator !== 'undefined' && navigator.onLine === false);
      backendState = {
        status: offlineNow ? 'offline' : 'error',
        url: base || PROD_BACKEND_URL,
        source: info.source || 'production_default',
        latencyMs: null,
        lastOk: backendState.lastOk || '',
        error: offlineNow ? 'Device went offline during health check.' : classifyNetworkError(e, targetUrl),
      };
    }
    if (renderAfter) renderBackendStatusBar();
    return backendState;
  }

  async function apiJson(path, opts) {
    const base = apiBase(path);
    const isServerlessTarget = isNetlifyServerlessUrl(base) || (backendState.health && backendState.health.runtime === 'netlify-functions-free');
    if (isNativeAndroid && isServerlessTarget && !isServerlessSupportedPath(path)) {
      return { status: 'local_only', _http: 200, message: 'On-device Android runtime active.' };
    }
    const fullUrl = base + path;
    try {
      let tok = await resolveBearerTokenAsync(false);
      let hdrs = authHeaders(opts && opts.headers, tok);
      let r = await fetchWithRetry(fullUrl, Object.assign({ credentials: base ? 'omit' : 'include' }, opts || {}, {
        headers: hdrs
      }), 1, 14000);
      if (r.status === 401 && isNativeAndroid) {
        const refTok = await resolveBearerTokenAsync(true);
        if (refTok && refTok !== tok) {
          tok = refTok;
          hdrs = authHeaders(opts && opts.headers, tok);
          r = await fetchWithRetry(fullUrl, Object.assign({ credentials: base ? 'omit' : 'include' }, opts || {}, { headers: hdrs }), 0, 12000);
        }
      }
      const ctype = (r.headers && r.headers.get ? r.headers.get('content-type') : '') || '';
      if (!ctype.toLowerCase().includes('application/json')) {
        const isUnpublishedFeature = /^\/api\/(studio\/instagram|smart-home|automation|approvals|command)/.test(String(path || ''));
        return {
          status: 'error',
          _http: r.status,
          code: r.status === 404 ? 'BACKEND_ROUTE_NOT_DEPLOYED' : 'ENDPOINT_NON_JSON',
          message: (r.status === 404 && isUnpublishedFeature && isServerlessTarget)
            ? `Route ${path} is not yet deployed on Netlify (pending production deploy when build credits resume), or configure a running HTTPS/LAN backend URL in Settings -> AI Provider & API Keys.`
            : `Route ${path} returned HTTP ${r.status} without JSON at ${base || window.location.origin}.`,
        };
      }
      const d = await r.json().catch(() => ({ status: 'error', message: 'Invalid server JSON response' }));
      return Object.assign({ _http: r.status }, d);
    } catch (e) {
      return {
        status: 'error',
        code: 'BACKEND_UNREACHABLE',
        message: classifyNetworkError(e, fullUrl),
      };
    }
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function currentOwnerKey() {
    try {
      if (isNativeAndroid && window.AdeetNative.getUserProfile) {
        const u = JSON.parse(window.AdeetNative.getUserProfile() || '{}');
        if (u && u.email) return String(u.email).toLowerCase();
      }
    } catch (e) {}
    try {
      const u = JSON.parse(localStorage.getItem('adeet_ai_user') || '{}');
      return String(u.email || '').toLowerCase();
    } catch (e) { return ''; }
  }

  function mountShell() {
    // 1) Mount Suite trigger button cleanly in top bar
    const rightBar = document.querySelector('#winHeaderBar .bar-right') || document.querySelector('#topbar .top-right');
    if (rightBar && !document.getElementById('btnOpenAdeetSuite')) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.id = 'btnOpenAdeetSuite';
      btn.className = 'adeet-suite-btn';
      btn.title = 'Open Adeet AI Suite (Social, Video Studio, Live Browse, Tasks & Owner)';
      btn.innerHTML = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg><span class="lbl">Suite</span>';
      btn.onclick = () => openSuite();
      rightBar.insertBefore(btn, rightBar.firstChild);
    }

    // 2) Mount 24h Broadcast Banner strip if chat container exists
    const host = document.getElementById('view-chat') || document.getElementById('chatShell');
    if (host && !document.getElementById('adeetBroadcastStrip')) {
      const strip = document.createElement('div');
      strip.id = 'adeetBroadcastStrip';
      strip.className = 'adeet-broadcast-strip hidden';
      const feed = host.querySelector('#feed');
      if (feed) host.insertBefore(strip, feed);
      else host.appendChild(strip);
    }

    // 3) Mount Modal Shell
    if (!document.getElementById('adeetSuiteBackdrop')) {
      const wrap = document.createElement('div');
      wrap.id = 'adeetSuiteBackdrop';
      wrap.className = 'adeet-suite-backdrop hidden';
      wrap.setAttribute('role', 'dialog');
      wrap.setAttribute('aria-modal', 'true');
      wrap.innerHTML = `
        <div class="adeet-suite-shell">
          <div class="adeet-suite-head">
            <div style="display:flex;align-items:center;gap:10px">
              <strong style="font-size:16px">Adeet AI Studio Suite</strong>
              <span class="adeet-badge">${isNativeAndroid ? 'Android' : 'Windows'}</span>
            </div>
            <button type="button" class="adeet-btn" id="btnCloseAdeetSuite">Close</button>
          </div>
          <div class="adeet-suite-tabs" id="adeetSuiteTabs"></div>
          <div id="adeetBackendBarHost" style="padding:10px 14px 0"></div>
          <div class="adeet-suite-body" id="adeetSuiteBody"></div>
        </div>`;
      document.body.appendChild(wrap);
      document.getElementById('btnCloseAdeetSuite').onclick = closeSuite;
      wrap.addEventListener('click', (e) => { if (e.target === wrap) closeSuite(); });
    }
  }

  function renderBackendStatusBar() {
    const host = document.getElementById('adeetBackendBarHost');
    if (!host) return;
    const st = backendState;
    const badgeCls = st.status === 'connected' ? 'ok' : (st.status === 'checking' ? 'warn' : 'bad');
    const label = st.status === 'connected'
      ? `Connected (${st.latencyMs != null ? st.latencyMs + 'ms' : 'OK'})`
      : (st.status === 'checking' ? 'Connecting...' : (st.status === 'offline' ? 'Offline' : 'Error'));
    host.innerHTML = `
      <div class="adeet-backend-bar">
        <div style="min-width:0;flex:1">
          <span class="adeet-badge ${badgeCls}">${label}</span>
          <span style="margin-left:6px;color:var(--mute);word-break:break-all">${esc(st.url || PROD_BACKEND_URL)}</span>
          ${st.lastOk ? `<span style="margin-left:6px;font-size:11px;color:var(--mute)">Last OK: ${esc(st.lastOk)}</span>` : ''}
          ${st.error ? `<div style="font-size:11.5px;color:var(--mute);margin-top:3px;overflow-wrap:anywhere">${esc(st.error)}</div>` : ''}
        </div>
        <div style="display:flex;gap:6px;flex:none">
          <button type="button" class="adeet-btn" id="btnBackendRetry">${st.status === 'checking' ? 'Checking...' : 'Retry'}</button>
        </div>
      </div>`;
    document.getElementById('btnBackendRetry').onclick = async () => { await checkBackendHealth(true); renderTabBody(); };
  }

  function openSuite(tab) {
    if (tab) activeTab = tab;
    const el = document.getElementById('adeetSuiteBackdrop');
    if (el) el.classList.remove('hidden');
    renderTabs();
    checkBackendHealth(true);
    renderTabBody();
  }

  function closeSuite() {
    const el = document.getElementById('adeetSuiteBackdrop');
    if (el) el.classList.add('hidden');
  }

  function renderTabs() {
    const tabs = [
      { id: 'social', label: 'Connected Accounts' },
      { id: 'dots', label: 'Adeet Dots' },
      { id: 'computer_use', label: 'Phone & Computer Use' },
      { id: 'universal', label: 'Universal App Control' },
      { id: 'ig_studio', label: 'Social Media Studio' },
      { id: 'smart_home', label: 'Smart Home & Devices' },
      { id: 'automation', label: 'Automation Center' },
      { id: 'approvals', label: 'Approval Center' },
      { id: 'gmail', label: 'Gmail' },
      { id: 'publish', label: 'Publishing' },
      { id: 'video', label: 'Video Studio' },
      { id: 'browse', label: 'Browse & Research' },
      { id: 'agents', label: 'Agents & Dev' },
      { id: 'workspaces', label: 'Workspaces & System' },
      { id: 'memory_brief', label: 'Memory & Briefing' },
      { id: 'plugins_pair', label: 'Plugins & Pairing' },
      { id: 'devices', label: 'Security & Owner' },
    ];
    if (isNativeAndroid) {
      tabs.splice(5, 0, { id: 'android', label: 'Android Assistant' });
    }
    const bar = document.getElementById('adeetSuiteTabs');
    if (!bar) return;
    bar.innerHTML = tabs.map(t => `<button type="button" class="adeet-tab-btn ${t.id === activeTab ? 'active' : ''}" data-tab="${t.id}">${t.label}</button>`).join('');
    bar.querySelectorAll('.adeet-tab-btn').forEach(b => {
      b.onclick = () => { activeTab = b.getAttribute('data-tab'); renderTabs(); renderTabBody(); };
    });
  }

  async function renderTabBody() {
    const body = document.getElementById('adeetSuiteBody');
    if (!body) return;
    body.innerHTML = '<div class="adeet-glass-card">Loading...</div>';
    if (activeTab === 'social') return renderSocialTab(body);
    if (activeTab === 'dots' && window.AdeetDotsUI) return window.AdeetDotsUI.renderDotsDashboardTab(body, apiJson);
    if (activeTab === 'computer_use' && window.AdeetDotsUI) return window.AdeetDotsUI.renderComputerUseTab(body, apiJson);
    if (activeTab === 'universal' && window.AdeetUniversalControlUI) return window.AdeetUniversalControlUI.renderUniversalControlTab(body, apiJson);
    if (activeTab === 'ig_studio' && window.AdeetAdvancedUI) return window.AdeetAdvancedUI.renderInstagramStudioTab(body, apiJson);
    if (activeTab === 'smart_home' && window.AdeetAdvancedUI) return window.AdeetAdvancedUI.renderSmartHomeTab(body, apiJson);
    if (activeTab === 'automation' && window.AdeetAdvancedUI) return window.AdeetAdvancedUI.renderAutomationCenterTab(body, apiJson);
    if (activeTab === 'approvals' && window.AdeetAdvancedUI) return window.AdeetAdvancedUI.renderApprovalCenterTab(body, apiJson);
    if (activeTab === 'gmail') return renderGmailTab(body);
    if (activeTab === 'publish') return renderPublishTab(body);
    if (activeTab === 'video') return renderVideoTab(body);
    if (activeTab === 'browse') return renderBrowseTab(body);
    if (activeTab === 'agents') return renderAgentsAndDevTab(body);
    if (activeTab === 'workspaces') return renderWorkspacesAndSystemTab(body);
    if (activeTab === 'memory_brief') return renderMemoryAndBriefingTab(body);
    if (activeTab === 'plugins_pair') return renderPluginsAndPairingTab(body);
    if (activeTab === 'android') return renderAndroidTab(body);
    if (activeTab === 'devices') return renderDevicesAndOwnerTab(body);
  }

  async function renderSocialTab(body) {
    const data = await apiJson('/api/integrations/platforms');
    if (data.status !== 'success') {
      const isAuthErr = data.code === 'AUTH_REQUIRED' || data._http === 401;
      const badgeLabel = isAuthErr ? 'Sign In Required' : 'Backend Needed';
      const defaults = [
        { display_name: 'Gmail', platform: 'gmail', eligibility_note: 'Official Google OAuth 2.0 Gmail REST API.' },
        { display_name: 'YouTube', platform: 'youtube', eligibility_note: 'Official YouTube Data v3 & Analytics OAuth API.' },
        { display_name: 'Instagram', platform: 'instagram', eligibility_note: 'Meta Graph API for Professional (Business/Creator) accounts.' },
        { display_name: 'Reddit', platform: 'reddit', eligibility_note: 'Official Reddit OAuth REST API.' },
      ];
      body.innerHTML = `
        <div class="adeet-glass-card" style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px">
          <div><b>${isAuthErr ? 'Session Authentication Needed' : 'Integration Status Unavailable'}</b><div style="font-size:12px;color:var(--mute)">${esc(data.message || 'Sign in to Adeet AI and verify Backend URL above to manage OAuth accounts.')}</div></div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            ${isAuthErr && isNativeAndroid ? `<button type="button" class="adeet-btn primary" id="btnSocialSignInNow">Sign In / Refresh Session</button>` : ''}
            <button type="button" class="adeet-btn" id="btnSocialRetryAll">Retry Status Check</button>
          </div>
        </div>
        <div class="adeet-grid-2">${defaults.map(p => `
        <div class="adeet-glass-card">
          <div style="display:flex;justify-content:space-between;align-items:center"><b>${p.display_name}</b><span class="adeet-badge warn">${badgeLabel}</span></div>
          <p style="font-size:12.5px;color:var(--mute);margin:6px 0">${p.eligibility_note}</p>
          <div style="font-size:12px;color:var(--mute)">${esc(data.message || 'Sign in to Adeet AI and verify Backend URL above to manage OAuth accounts.')}</div>
        </div>`).join('')}</div>`;
      const rBtn = document.getElementById('btnSocialRetryAll');
      if (rBtn) rBtn.onclick = async () => { await checkBackendHealth(true); renderSocialTab(body); };
      const sBtn = document.getElementById('btnSocialSignInNow');
      if (sBtn) sBtn.onclick = () => {
        closeSuite();
        if (typeof window.openAuthScreen === 'function') window.openAuthScreen('signin', 'Sign in once to refresh your Adeet AI session.', true);
      };
      return;
    }
    const platformsList = data.platforms || [];
    const connectedPlats = platformsList.filter(p => Number(p.connected_count || 0) > 0).length;
    const totalAccts = platformsList.reduce((acc, p) => acc + Number(p.connected_count || 0), 0);
    const configuredPlats = platformsList.filter(p => Boolean(p.oauth_configured)).length;
    body.innerHTML = `
      <div class="adeet-glass-card" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px">
        <div style="font-size:12.5px">
          <b>Adeet AI Session Verified · Connected Accounts:</b>
          <span>${connectedPlats}/${platformsList.length} platforms connected · ${totalAccts} account(s) · ${configuredPlats}/${platformsList.length} OAuth clients ready</span>
          <div style="font-size:11.5px;color:var(--mute);margin-top:4px">Signing in to Adeet AI only authenticates your app session. Gmail, YouTube, Instagram, and Reddit each require separate official OAuth / Meta consent.</div>
        </div>
        <button type="button" class="adeet-btn" id="btnSocialRefresh">Refresh Status</button>
      </div>
      <div class="adeet-grid-2">${platformsList.map(p => {
        const isConfigured = Boolean(p.oauth_configured);
        const count = Number(p.connected_count || 0);
        const st = p.connection_status || (!isConfigured ? 'not_configured' : (count > 0 ? 'connected' : 'disconnected'));
        const badgeCls = st === 'connected' ? 'ok' : (st === 'not_configured' ? 'warn' : '');
        const badgeTxt = st === 'connected' ? `Connected (${count})` : (st === 'not_configured' ? 'Not Configured' : 'Disconnected');
        const missingList = Array.isArray(p.missing_config) && p.missing_config.length ? p.missing_config : (Array.isArray(p.required_env_vars) ? p.required_env_vars : []);
        return `
      <div class="adeet-glass-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
          <b>${esc(p.display_name)}</b>
          <span class="adeet-badge ${badgeCls}">${esc(badgeTxt)}</span>
        </div>
        <p style="font-size:12.5px;color:var(--mute);margin:6px 0">${esc(p.eligibility_note)}</p>
        <div style="font-size:11.5px;color:var(--mute);margin-bottom:8px;line-height:1.45">
          OAuth Client: ${isConfigured
            ? '<span class="adeet-badge ok">Configured</span>'
            : `<span class="adeet-badge warn">Server Env Required</span>` + (missingList.length ? `<div style="margin-top:4px;overflow-wrap:anywhere">Missing: ${esc(missingList.join(' · '))}</div>` : '')}
        </div>
        <div style="display:flex;flex-direction:column;gap:6px;margin-bottom:10px">
          ${(p.accounts || []).map(a => `
            <div class="adeet-acct-row">
              <span class="adeet-acct-label">${esc(a.account_label)}</span>
              <span style="display:flex;gap:4px;flex-wrap:wrap;flex:none">
                <button type="button" class="adeet-btn" data-sync="${esc(a.id)}">Sync</button>
                <button type="button" class="adeet-btn danger" data-disc="${esc(a.id)}">Disconnect</button>
              </span>
            </div>
          `).join('')}
        </div>
        <div id="oauthMsg_${esc(p.platform)}" style="font-size:12px;color:var(--mute);margin-bottom:8px;overflow-wrap:anywhere"></div>
        <button type="button" class="adeet-btn ${isConfigured ? 'primary' : ''}" data-connect="${esc(p.platform)}">${isConfigured ? `Connect ${esc(p.display_name)} (Official OAuth)` : `${esc(p.display_name)} Setup Needed`}</button>
      </div>`;
      }).join('')}</div>`;
    const refBtn = document.getElementById('btnSocialRefresh');
    if (refBtn) refBtn.onclick = async () => { refBtn.disabled = true; refBtn.textContent = 'Checking...'; await checkBackendHealth(true); renderSocialTab(body); };
    body.querySelectorAll('[data-connect]').forEach(btn => {
      btn.onclick = async () => {
        const pid = btn.getAttribute('data-connect');
        const msgBox = document.getElementById('oauthMsg_' + pid);
        if (msgBox) msgBox.textContent = 'Starting official OAuth flow...';
        const res = await apiJson(`/api/integrations/${pid}/connect`, { method: 'POST', body: '{}' });
        if (res.status === 'success' && res.auth_url) {
          pendingOAuthPlatform = pid;
          if (isNativeAndroid && window.AdeetNative && window.AdeetNative.openOAuthBrowser && window.AdeetNative.openOAuthBrowser(res.auth_url)) {
            if (msgBox) msgBox.textContent = 'Complete authorization in the Custom Tab browser, then return here to refresh.';
          } else {
            if (msgBox) msgBox.textContent = 'Complete sign-in in the browser window, then return here.';
            window.open(res.auth_url, '_blank');
          }
        } else {
          if (msgBox) msgBox.textContent = res.message || 'OAuth start failed.';
        }
      };
    });
    body.querySelectorAll('[data-sync]').forEach(btn => {
      btn.onclick = async () => {
        const res = await apiJson(`/api/integrations/accounts/${btn.getAttribute('data-sync')}/sync`, { method: 'POST', body: '{}' });
        alert(res.status === 'success' ? 'Synced profile.' : (res.message || 'Sync failed'));
        renderSocialTab(body);
      };
    });
    body.querySelectorAll('[data-disc]').forEach(btn => {
      btn.onclick = async () => {
        if (!confirm('Disconnect this account?')) return;
        await apiJson(`/api/integrations/accounts/${btn.getAttribute('data-disc')}/disconnect`, { method: 'DELETE' });
        renderSocialTab(body);
      };
    });
  }

  async function renderGmailTab(body) {
    const res = await apiJson('/api/gmail/messages?folder=INBOX&max=10');
    body.innerHTML = `
      <div class="adeet-glass-card">
        <b>Compose & Confirm Send (Explicit Confirmation Required)</b>
        <input id="gmTo" class="adeet-field" placeholder="Recipient email">
        <input id="gmSubj" class="adeet-field" placeholder="Subject">
        <textarea id="gmBody" class="adeet-field" rows="3" placeholder="Message body"></textarea>
        <div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap">
          <button type="button" class="adeet-btn" id="btnGmDraft">Save Gmail Draft</button>
          <button type="button" class="adeet-btn primary" id="btnGmPreviewSend">Preview & Send</button>
        </div>
        <div id="gmOut" style="font-size:12.5px;margin-top:8px"></div>
      </div>
      <div class="adeet-glass-card">
        <b>Inbox</b>
        ${res.status === 'success'
          ? (res.messages || []).map(m => `<div style="padding:8px 0;border-bottom:1px solid var(--glass-border)"><b>${esc(m.subject)}</b><div style="font-size:12px;color:var(--mute)">${esc(m.from)} · ${esc(m.date)}</div><div style="font-size:12.5px">${esc(m.snippet)}</div></div>`).join('')
          : `<p style="font-size:13px;color:var(--mute)">${esc(res.message || 'Connect Gmail via OAuth to load inbox.')}</p>`}
      </div>`;
    document.getElementById('btnGmDraft').onclick = async () => {
      const r = await apiJson('/api/gmail/drafts', { method: 'POST', body: JSON.stringify({ to: document.getElementById('gmTo').value, subject: document.getElementById('gmSubj').value, body: document.getElementById('gmBody').value }) });
      document.getElementById('gmOut').textContent = r.message || r.status;
    };
    document.getElementById('btnGmPreviewSend').onclick = async () => {
      const payload = { to: document.getElementById('gmTo').value, subject: document.getElementById('gmSubj').value, body: document.getElementById('gmBody').value, confirmed: false };
      const prev = await apiJson('/api/gmail/send', { method: 'POST', body: JSON.stringify(payload) });
      if (prev.requires_confirmation && confirm(`Send email from ${prev.preview.from_account} to ${prev.preview.to}\nSubject: ${prev.preview.subject}?`)) {
        const sent = await apiJson('/api/gmail/send', { method: 'POST', body: JSON.stringify(Object.assign({}, payload, { confirmed: true })) });
        document.getElementById('gmOut').textContent = sent.message || sent.status;
      } else {
        document.getElementById('gmOut').textContent = prev.message || 'Cancelled.';
      }
    };
  }

  async function renderPublishTab(body) {
    const hist = await apiJson('/api/publishing/drafts');
    body.innerHTML = `
      <div class="adeet-glass-card">
        <b>Create Multi-Platform Draft (YouTube · Instagram · Reddit)</b>
        <input id="pubTitle" class="adeet-field" placeholder="Title">
        <textarea id="pubCap" class="adeet-field" rows="3" placeholder="Caption / Description / Body"></textarea>
        <div class="adeet-grid-2">
          <input id="pubMediaPath" class="adeet-field" placeholder="Local video/image path (for YouTube)">
          <input id="pubMediaUrl" class="adeet-field" placeholder="Public HTTPS media URL (for Instagram/Reddit link)">
          <input id="pubSubreddit" class="adeet-field" placeholder="Subreddit (e.g. python)">
          <input id="pubTags" class="adeet-field" placeholder="Tags comma-separated (e.g. AI, Coding)">
        </div>
        <div style="display:flex;gap:8px;align-items:center;margin-top:8px;flex-wrap:wrap">
          <label style="font-size:12.5px"><input type="checkbox" id="pubIsShort"> Format as Short / Reel</label>
          <button type="button" class="adeet-btn primary" id="btnSavePubDraft">Adapt & Save Draft</button>
        </div>
      </div>
      <div class="adeet-glass-card">
        <b>Drafts & Separate Platform Confirmations</b>
        ${(hist.drafts || []).map(d => `
          <div style="padding:10px 0;border-bottom:1px solid var(--glass-border)">
            <div><b>${esc(d.title)}</b> <span class="adeet-badge">${esc(d.status)}</span></div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
              ${(d.target_platforms || []).map(p => `<button type="button" class="adeet-btn" data-pub-draft="${esc(d.id)}" data-pub-plat="${esc(p)}">Confirm & Publish ${esc(p.toUpperCase())}</button>`).join('')}
            </div>
            <div style="font-size:11.5px;color:var(--mute);margin-top:4px">${(d.jobs || []).map(j => `${esc(j.platform)}: ${esc(j.status)} ${j.external_post_id ? '(' + esc(j.external_post_id) + ')' : ''}`).join(' | ')}</div>
          </div>
        `).join('') || '<p style="font-size:12.5px;color:var(--mute)">No drafts yet.</p>'}
      </div>`;
    document.getElementById('btnSavePubDraft').onclick = async () => {
      await apiJson('/api/publishing/drafts', {
        method: 'POST',
        body: JSON.stringify({
          title: document.getElementById('pubTitle').value,
          base_caption: document.getElementById('pubCap').value,
          media_path: document.getElementById('pubMediaPath').value,
          media_url: document.getElementById('pubMediaUrl').value,
          subreddit: document.getElementById('pubSubreddit').value,
          tags: document.getElementById('pubTags').value.split(',').map(x => x.trim()).filter(Boolean),
          is_short: document.getElementById('pubIsShort').checked,
          target_platforms: ['youtube', 'instagram', 'reddit'],
        })
      });
      renderPublishTab(body);
    };
    body.querySelectorAll('[data-pub-draft]').forEach(btn => {
      btn.onclick = async () => {
        const did = btn.getAttribute('data-pub-draft');
        const plat = btn.getAttribute('data-pub-plat');
        const prev = await apiJson('/api/publishing/publish', { method: 'POST', body: JSON.stringify({ draft_id: did, platform: plat, confirmed: false }) });
        if (prev.status === 'already_published') { alert(prev.message); return; }
        if (!confirm(`Confirm publishing to ${plat.toUpperCase()}?\n\n${JSON.stringify(prev.preview || {}, null, 2)}`)) return;
        const done = await apiJson('/api/publishing/publish', { method: 'POST', body: JSON.stringify({ draft_id: did, platform: plat, confirmed: true }) });
        alert(done.status === 'success' ? `Published (${done.video_id || done.id})` : (done.message || 'Failed'));
        renderPublishTab(body);
      };
    });
  }

  async function renderVideoTab(body) {
    const caps = await apiJson('/api/video/capabilities');
    body.innerHTML = `
      <div class="adeet-glass-card">
        <b>AI Video Editing Studio</b>
        <div style="font-size:12px;color:var(--mute);margin-bottom:8px">Engine: ${caps.ffmpeg_available ? 'FFmpeg Ready' : (isNativeAndroid ? 'Android On-Device MediaMuxer Trim + Server FFmpeg' : 'Install FFmpeg on workstation to render exports')}</div>
        <input id="vidPath" class="adeet-field" placeholder="Video file path on disk">
        <div class="adeet-grid-2">
          <input id="vidStart" class="adeet-field" type="number" step="0.5" placeholder="Trim Start (sec)">
          <input id="vidEnd" class="adeet-field" type="number" step="0.5" placeholder="Trim End (sec)">
          <select id="vidAspect" class="adeet-field"><option value="16:9">16:9 Landscape</option><option value="9:16">9:16 Shorts/Reels</option><option value="1:1">1:1 Square</option><option value="4:5">4:5 Portrait</option></select>
          <select id="vidQuality" class="adeet-field"><option value="1080p">1080p High</option><option value="720p">720p Standard</option><option value="480p">480p Fast</option></select>
          <input id="vidText" class="adeet-field" placeholder="Text overlay">
          <input id="vidTopic" class="adeet-field" placeholder="Topic / Script notes for AI Assistant">
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
          <button type="button" class="adeet-btn" id="btnVidProbe">Probe Video</button>
          <button type="button" class="adeet-btn" id="btnVidAi">AI Highlights & Titles</button>
          <button type="button" class="adeet-btn primary" id="btnVidExport">Export Video</button>
        </div>
        <div id="vidOut" style="font-size:12.5px;margin-top:10px;white-space:pre-wrap"></div>
      </div>`;
    document.getElementById('btnVidProbe').onclick = async () => {
      const p = document.getElementById('vidPath').value;
      const r = isNativeAndroid && window.AdeetNative.probeLocalVideo
        ? JSON.parse(window.AdeetNative.probeLocalVideo(p))
        : await apiJson('/api/video/probe', { method: 'POST', body: JSON.stringify({ video_path: p }) });
      document.getElementById('vidOut').textContent = JSON.stringify(r, null, 2);
    };
    document.getElementById('btnVidAi').onclick = async () => {
      const r = await apiJson('/api/video/ai_suggest', { method: 'POST', body: JSON.stringify({ video_path: document.getElementById('vidPath').value, topic: document.getElementById('vidTopic').value }) });
      document.getElementById('vidOut').textContent = JSON.stringify(r, null, 2);
    };
    document.getElementById('btnVidExport').onclick = async () => {
      const p = document.getElementById('vidPath').value;
      if (isNativeAndroid && window.AdeetNative.startLocalVideoTrim && !caps.ffmpeg_available) {
        const sMs = Math.round(parseFloat(document.getElementById('vidStart').value || '0') * 1000);
        const eMs = Math.round(parseFloat(document.getElementById('vidEnd').value || '0') * 1000);
        const r = JSON.parse(window.AdeetNative.startLocalVideoTrim(currentOwnerKey(), p, sMs, eMs));
        document.getElementById('vidOut').textContent = JSON.stringify(r, null, 2);
        return;
      }
      const r = await apiJson('/api/video/export', {
        method: 'POST',
        body: JSON.stringify({
          input_path: p,
          trim_start: document.getElementById('vidStart').value || null,
          trim_end: document.getElementById('vidEnd').value || null,
          aspect_ratio: document.getElementById('vidAspect').value,
          quality: document.getElementById('vidQuality').value,
          text_overlay: document.getElementById('vidText').value,
        })
      });
      document.getElementById('vidOut').textContent = JSON.stringify(r, null, 2);
    };
  }

  async function renderBrowseTab(body) {
    const h = backendState.health || {};
    const obscuraReady = Boolean((h.services && h.services.obscura_browser) || (h.obscura && h.obscura.installed));
    const obscuraVer = (h.obscura && h.obscura.version) ? h.obscura.version : 'MCP stdio';
    const obscuraBadge = backendState.status === 'connected'
      ? (obscuraReady ? `<span class="adeet-badge ok">Obscura MCP Online (${esc(obscuraVer)})</span>` : `<span class="adeet-badge bad">Obscura Unavailable on Server</span>`)
      : `<span class="adeet-badge warn">${isNativeAndroid ? 'Connect Backend for Obscura MCP' : 'Backend Offline'}</span>`;
    body.innerHTML = `
      <div class="adeet-glass-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px">
          <b>Real-Time Web Browsing &amp; Obscura Browser Agent</b>
          <span id="brwObscuraBadge">${obscuraBadge}</span>
        </div>
        <input id="brwQuery" class="adeet-field" placeholder="Search current topic or paste https:// URL">
        <div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap">
          <button type="button" class="adeet-btn primary" id="btnBrwGo">Browse Live</button>
          <button type="button" class="adeet-btn danger" id="btnBrwStop">Stop Browsing</button>
          <button type="button" class="adeet-btn" id="btnBrwObscura">Run via Obscura MCP Agent</button>
        </div>
        <div id="brwRes" style="margin-top:12px"></div>
      </div>`;
    document.getElementById('btnBrwGo').onclick = async () => {
      const val = document.getElementById('brwQuery').value.trim();
      const box = document.getElementById('brwRes');
      if (!val) { box.textContent = 'Enter a query or public URL.'; return; }
      box.textContent = 'Browsing live sources...';
      if (isNativeAndroid && backendState.status === 'offline') {
        if (/^https?:\/\//i.test(val) && window.AdeetNative.browseIsolatedUrl) {
          const r = JSON.parse(window.AdeetNative.browseIsolatedUrl(currentOwnerKey() || 'local_user', val));
          box.innerHTML = `<div class="adeet-badge ${r.status === 'SUCCESS' ? 'ok' : 'bad'}">${esc(r.status)}</div><h4>${esc(r.title || val)}</h4><div style="white-space:pre-wrap;font-size:12.5px">${esc(r.excerpt || r.message)}</div>`;
          return;
        }
        if (window.AdeetNative.searchWebLive) {
          const r = JSON.parse(window.AdeetNative.searchWebLive(val, 4));
          box.innerHTML = (r.results || []).map(x => `<div style="padding:6px 0;border-bottom:1px solid var(--glass-border)"><a href="${esc(x.url)}" target="_blank" style="color:var(--acc)">${esc(x.title)}</a><div style="font-size:12px;color:var(--mute)">${esc(x.snippet || x.url)}</div></div>`).join('') || esc(r.message || 'Live search returned no items.');
          return;
        }
      }
      const payload = /^https?:\/\//i.test(val) ? { url: val } : { query: val, max_sources: 3 };
      const r = await apiJson('/api/browse/live', { method: 'POST', body: JSON.stringify(payload) });
      browseSessionId = r.session_id || '';
      if (r.status !== 'success') {
        box.innerHTML = `<span class="adeet-badge bad">${esc(r.status)}</span> <p>${esc(r.message)}</p>`;
        return;
      }
      box.innerHTML = `<div style="margin-bottom:10px;white-space:pre-wrap">${esc(r.summary)}</div>` +
        (r.sources || []).map(s => `
          <div style="padding:8px 0;border-top:1px solid var(--glass-border);font-size:12.5px">
            <a href="${esc(s.url)}" target="_blank" rel="noopener" style="color:var(--acc);font-weight:600">${esc(s.title)}</a>
            ${s.is_outdated ? '<span class="adeet-badge warn">Outdated</span>' : `<span class="adeet-badge ok">${esc(s.freshness || 'checked')}</span>`}
            <div style="color:var(--mute);font-size:11.5px">${esc(s.published_at || 'Unknown date')} · ${esc(s.url)}</div>
          </div>`).join('');
    };
    if (document.getElementById('btnBrwObscura')) {
      document.getElementById('btnBrwObscura').onclick = async () => {
        const val = document.getElementById('brwQuery').value.trim();
        const box = document.getElementById('brwRes');
        box.textContent = 'Running Obscura MCP browser task...';
        const r = await apiJson('/api/agent/browser/run', { method: 'POST', body: JSON.stringify({ url: /^https?:\/\//i.test(val) ? val : 'https://www.youtube.com', task: val }) });
        box.innerHTML = `<pre style="white-space:pre-wrap;font-size:12px">${esc(JSON.stringify(r, null, 2))}</pre>`;
      };
    }
    document.getElementById('btnBrwStop').onclick = async () => {
      if (browseSessionId) await apiJson('/api/browse/stop/' + encodeURIComponent(browseSessionId), { method: 'POST', body: '{}' });
    };
  }

  function renderAndroidTab(body) {
    const ok = currentOwnerKey();
    const tasks = JSON.parse(window.AdeetNative.getUserTasks ? window.AdeetNative.getUserTasks(ok, true) : '[]');
    const perms = JSON.parse(window.AdeetNative.getGuidedPermissionsChecklistJson ? window.AdeetNative.getGuidedPermissionsChecklistJson(ok) : '[]');
    const brSt = JSON.parse(window.AdeetNative.getBrowserEngineStatus ? window.AdeetNative.getBrowserEngineStatus(ok) : '{}');
    body.innerHTML = `
      <div class="adeet-glass-card">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
          <b>Android Task Queue & Emergency Controls</b>
          <span style="display:flex;gap:6px">
            <button type="button" class="adeet-btn" id="btnOrbToggle">${window.AdeetNative.isFloatingOrbActive && window.AdeetNative.isFloatingOrbActive() ? 'Hide' : 'Show'} Floating Orb</button>
            <button type="button" class="adeet-btn danger" id="btnEmergStop">Emergency Stop</button>
          </span>
        </div>
        <div style="margin-top:8px">
          ${tasks.map(t => `
            <div style="padding:8px 0;border-bottom:1px solid var(--glass-border);font-size:12.5px">
              <b>${esc(t.title)}</b> <span class="adeet-badge">${esc(t.state)}</span>
              <div style="color:var(--mute)">${esc(t.current_app)} ${esc(t.current_action)} ${esc(t.error_message || t.summary)}</div>
              ${t.state === 'awaiting_confirmation' ? `<button type="button" class="adeet-btn primary" data-conf-task="${esc(t.id)}" data-conf-step="${t.current_step}">Approve Sensitive Step</button>` : ''}
              ${(t.state === 'running' || t.state === 'queued') ? `<button type="button" class="adeet-btn danger" data-can-task="${esc(t.id)}">Cancel</button>` : ''}
            </div>`).join('') || '<p style="font-size:12.5px;color:var(--mute)">No queued or recent tasks for this account.</p>'}
        </div>
      </div>
      <div class="adeet-glass-card">
        <b>Isolated Background Browser (Separate from Chrome)</b>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          <button type="button" class="adeet-btn" id="btnBrEnable">${brSt.enabled ? 'Disable' : 'Enable'} Engine</button>
          <button type="button" class="adeet-btn" id="btnBrPause">${brSt.paused ? 'Resume' : 'Pause'} Engine</button>
          <button type="button" class="adeet-btn danger" id="btnBrClear">Clear Isolated Session Now</button>
        </div>
      </div>
      <div class="adeet-glass-card">
        <b>Guided Permission Setup (Revoking one keeps all others running)</b>
        ${perms.map(p => `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:8px 0;border-bottom:1px solid var(--glass-border);font-size:12.5px">
            <div><b>${esc(p.title)}</b> <span class="adeet-badge ${p.granted ? 'ok' : 'warn'}">${p.granted ? 'Granted' : 'Needs Approval'}</span><div style="color:var(--mute);font-size:11.5px">${esc(p.explanation)}</div></div>
            ${p.granted ? '' : `<button type="button" class="adeet-btn primary" data-perm="${esc(p.key)}">Open Setting</button>`}
          </div>`).join('')}
      </div>`;
    document.getElementById('btnEmergStop').onclick = () => { window.AdeetNative.emergencyStopAutomation(); renderAndroidTab(body); };
    document.getElementById('btnOrbToggle').onclick = () => {
      if (window.AdeetNative.isFloatingOrbActive && window.AdeetNative.isFloatingOrbActive()) window.AdeetNative.hideFloatingOverlay();
      else if (window.AdeetNative.showFloatingOrb) window.AdeetNative.showFloatingOrb('IDLE', 'Adeet Orb Ready');
      setTimeout(() => renderAndroidTab(body), 180);
    };
    document.getElementById('btnBrEnable').onclick = () => { window.AdeetNative.setBrowserEngineEnabled(!brSt.enabled); renderAndroidTab(body); };
    document.getElementById('btnBrPause').onclick = () => { window.AdeetNative.setBrowserEnginePaused(!brSt.paused); renderAndroidTab(body); };
    document.getElementById('btnBrClear').onclick = () => { window.AdeetNative.closeIsolatedBrowserSession(ok); alert('Isolated session cleared.'); };
    body.querySelectorAll('[data-perm]').forEach(b => b.onclick = () => window.AdeetNative.openSpecificPermissionScreen(b.getAttribute('data-perm')));
    body.querySelectorAll('[data-can-task]').forEach(b => b.onclick = () => { window.AdeetNative.cancelAssistantTask(ok, b.getAttribute('data-can-task')); renderAndroidTab(body); });
    body.querySelectorAll('[data-conf-task]').forEach(b => b.onclick = () => { window.AdeetNative.confirmAssistantTaskStep(ok, b.getAttribute('data-conf-task'), Number(b.getAttribute('data-conf-step')), true); renderAndroidTab(body); });
  }

  async function renderDevicesAndOwnerTab(body) {
    const sessRes = await apiJson('/api/auth/sessions');
    const ownSt = await apiJson('/api/owner/auth/status');
    let html = `
      <div class="adeet-glass-card">
        <b>Active Devices & Sessions</b>
        ${sessRes.status === 'success'
          ? (sessRes.sessions || []).map(s => `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:8px 0;border-bottom:1px solid var(--glass-border);font-size:12.5px">
              <div><b>${esc(s.device_name)}</b> (${esc(s.platform)}) ${s.is_current ? '<span class="adeet-badge ok">Current</span>' : ''}<div style="color:var(--mute);font-size:11.5px">${esc(s.approx_location)} · Last active: ${esc(s.last_used_at || s.created_at)}</div></div>
              <button type="button" class="adeet-btn danger" data-rev-sid="${esc(s.session_id)}" data-rev-dev="${esc(s.device_id)}">Revoke</button>
            </div>`).join('')
          : `<p style="font-size:12.5px;color:var(--mute)">${esc(sessRes.message || 'Sign in to inspect your devices.')}</p>`}
      </div>`;

    if (ownSt.status === 'success') {
      html += `
        <div class="adeet-glass-card">
          <b>Owner Administration & Security (Step-Up OTP Required · 7-Day Window)</b>
          <div style="font-size:12.5px;margin:6px 0">Trusted Owner Session: <span class="adeet-badge ${ownSt.owner_session_trusted ? 'ok' : 'warn'}">${ownSt.owner_session_trusted ? 'Verified until ' + esc(ownSt.trusted_until) : 'Step-Up OTP Required'}</span> · Unused Recovery Codes: ${ownSt.unused_recovery_codes}</div>
          ${!ownSt.owner_session_trusted ? `
            <div class="adeet-grid-2">
              <input id="ownPwd" type="password" class="adeet-field" placeholder="Owner Password">
              <select id="ownChan" class="adeet-field"><option value="email">Email OTP (${esc(ownSt.channels.email.masked)})</option><option value="sms">SMS OTP (${esc(ownSt.channels.sms.masked || 'Not set')})</option></select>
            </div>
            <div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap">
              <button type="button" class="adeet-btn primary" id="btnOwnOtpReq">Request Owner OTP</button>
              <input id="ownOtpCode" class="adeet-field" style="max-width:160px;margin-top:0" placeholder="6-digit OTP">
              <button type="button" class="adeet-btn" id="btnOwnOtpVer">Verify OTP</button>
              <button type="button" class="adeet-btn" id="btnOwnRecUse">Use Recovery Code</button>
            </div>` : `
            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
              <button type="button" class="adeet-btn primary" id="btnLoadOwnerDash">Open Owner Dashboard</button>
              <button type="button" class="adeet-btn" id="btnRegenRecCodes">Regenerate 5 Recovery Codes</button>
              <button type="button" class="adeet-btn danger" id="btnOwnerKillAll">Global Emergency Stop</button>
            </div>
            <div id="ownerDashBox" style="margin-top:12px"></div>`}
        </div>`;
    }
    body.innerHTML = html;

    body.querySelectorAll('[data-rev-sid]').forEach(btn => {
      btn.onclick = async () => {
        await apiJson('/api/auth/sessions/revoke', { method: 'POST', body: JSON.stringify({ session_id: btn.getAttribute('data-rev-sid'), device_id: btn.getAttribute('data-rev-dev') }) });
        renderDevicesAndOwnerTab(body);
      };
    });

    if (document.getElementById('btnOwnOtpReq')) {
      let pendingChal = '';
      document.getElementById('btnOwnOtpReq').onclick = async () => {
        const r = await apiJson('/api/owner/auth/otp/request', { method: 'POST', body: JSON.stringify({ password: document.getElementById('ownPwd').value, channel: document.getElementById('ownChan').value }) });
        pendingChal = r.challenge_id || '';
        alert(r.status === 'otp_sent' ? `OTP sent to ${r.masked_target}` : (r.message || 'OTP request failed'));
      };
      document.getElementById('btnOwnOtpVer').onclick = async () => {
        const r = await apiJson('/api/owner/auth/otp/verify', { method: 'POST', body: JSON.stringify({ challenge_id: pendingChal, otp_code: document.getElementById('ownOtpCode').value }) });
        alert(r.status === 'success' ? 'Owner verified for up to 7 days.' : (r.message || 'Invalid OTP'));
        renderDevicesAndOwnerTab(body);
      };
      document.getElementById('btnOwnRecUse').onclick = async () => {
        const rc = prompt('Enter single-use backup recovery code:');
        if (!rc) return;
        const r = await apiJson('/api/owner/auth/recovery/verify', { method: 'POST', body: JSON.stringify({ recovery_code: rc }) });
        alert(r.message || r.status);
        renderDevicesAndOwnerTab(body);
      };
    }

    if (document.getElementById('btnLoadOwnerDash')) {
      document.getElementById('btnLoadOwnerDash').onclick = async () => {
        const d = await apiJson('/api/owner/dashboard');
        const box = document.getElementById('ownerDashBox');
        if (d.status !== 'success') { box.textContent = d.message || 'Failed'; return; }
        box.innerHTML = `
          <div style="font-size:12px;color:var(--mute);margin-bottom:8px">${esc(d.privacy_notice)}</div>
          <div style="margin-bottom:10px"><b>Stats:</b> Users ${d.stats.total_users} · Active ${d.stats.active_users} · Chats ${d.stats.total_conversations} · DB ${d.stats.database_size_mb} MB</div>
          <div style="margin-bottom:10px"><b>Broadcast Center (Auto-Expires 24h After Publish)</b>
            <div class="adeet-grid-2">
              <input id="bcTitle" class="adeet-field" placeholder="Announcement title">
              <select id="bcPrio" class="adeet-field"><option value="normal">Normal Announcement</option><option value="priority">Priority Announcement</option></select>
            </div>
            <textarea id="bcBody" class="adeet-field" rows="2" placeholder="Read-only announcement message"></textarea>
            <input id="bcSched" class="adeet-field" placeholder="Optional UTC schedule YYYY-MM-DD HH:MM:SS (leave blank for immediate)">
            <button type="button" class="adeet-btn primary" id="btnSendBcast" style="margin-top:6px">Publish / Schedule Broadcast</button>
          </div>
          <div><b>Recent Metadata Alerts:</b> ${(d.alerts || []).slice(0, 8).map(a => `<div style="font-size:12px;padding:4px 0;border-bottom:1px solid var(--glass-border)">[${esc(a.severity)}] ${esc(a.title)} · ${esc(a.created_at)}</div>`).join('')}</div>`;
        document.getElementById('btnSendBcast').onclick = async () => {
          const r = await apiJson('/api/owner/broadcasts', { method: 'POST', body: JSON.stringify({ title: document.getElementById('bcTitle').value, body: document.getElementById('bcBody').value, priority: document.getElementById('bcPrio').value, scheduled_for: document.getElementById('bcSched').value || null }) });
          alert(r.status === 'success' ? 'Broadcast saved.' : (r.message || 'Failed'));
          loadActiveBroadcasts();
          document.getElementById('btnLoadOwnerDash').click();
        };
      };
      document.getElementById('btnRegenRecCodes').onclick = async () => {
        const pw = prompt('Confirm Owner password to regenerate 5 one-time codes (invalidates old unused codes):');
        if (!pw) return;
        const r = await apiJson('/api/owner/auth/recovery_codes/regenerate', { method: 'POST', body: JSON.stringify({ password: pw }) });
        if (r.status === 'success') alert('SAVE THESE CODES NOW (shown ONCE ONLY):\n\n' + (r.codes || []).join('\n'));
        else alert(r.message || 'Failed');
      };
      document.getElementById('btnOwnerKillAll').onclick = async () => {
        const r = await apiJson('/api/owner/emergency_stop', { method: 'POST', body: '{}' });
        alert(r.message || r.status);
      };
    }
  }

  async function loadActiveBroadcasts() {
    const strip = document.getElementById('adeetBroadcastStrip');
    if (!strip) return;
    const res = await apiJson('/api/broadcasts/active').catch(() => null);
    if (!res || res.status !== 'success' || !(res.broadcasts || []).length) {
      strip.classList.add('hidden');
      strip.innerHTML = '';
      return;
    }
    strip.classList.remove('hidden');
    strip.innerHTML = res.broadcasts.slice(0, 3).map(b => `
      <div class="adeet-bcast-card ${b.priority === 'priority' ? 'priority' : ''}">
        <div><b>${esc(b.title)}</b> — <span>${esc(b.body)}</span> <span style="font-size:11px;color:var(--mute)">(Expires UTC: ${esc(b.expires_at)})</span></div>
        <button type="button" class="adeet-btn" onclick="this.parentElement.remove()">Hide</button>
      </div>`).join('');
  }

  async function renderAgentsAndDevTab(body) {
    const [tasksR, gitR] = await Promise.all([
      apiJson('/api/agent/tasks'),
      apiJson('/api/dev/git'),
    ]);
    const tasks = tasksR.tasks || [];
    body.innerHTML = `
      <div class="adeet-glass-card">
        <b>Background Agent Launcher &amp; Checkpoints</b>
        <div class="adeet-grid-2" style="margin-top:6px">
          <input id="agTaskGoal" class="adeet-field" placeholder="Describe task for specialized agent">
          <select id="agTaskRole" class="adeet-field">
            <option value="general">General Assistant Agent</option>
            <option value="coding">Coding Engineer Agent</option>
            <option value="research">Research &amp; Citation Agent</option>
          </select>
        </div>
        <div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap">
          <button type="button" class="adeet-btn primary" id="btnSubmitBgAgent">Run in Background</button>
          <button type="button" class="adeet-btn" id="btnResTopic">Run Structured Research Report</button>
        </div>
        <div id="agResOut" style="margin-top:8px;font-size:12.5px"></div>
        <div style="margin-top:10px">
          ${tasks.length ? tasks.slice(0, 8).map(t => `
            <div class="adeet-acct-row" style="margin-top:6px">
              <div class="adeet-acct-label">
                <b>${esc(t.name)}</b> <span class="adeet-badge">${esc(t.role || 'general')}</span> <span class="adeet-badge ok">${esc(t.status)} (${t.progress_pct || 0}%)</span>
                <div style="font-size:11.5px;color:var(--mute)">${esc(t.checkpoint_note || t.error || '')}</div>
              </div>
              <span style="display:flex;gap:4px;flex-wrap:wrap">
                <button type="button" class="adeet-btn" data-tctl="pause" data-tid="${esc(t.id)}">Pause</button>
                <button type="button" class="adeet-btn" data-tctl="resume" data-tid="${esc(t.id)}">Resume</button>
                <button type="button" class="adeet-btn danger" data-tctl="cancel" data-tid="${esc(t.id)}">Cancel</button>
              </span>
            </div>`).join('') : '<div style="font-size:12.5px;color:var(--mute)">No background tasks queued yet.</div>'}
        </div>
      </div>
      <div class="adeet-glass-card">
        <b>Developer Git Status &amp; Safe File Operations</b>
        <div style="font-size:12.5px;margin-top:6px">
          ${gitR.status === 'success'
            ? `Branch: <span class="adeet-badge ok">${esc(gitR.branch)}</span> · Changed files: <b>${gitR.changed_count}</b><pre style="margin-top:6px">${esc((gitR.changed_files || []).slice(0, 15).join('\n') || 'Clean working tree')}</pre>`
            : `<span style="color:var(--mute)">${esc(gitR.message || 'Git repository info available on local desktop backend.')}</span>`}
        </div>
        <div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap">
          <button type="button" class="adeet-btn" id="btnGitPrep">Prepare Commit</button>
          <button type="button" class="adeet-btn" id="btnFileUndo">Undo Last File Op</button>
        </div>
        <div id="devOpOut" style="margin-top:6px;font-size:12.5px"></div>
      </div>`;
    document.getElementById('btnSubmitBgAgent').onclick = async () => {
      const r = await apiJson('/api/agent/tasks/submit', { method: 'POST', body: JSON.stringify({ task: document.getElementById('agTaskGoal').value, role: document.getElementById('agTaskRole').value }) });
      document.getElementById('agResOut').textContent = r.message || `Submitted ${r.task_id || r.status}`;
      renderAgentsAndDevTab(body);
    };
    document.getElementById('btnResTopic').onclick = async () => {
      const box = document.getElementById('agResOut');
      box.textContent = 'Running structured research (plan -> investigate -> review -> write -> verify)...';
      const r = await apiJson('/api/research/run', { method: 'POST', body: JSON.stringify({ topic: document.getElementById('agTaskGoal').value, mode: 'technical' }) });
      box.innerHTML = r.report_markdown ? `<pre>${esc(r.report_markdown.slice(0, 2200))}</pre>` : esc(r.message || r.status);
    };
    body.querySelectorAll('[data-tctl]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/agent/tasks/${b.getAttribute('data-tid')}/${b.getAttribute('data-tctl')}`, { method: 'POST', body: '{}' });
        renderAgentsAndDevTab(body);
      };
    });
    document.getElementById('btnGitPrep').onclick = async () => {
      const r = await apiJson('/api/dev/git/commit', { method: 'POST', body: JSON.stringify({ confirmed: false }) });
      if (r.requires_confirmation && confirm(`Commit ${r.changed_files.length} changed file(s) with message:\n"${r.proposed_message}"?`)) {
        const c = await apiJson('/api/dev/git/commit', { method: 'POST', body: JSON.stringify({ message: r.proposed_message, confirmed: true }) });
        document.getElementById('devOpOut').textContent = c.output || c.message || c.status;
      } else {
        document.getElementById('devOpOut').textContent = r.message || r.status;
      }
    };
    document.getElementById('btnFileUndo').onclick = async () => {
      const r = await apiJson('/api/files/op', { method: 'POST', body: JSON.stringify({ op: 'undo' }) });
      document.getElementById('devOpOut').textContent = r.message || JSON.stringify(r.undone_op || r.status);
    };
  }

  async function renderWorkspacesAndSystemTab(body) {
    const [preR, sysR, vocR] = await Promise.all([
      apiJson('/api/presets'),
      apiJson('/api/system/extended'),
      apiJson('/api/voice/devices'),
    ]);
    let presets = preR.presets || [];
    if (!presets.length && isNativeAndroid && window.AdeetNative && window.AdeetNative.getLocalWorkspacePresetsJson) {
      try { presets = JSON.parse(window.AdeetNative.getLocalWorkspacePresetsJson() || '[]'); } catch (e) {}
    }
    const bat = sysR.battery || (isNativeAndroid && window.AdeetNative && window.AdeetNative.getDeviceBatteryStatusJson ? JSON.parse(window.AdeetNative.getDeviceBatteryStatusJson() || '{}') : {});
    body.innerHTML = `
      <div class="adeet-glass-card">
        <b>Workspace Automation Presets</b>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          ${presets.map(p => `<button type="button" class="adeet-btn ${preR.active_preset_id === p.id ? 'primary' : ''}" data-apply-pre="${esc(p.id)}">${esc(p.name)} (${p.volume_pct ?? '-'}% vol)</button>`).join('')}
        </div>
        <div class="adeet-grid-2" style="margin-top:10px">
          <input id="preCustomName" class="adeet-field" placeholder="Custom preset name (e.g. Deep Night)">
          <input id="preCustomVol" class="adeet-field" type="number" min="0" max="100" value="45" placeholder="Volume %">
        </div>
        <button type="button" class="adeet-btn" id="btnSaveCustomPreset" style="margin-top:8px">Save Custom Preset</button>
        <div id="preOut" style="font-size:12.5px;color:var(--mute);margin-top:6px"></div>
      </div>
      <div class="adeet-glass-card">
        <b>System Monitoring, Voice &amp; Visual Diagnostics</b>
        <div style="font-size:12.5px;margin-top:6px">
          Battery: <b>${bat && bat.present ? `${bat.percent}% (${bat.power_plugged ? 'Charging' : 'On Battery'})` : 'AC / Unknown'}</b>
          ${sysR.metrics ? ` · CPU: <b>${sysR.metrics.cpu_percent}%</b> · RAM: <b>${sysR.metrics.ram_percent}%</b>` : ''}
          ${sysR.wifi && sysR.wifi.ssid ? ` · Wi-Fi: <b>${esc(sysR.wifi.ssid)} (${esc(sysR.wifi.signal)})</b>` : ''}
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          <button type="button" class="adeet-btn" id="btnTestMic">Test Microphone (${(vocR.inputs || []).length} input(s))</button>
          <button type="button" class="adeet-btn" id="btnEchoTog">Echo Protection: ${vocR.echo_protection === false ? 'OFF' : 'ON'}</button>
          <button type="button" class="adeet-btn" id="btnScreenOcr">Screen OCR &amp; Error Scan</button>
          <button type="button" class="adeet-btn" id="btnWebcamSnap">Opt-In Webcam Snap</button>
        </div>
        <div id="sysDiagOut" style="font-size:12.5px;margin-top:8px"></div>
      </div>`;
    body.querySelectorAll('[data-apply-pre]').forEach(b => {
      b.onclick = async () => {
        const pid = b.getAttribute('data-apply-pre');
        const r = await apiJson(`/api/presets/${pid}/apply`, { method: 'POST', body: '{}' });
        document.getElementById('preOut').textContent = r.status === 'success' ? `Applied ${r.preset.name}.` : (r.message || 'Applied locally.');
      };
    });
    document.getElementById('btnSaveCustomPreset').onclick = async () => {
      const name = document.getElementById('preCustomName').value.trim();
      const vol = parseInt(document.getElementById('preCustomVol').value || '45', 10);
      if (!name) return;
      await apiJson('/api/presets', { method: 'POST', body: JSON.stringify({ name, volume_pct: vol, brightness_pct: 75 }) });
      renderWorkspacesAndSystemTab(body);
    };
    document.getElementById('btnTestMic').onclick = async () => {
      const box = document.getElementById('sysDiagOut');
      box.textContent = 'Listening 1.0s to measure microphone RMS...';
      const r = await apiJson('/api/voice/test_mic', { method: 'POST', body: '{"duration":1.0}' });
      box.textContent = r.status === 'success' ? `Mic RMS: ${r.rms} · Signal: ${r.signal_detected ? 'Detected' : 'Quiet'}` : (r.message || 'Mic test unavailable.');
    };
    document.getElementById('btnEchoTog').onclick = async () => {
      const next = vocR.echo_protection === false;
      await apiJson('/api/voice/preferences', { method: 'POST', body: JSON.stringify({ echo_protection: next }) });
      renderWorkspacesAndSystemTab(body);
    };
    document.getElementById('btnScreenOcr').onclick = async () => {
      const box = document.getElementById('sysDiagOut');
      box.textContent = 'Running OCR scan...';
      const r = await apiJson('/api/system/extended/action', { method: 'POST', body: JSON.stringify({ action: 'screen_ocr_analyze' }) });
      box.innerHTML = `<pre>${esc(r.message || r.raw_text_preview || JSON.stringify(r))}</pre>`;
    };
    document.getElementById('btnWebcamSnap').onclick = async () => {
      const prev = await apiJson('/api/system/extended/action', { method: 'POST', body: JSON.stringify({ action: 'webcam_snap', confirmed: false }) });
      if (prev.requires_confirmation && confirm(prev.message)) {
        const res = await apiJson('/api/system/extended/action', { method: 'POST', body: JSON.stringify({ action: 'webcam_snap', confirmed: true }) });
        document.getElementById('sysDiagOut').textContent = res.message || res.status;
      }
    };
  }

  async function renderMemoryAndBriefingTab(body) {
    const [briefR, rtnR, memR] = await Promise.all([
      apiJson('/api/briefing?live=0'),
      apiJson('/api/routines'),
      apiJson('/api/memory/search?q='),
    ]);
    body.innerHTML = `
      <div class="adeet-glass-card">
        <b>Morning Briefing &amp; Quiet Hours</b>
        <div style="font-size:12.5px;margin-top:6px;color:var(--mute)">
          ${esc(briefR.generated_at_local || new Date().toLocaleString())} · Quiet Hours: <b>${rtnR.quiet_hours && rtnR.quiet_hours.enabled ? `${rtnR.quiet_hours.start}-${rtnR.quiet_hours.end}` : 'OFF'}</b>
        </div>
        ${briefR.previous_session && briefR.previous_session.available ? `<div style="font-size:12.5px;margin-top:6px">Last Session (${esc(briefR.previous_session.title)}): ${esc(briefR.previous_session.last_excerpt)}</div>` : ''}
        <div class="adeet-grid-2" style="margin-top:8px">
          <input id="rtnTitle" class="adeet-field" placeholder="Routine/reminder title">
          <select id="rtnSched" class="adeet-field">
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
            <option value="once">One-time</option>
          </select>
        </div>
        <div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap">
          <button type="button" class="adeet-btn primary" id="btnAddRtn">Save Routine</button>
          <button type="button" class="adeet-btn" id="btnLoadLiveBrief">Fetch Live News Briefing</button>
          <button type="button" class="adeet-btn" id="btnToggleQuiet">Toggle Quiet Hours (23:00-07:00)</button>
        </div>
        <div id="briefLiveBox" style="margin-top:8px;font-size:12.5px"></div>
      </div>
      <div class="adeet-glass-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <b>Searchable Long-Term Memory</b>
          <button type="button" class="adeet-btn" id="btnMemExport">Export JSON</button>
        </div>
        <input id="memSearchQ" class="adeet-field" placeholder="Filter memory entries...">
        <div id="memListBox" style="margin-top:8px">
          ${(memR.results || []).slice(0, 12).map(m => `<div class="adeet-acct-row"><div class="adeet-acct-label"><b>[${esc(m.category)}]</b> ${esc(m.content)}</div></div>`).join('') || '<div style="font-size:12.5px;color:var(--mute)">No memory entries or Owner sign-in needed.</div>'}
        </div>
      </div>`;
    document.getElementById('btnAddRtn').onclick = async () => {
      await apiJson('/api/routines', { method: 'POST', body: JSON.stringify({ title: document.getElementById('rtnTitle').value, schedule_type: document.getElementById('rtnSched').value }) });
      renderMemoryAndBriefingTab(body);
    };
    document.getElementById('btnLoadLiveBrief').onclick = async () => {
      const box = document.getElementById('briefLiveBox');
      box.textContent = 'Fetching live news digest...';
      const r = await apiJson('/api/briefing?live=1');
      box.innerHTML = (r.news || []).map(n => `<div>• <a href="${esc(n.url)}" target="_blank">${esc(n.title)}</a> <span style="color:var(--mute)">(${esc(n.source)})</span></div>`).join('') || esc((r.news_errors || []).join('; ') || 'No live news headlines returned.');
    };
    document.getElementById('btnToggleQuiet').onclick = async () => {
      const next = !(rtnR.quiet_hours && rtnR.quiet_hours.enabled);
      await apiJson('/api/routines/quiet_hours', { method: 'POST', body: JSON.stringify({ enabled: next, start: '23:00', end: '07:00' }) });
      renderMemoryAndBriefingTab(body);
    };
    document.getElementById('memSearchQ').oninput = async (e) => {
      const r = await apiJson('/api/memory/search?q=' + encodeURIComponent(e.target.value));
      document.getElementById('memListBox').innerHTML = (r.results || []).slice(0, 12).map(m => `<div class="adeet-acct-row"><div class="adeet-acct-label"><b>[${esc(m.category)}]</b> ${esc(m.content)}</div></div>`).join('');
    };
    document.getElementById('btnMemExport').onclick = async () => {
      const r = await apiJson('/api/memory/export');
      document.getElementById('briefLiveBox').innerHTML = `<pre>${esc(JSON.stringify(r.memory || r, null, 2).slice(0, 2200))}</pre>`;
    };
  }

  async function renderPluginsAndPairingTab(body) {
    const [plgR, devR, clipR] = await Promise.all([
      apiJson('/api/plugins'),
      apiJson('/api/pairing/devices'),
      apiJson('/api/pairing/clipboard'),
    ]);
    body.innerHTML = `
      <div class="adeet-glass-card">
        <b>Modular Plugins &amp; Permission Policy (${plgR.count || 0})</b>
        <div style="display:flex;flex-direction:column;gap:6px;margin-top:8px">
          ${(plgR.plugins || []).slice(0, 14).map(p => `
            <div class="adeet-acct-row">
              <div class="adeet-acct-label">
                <b>${esc(p.name)}</b> <span class="adeet-badge ${p.compatible ? 'ok' : 'bad'}">${p.compatible ? 'Compatible' : 'Unavailable'}</span>
                <div style="font-size:11.5px;color:var(--mute)">${esc(p.description || '')}</div>
              </div>
              <span style="display:flex;gap:6px;align-items:center">
                <button type="button" class="adeet-btn" data-plg-tog="${esc(p.name)}" data-plg-en="${p.enabled ? '1' : '0'}">${p.enabled ? 'Enabled' : 'Disabled'}</button>
              </span>
            </div>`).join('') || '<div style="font-size:12.5px;color:var(--mute)">Plugin registry available on local desktop backend.</div>'}
        </div>
      </div>
      <div class="adeet-glass-card">
        <b>Secure Android-to-Windows Pairing &amp; Shared Clipboard</b>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          <button type="button" class="adeet-btn primary" id="btnGenPairQr">Generate QR Pairing Challenge</button>
          <button type="button" class="adeet-btn" id="btnSyncClip">Push Shared Clipboard</button>
        </div>
        <input id="sharedClipInp" class="adeet-field" value="${esc(clipR.text || '')}" placeholder="Shared owner-only clipboard text">
        <div id="pairOutBox" style="font-size:12.5px;margin-top:8px"></div>
        <div style="margin-top:8px">
          ${(devR.devices || []).map(d => `
            <div class="adeet-acct-row" style="margin-top:4px">
              <span class="adeet-acct-label">${esc(d.device_name)} (${esc(d.platform)}) · ${d.revoked ? 'Revoked' : (d.expired ? 'Expired' : 'Active')}</span>
              ${!d.revoked ? `<button type="button" class="adeet-btn danger" data-rev-pair="${esc(d.device_id)}">Revoke</button>` : ''}
            </div>`).join('')}
        </div>
      </div>`;
    body.querySelectorAll('[data-plg-tog]').forEach(b => {
      b.onclick = async () => {
        const nm = b.getAttribute('data-plg-tog');
        const nextEn = b.getAttribute('data-plg-en') !== '1';
        await apiJson(`/api/plugins/${encodeURIComponent(nm)}/config`, { method: 'POST', body: JSON.stringify({ enabled: nextEn }) });
        renderPluginsAndPairingTab(body);
      };
    });
    document.getElementById('btnGenPairQr').onclick = async () => {
      const r = await apiJson('/api/pairing/challenge', { method: 'POST', body: '{}' });
      document.getElementById('pairOutBox').innerHTML = r.pin
        ? `PIN: <b>${esc(r.pin)}</b> (Expires ${r.expires_in_seconds}s)<div style="font-size:11.5px;color:var(--mute);overflow-wrap:anywhere">${esc(r.pair_uri)}</div>`
        : esc(r.message || r.status);
    };
    document.getElementById('btnSyncClip').onclick = async () => {
      const r = await apiJson('/api/pairing/clipboard', { method: 'POST', body: JSON.stringify({ text: document.getElementById('sharedClipInp').value }) });
      document.getElementById('pairOutBox').textContent = r.status === 'success' ? 'Shared clipboard updated.' : (r.message || 'Failed');
    };
    body.querySelectorAll('[data-rev-pair]').forEach(b => {
      b.onclick = async () => {
        await apiJson(`/api/pairing/devices/${b.getAttribute('data-rev-pair')}/revoke`, { method: 'POST', body: '{}' });
        renderPluginsAndPairingTab(body);
      };
    });
  }

  function boot() {
    mountShell();
    loadActiveBroadcasts();
    checkBackendHealth(true);
    window.addEventListener('online', () => {
      clearTimeout(healthDebounceTimer);
      healthDebounceTimer = setTimeout(() => {
        checkBackendHealth(true).then(() => {
          const bd = document.getElementById('adeetSuiteBackdrop');
          if (bd && !bd.classList.contains('hidden')) renderTabBody();
        });
      }, 250);
    });
    window.addEventListener('offline', () => {
      backendState = Object.assign({}, backendState, {
        status: 'offline',
        error: 'Network offline. Waiting for connectivity to reconnect automatically.',
      });
      renderBackendStatusBar();
    });
    window.AdeetSuite = {
      open: openSuite,
      close: closeSuite,
      refreshBroadcasts: loadActiveBroadcasts,
      checkHealth: () => checkBackendHealth(true),
      getBackendState: () => Object.assign({}, backendState),
    };
  }

  window.addEventListener('message', (ev) => {
    if (ev && ev.data && ev.data.type === 'adeet_oauth_done') {
      pendingOAuthPlatform = '';
      const bd = document.getElementById('adeetSuiteBackdrop');
      if (bd && !bd.classList.contains('hidden') && (activeTab === 'social' || activeTab === 'gmail')) renderTabBody();
    }
  });
  function refreshAfterOAuthReturn() {
    if (document.hidden) return;
    const bd = document.getElementById('adeetSuiteBackdrop');
    if (bd && !bd.classList.contains('hidden') && (activeTab === 'social' || (pendingOAuthPlatform && activeTab === 'gmail'))) {
      pendingOAuthPlatform = '';
      renderTabBody();
    }
  }
  document.addEventListener('visibilitychange', refreshAfterOAuthReturn);
  window.addEventListener('focus', refreshAfterOAuthReturn);

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
