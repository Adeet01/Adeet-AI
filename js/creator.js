/**
 * ADEET AI — CREATOR / OWNER DASHBOARD CONTROLLER
 * Exclusively handles release creation, binary uploads, SHA-256 calculation,
 * status changes (publish/withdraw), and telemetry overview for kumaradeet22@gmail.com.
 */

document.addEventListener('DOMContentLoaded', () => {
  initCreatorDashboard();
});

const CREATOR_EMAIL = 'kumaradeet22@gmail.com';
let creatorToken = localStorage.getItem('adeet_creator_token') || '';

async function initCreatorDashboard() {
  const loginSection = document.getElementById('creator-login-section');
  const dashboardSection = document.getElementById('creator-dashboard-section');
  const authForm = document.getElementById('creator-auth-form');

  // Verify stored session with server before revealing dashboard
  if (creatorToken) {
    try {
      const res = await AdeetAPI.getCreatorStats(creatorToken);
      if (res && res.status === 'success' && res.stats) {
        renderDashboard(res.stats);
      } else {
        localStorage.removeItem('adeet_creator_token');
        creatorToken = '';
        showLogin();
      }
    } catch (err) {
      localStorage.removeItem('adeet_creator_token');
      creatorToken = '';
      showLogin();
    }
  } else {
    showLogin();
  }

  if (authForm) {
    authForm.onsubmit = async (e) => {
      e.preventDefault();
      const emailInput = document.getElementById('auth-email').value.trim();
      const secretInput = document.getElementById('auth-secret').value.trim();
      const submitBtn = authForm.querySelector('button[type="submit"]');

      if (emailInput.toLowerCase() !== CREATOR_EMAIL.toLowerCase()) {
        alert('Access Denied: Only the verified Creator account (kumaradeet22@gmail.com) is authorized.');
        return;
      }

      if (!secretInput || secretInput.length === 0) {
        alert('Authentication Error: Please enter your Creator session passkey.');
        return;
      }

      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = 'Verifying with server…';
      }

      try {
        // Authenticate with server-side endpoint BEFORE granting access to dashboard UI
        const res = await AdeetAPI.getCreatorStats(secretInput);
        if (res && res.status === 'success' && res.stats) {
          creatorToken = secretInput;
          localStorage.setItem('adeet_creator_token', creatorToken);
          renderDashboard(res.stats);
        } else if (res && res.error === 'SERVER_MISCONFIGURED') {
          alert('Server Error (HTTP 500): CREATOR_DASHBOARD_SECRET is not configured on Netlify.');
          localStorage.removeItem('adeet_creator_token');
          creatorToken = '';
          showLogin();
        } else {
          alert('Authentication Failed (HTTP 401): Invalid Creator passkey. Access denied.');
          localStorage.removeItem('adeet_creator_token');
          creatorToken = '';
          showLogin();
        }
      } catch (err) {
        alert('Network Error: Unable to reach authentication server.');
        localStorage.removeItem('adeet_creator_token');
        creatorToken = '';
        showLogin();
      } finally {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = 'Authenticate & Open Dashboard';
        }
      }
    };
  }

  // Logout button
  const logoutBtn = document.getElementById('creator-logout');
  if (logoutBtn) {
    logoutBtn.onclick = () => {
      localStorage.removeItem('adeet_creator_token');
      creatorToken = '';
      showLogin();
    };
  }

  // New release form
  const releaseForm = document.getElementById('new-release-form');
  if (releaseForm) {
    releaseForm.onsubmit = handleCreateRelease;
  }

  // File upload dropzone
  initUploadDropzone();
}

function showLogin() {
  const loginSec = document.getElementById('creator-login-section');
  const dashSec = document.getElementById('creator-dashboard-section');
  if (loginSec) loginSec.hidden = false;
  if (dashSec) dashSec.hidden = true;
}

function renderDashboard(stats) {
  const loginSec = document.getElementById('creator-login-section');
  const dashSec = document.getElementById('creator-dashboard-section');
  if (loginSec) loginSec.hidden = true;
  if (dashSec) dashSec.hidden = false;

  updateStatsDisplay(stats);
  loadReleasesList();
}

function updateStatsDisplay(s) {
  if (!s) return;
  const dlTotal = document.getElementById('stat-total-dl');
  const dlWin = document.getElementById('stat-win-dl');
  const dlMac = document.getElementById('stat-mac-dl');
  const dlAnd = document.getElementById('stat-and-dl');
  const relCount = document.getElementById('stat-rel-count');

  if (dlTotal) dlTotal.textContent = s.total_downloads || 0;
  if (dlWin) dlWin.textContent = s.platform_downloads ? s.platform_downloads.windows : 0;
  if (dlMac) dlMac.textContent = s.platform_downloads ? s.platform_downloads.macos : 0;
  if (dlAnd) dlAnd.textContent = s.platform_downloads ? s.platform_downloads.android : 0;
  if (relCount) relCount.textContent = s.published_releases_count || 0;

  // Render audit log
  const auditTbody = document.getElementById('audit-log-tbody');
  if (auditTbody && s.recent_activity) {
    auditTbody.innerHTML = '';
    s.recent_activity.forEach(log => {
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td><span class="tag-badge latest">${escapeHtml(log.action)}</span></td>
        <td>${log.release_id ? 'Release #' + log.release_id : 'System'}</td>
        <td>${escapeHtml(log.details || '')}</td>
        <td><small style="color:var(--muted)">${new Date(log.timestamp).toLocaleString()}</small></td>
      `;
      auditTbody.appendChild(tr);
    });
  }
}

async function loadCreatorStats() {
  const res = await AdeetAPI.getCreatorStats(creatorToken);
  if (res && res.status === 'success' && res.stats) {
    updateStatsDisplay(res.stats);
  } else {
    alert('Session expired or unauthorized. Please re-authenticate.');
    localStorage.removeItem('adeet_creator_token');
    creatorToken = '';
    showLogin();
  }
}

async function loadReleasesList() {
  const tbody = document.getElementById('releases-table-tbody');
  if (!tbody) return;

  const res = await AdeetAPI.getReleases();
  tbody.innerHTML = '';

  if (res && res.releases && res.releases.length > 0) {
    res.releases.forEach(rel => {
      const tr = document.createElement('tr');
      const filesSummary = rel.files.map(f => `${f.platform.toUpperCase()} (${f.arch})`).join(', ') || 'No binary attached';

      tr.innerHTML = `
        <td><b>v${escapeHtml(rel.version)}</b></td>
        <td>${escapeHtml(rel.title)}</td>
        <td><small>${filesSummary}</small></td>
        <td><span class="tag-badge ${rel.status === 'published' ? 'latest' : 'draft'}">${rel.status.toUpperCase()}</span></td>
        <td>${rel.published_at ? new Date(rel.published_at).toLocaleDateString() : 'Draft'}</td>
        <td>
          ${rel.status === 'published'
            ? `<button class="pill" onclick="withdrawRelease(${rel.id})" style="padding:4px 10px; font-size:12px; border-color:var(--err); color:var(--err)">Withdraw</button>`
            : `<button class="pill" onclick="publishRelease(${rel.id})" style="padding:4px 10px; font-size:12px; border-color:var(--ok); color:var(--ok)">Publish</button>`
          }
        </td>
      `;
      tbody.appendChild(tr);
    });
  } else {
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center; color:var(--muted); padding:24px">No releases created yet.</td></tr>';
  }
}

async function handleCreateRelease(e) {
  e.preventDefault();
  const version = document.getElementById('rel-version').value.trim();
  const title = document.getElementById('rel-title').value.trim();
  const notes = document.getElementById('rel-notes').value.trim();
  const isMandatory = document.getElementById('rel-mandatory').checked;
  const minVersion = document.getElementById('rel-min-version').value.trim() || '1.0.0';

  if (!version || !title) {
    alert('Please enter both version and release title.');
    return;
  }

  const payload = {
    version: version,
    title: title,
    release_notes: notes,
    is_mandatory: isMandatory,
    min_supported_version: minVersion
  };

  const res = await AdeetAPI.createDraftRelease(creatorToken, payload);
  if (handleAuthFailure(res)) return;
  if (res.status === 'success') {
    alert(`Draft Release v${version} created successfully (ID: ${res.release_id}). You can now upload the binaries.`);
    // Select this release in upload dropdown
    const sel = document.getElementById('upload-release-id');
    if (sel) {
      const opt = document.createElement('option');
      opt.value = res.release_id;
      opt.textContent = `v${version} — ${title}`;
      opt.selected = true;
      sel.appendChild(opt);
    }
    loadReleasesList();
  } else {
    alert(`Failed to create release: ${res.message || res.error}`);
  }
}

let selectedUploadFile = null;

function initUploadDropzone() {
  const dropzone = document.getElementById('binary-dropzone');
  const fileInput = document.getElementById('binary-file-input');
  const fileLabel = document.getElementById('selected-file-name');
  const uploadBtn = document.getElementById('btn-upload-binary');

  if (!dropzone || !fileInput) return;

  dropzone.onclick = () => fileInput.click();

  dropzone.ondragover = (e) => {
    e.preventDefault();
    dropzone.classList.add('dragover');
  };
  dropzone.ondragleave = () => dropzone.classList.remove('dragover');
  dropzone.ondrop = (e) => {
    e.preventDefault();
    dropzone.classList.remove('dragover');
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      selectedUploadFile = e.dataTransfer.files[0];
      if (fileLabel) fileLabel.textContent = `Selected: ${selectedUploadFile.name} (${formatBytes(selectedUploadFile.size)})`;
    }
  };

  fileInput.onchange = () => {
    if (fileInput.files && fileInput.files[0]) {
      selectedUploadFile = fileInput.files[0];
      if (fileLabel) fileLabel.textContent = `Selected: ${selectedUploadFile.name} (${formatBytes(selectedUploadFile.size)})`;
    }
  };

  if (uploadBtn) {
    uploadBtn.onclick = async () => {
      if (!selectedUploadFile) {
        alert('Please select or drop an application binary (.exe, .dmg, .pkg, .apk).');
        return;
      }
      const releaseId = document.getElementById('upload-release-id').value;
      const platform = document.getElementById('upload-platform').value;
      const arch = document.getElementById('upload-arch').value;

      if (!releaseId) {
        alert('Please specify the target release ID.');
        return;
      }

      const formData = new FormData();
      formData.append('file', selectedUploadFile);
      formData.append('release_id', releaseId);
      formData.append('platform', platform);
      formData.append('arch', arch);

      const progressDiv = document.getElementById('upload-progress-wrap');
      const progressBar = document.getElementById('upload-progress-fill');
      const progressPct = document.getElementById('upload-progress-pct');

      if (progressDiv) progressDiv.hidden = false;
      uploadBtn.disabled = true;

      try {
        const res = await AdeetAPI.uploadBinary(creatorToken, formData, (percent) => {
          if (progressBar) progressBar.style.width = `${percent}%`;
          if (progressPct) progressPct.textContent = `${percent}% (Hashing SHA-256...)`;
        });

        if (handleAuthFailure(res)) return;

        if (res.status === 'success') {
          alert(`Binary successfully validated and uploaded!\nFile: ${res.metadata.filename}\nSHA-256: ${res.metadata.sha256_hash}`);
          selectedUploadFile = null;
          fileInput.value = '';
          if (fileLabel) fileLabel.textContent = 'Drop application binary here, or click to browse';
          if (progressDiv) progressDiv.hidden = true;
          loadReleasesList();
        } else {
          alert(`Upload failed: ${res.message || res.error}`);
        }
      } catch (err) {
        alert(`Upload error: ${err.message}`);
      } finally {
        uploadBtn.disabled = false;
      }
    };
  }
}

async function publishRelease(releaseId) {
  if (!confirm(`Are you sure you want to publish Release #${releaseId} to all clients?`)) return;
  const res = await AdeetAPI.publishRelease(creatorToken, releaseId);
  if (handleAuthFailure(res)) return;
  if (res.status === 'success') {
    alert('Release published successfully! Clients will now discover this version on update checks.');
    loadReleasesList();
    loadCreatorStats();
  } else {
    alert(`Publishing failed: ${res.message || res.error}`);
  }
}

async function withdrawRelease(releaseId) {
  if (!confirm(`Are you sure you want to withdraw Release #${releaseId}? Clients will no longer receive this version.`)) return;
  const res = await AdeetAPI.withdrawRelease(creatorToken, releaseId);
  if (handleAuthFailure(res)) return;
  if (res.status === 'success') {
    alert('Release marked as withdrawn.');
    loadReleasesList();
    loadCreatorStats();
  } else {
    alert(`Withdrawal failed: ${res.message || res.error}`);
  }
}

function handleAuthFailure(res) {
  if (res && (res.error === 'UNAUTHORIZED' || res.status === 401)) {
    alert('Authentication Failed: Session expired or invalid Creator passkey. Please log in again.');
    localStorage.removeItem('adeet_creator_token');
    creatorToken = '';
    showLogin();
    return true;
  }
  if (res && (res.error === 'SERVER_MISCONFIGURED' || res.status === 500)) {
    alert('Server Error (HTTP 500): CREATOR_DASHBOARD_SECRET is not configured on Netlify.');
    localStorage.removeItem('adeet_creator_token');
    creatorToken = '';
    showLogin();
    return true;
  }
  return false;
}

function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function formatBytes(bytes) {
  if (!bytes || bytes === 0) return '0 Bytes';
  const k = 1024;
  const sizes = ['Bytes', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(1))} ${sizes[i]}`;
}
