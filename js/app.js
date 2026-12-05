/**
 * ADEET AI — OFFICIAL WEBSITE MAIN CONTROLLER
 * Preserves the exact visual behavior of Install Adeet AI.html
 * Integrates live release retrieval, dynamic platform switching, and real downloads.
 */

const $ = s => document.querySelector(s);
const $$ = s => document.querySelectorAll(s);
const root = document.documentElement;

// Theme Switcher with localStorage persistence
const THEMES = [['gold', 'Golden'], ['dark', 'Dark'], ['light', 'Light']];
let currentThemeIndex = 0;

const savedTheme = localStorage.getItem('adeet_theme') || 'gold';
const initialIndex = THEMES.findIndex(t => t[0] === savedTheme);
if (initialIndex !== -1) currentThemeIndex = initialIndex;
root.dataset.theme = THEMES[currentThemeIndex][0];

document.addEventListener('DOMContentLoaded', () => {
  const themeBtn = $('#theme');
  const themeName = $('#tn');
  if (themeBtn && themeName) {
    themeName.textContent = THEMES[currentThemeIndex][1];
    themeBtn.onclick = () => {
      currentThemeIndex = (currentThemeIndex + 1) % THEMES.length;
      const [tVal, tLabel] = THEMES[currentThemeIndex];
      root.dataset.theme = tVal;
      themeName.textContent = tLabel;
      localStorage.setItem('adeet_theme', tVal);
    };
  }

  initPlatformTabs();
  initInstallerDemo();
  bindStaticDownloadLinks();
  loadLiveReleases();
});

// Platform Specifications
const PLATFORMS = {
  win: {
    key: 'windows',
    n: 'Windows',
    icon: '⊞',
    version: '2.0.1',
    releaseDate: 'Dec 4, 2026',
    f: 'Adeet-AI-Setup-v2.0.1.exe',
    s: '243.2 MB',
    cmd: 'winget install AdeetAI.AdeetAI',
    arch: 'x64 (Windows 10 / 11)',
    req: ['Windows 10 or 11 (64-bit)', '4 GB RAM minimum', 'Intel / AMD x64 Processor', '1 GB Free Disk Space'],
    steps: [
      'Run the downloaded Adeet-AI-Setup-v2.0.1.exe installer.',
      'Allow Windows Defender SmartScreen if prompted (verify SHA-256 first).',
      'Adeet AI upgrades cleanly for your user account while preserving existing data.',
      'Launch Adeet AI from your Desktop or Start Menu.'
    ],
    status: 'published',
    downloadUrl: '/api/releases/download/Adeet-AI-Setup-v2.0.1.exe',
    sha256: '9e43812641e39a7290c1df9c2d879494f85bc2504fbf57ff240b5069c221db3f'
  },
  mac: {
    key: 'macos',
    n: 'macOS',
    icon: '',
    version: 'Coming Soon',
    releaseDate: 'Pending',
    f: 'Adeet-AI-macOS.dmg',
    s: 'Coming Soon',
    cmd: 'brew install --cask adeet-ai',
    arch: 'Apple Silicon (M1/M2/M3/M4) & Intel',
    req: ['macOS 12 (Monterey) or newer', '4 GB RAM', 'Apple Silicon or Intel 64-bit'],
    steps: [
      'Download will be available once the native macOS build is signed and notarized.',
      'Open the downloaded .dmg disk image.',
      'Drag Adeet AI into your Applications folder.',
      'Launch from Spotlight or Launchpad.'
    ],
    status: 'coming_soon',
    downloadUrl: null,
    sha256: null
  },
  and: {
    key: 'android',
    n: 'Android',
    icon: '🤖',
    version: '2.0.0',
    releaseDate: 'Dec 4, 2026',
    f: 'Adeet-AI-Android-v2.0.0.apk',
    s: '2.76 MB',
    cmd: 'https://github.com/Adeet01/Adeet-AI/releases/download/v2.0.0/Adeet-AI-Android-v2.0.0.apk',
    arch: 'Android 7.0+ (API 24+)',
    req: ['Android 7.0 (Nougat) or later', '2 GB RAM', 'ARM64 / ARMv7 / x86_64'],
    steps: [
      'Download Adeet-AI-Android-v2.0.0.apk (note: currently debug-signed; production keystore update pending).',
      'Allow installation from this source when prompted by Android Package Installer.',
      'Grant microphone permission when using Click-to-Talk or Voice Chat.',
      'Create an account or sign in to start chatting.'
    ],
    status: 'published',
    downloadUrl: '/api/releases/download/Adeet-AI-Android-v2.0.0.apk',
    sha256: '2f056f75644f3e07f08d908cd038300156ea57b57473e8cf543b225a4a43ec37'
  }
};

// Automatic Platform Detection
const ua = navigator.userAgent;
let activePlatformKey = /Android/i.test(ua) ? 'and' : /Win/i.test(ua) ? 'win' : /Mac/i.test(ua) ? 'mac' : 'win';

function showPlatform(key) {
  activePlatformKey = key;
  const p = PLATFORMS[key];
  if (!p) return;

  // Update tabs
  $$('.tab').forEach(t => t.setAttribute('aria-selected', String(t.dataset.k === key)));

  // Update hero button
  const osName = $('#osName');
  if (osName) osName.textContent = p.n;

  const isLive = (p.status === 'published' || p.status === 'available') && Boolean(p.downloadUrl);

  const meta = $('#meta');
  if (meta) {
    if (isLive) {
      meta.textContent = `${p.f} · ${p.s} · v${p.version} · ${p.releaseDate}`;
    } else {
      meta.textContent = `Coming Soon — This platform build is not published yet · ${p.req[0]}`;
    }
  }

  // Update command line
  const cmd = $('#cmd');
  const cmdLab = $('#cmdLab');
  if (cmd && cmdLab) {
    cmdLab.textContent = key === 'and' ? 'Direct APK release link' : 'Install with one command';
    cmd.textContent = p.cmd;
    cmd.classList.toggle('lnk', key === 'and');
  }

  // Update file card
  const fname = $('#fname');
  const fsize = $('#fsize');
  const fdl = $('#fdl');
  const dl = $('#dl');

  if (fname) fname.textContent = p.f;
  if (fsize) {
    if (isLive) {
      const tag = key === 'and' ? 'v2.0.0 (Debug Signed · Key Pending)' : `v${p.version} Latest Stable`;
      fsize.textContent = `${p.s} · ${tag} · ${p.releaseDate}`;
    } else {
      fsize.textContent = 'Coming Soon — This platform build is not published yet';
    }
  }

  // Download button state
  [fdl, dl].forEach(btn => {
    if (!btn) return;
    if (isLive) {
      btn.disabled = false;
      btn.removeAttribute('aria-disabled');
      btn.textContent = key === 'and' ? `⬇ Download APK (${p.version})` : `⬇ Download for ${p.n}`;
      if (btn.tagName === 'A') {
        btn.setAttribute('href', p.downloadUrl);
      }
      btn.dataset.originalLabel = btn.textContent;
      btn.onclick = (ev) => handleVerifiedDownloadClick(ev, btn, p.downloadUrl, p.f, p);
    } else {
      btn.disabled = true;
      btn.setAttribute('aria-disabled', 'true');
      btn.textContent = `Coming Soon (${p.n})`;
      if (btn.tagName === 'A') {
        btn.removeAttribute('href');
      }
      btn.onclick = (ev) => {
        ev.preventDefault();
        alert(`The native build for ${p.n} is currently in development and will be published via the Creator Dashboard soon.`);
      };
    }
  });

  // Steps
  const stepsList = $('#steps');
  if (stepsList) {
    stepsList.innerHTML = '';
    p.steps.forEach(s => {
      const li = document.createElement('li');
      li.textContent = s;
      stepsList.appendChild(li);
    });
  }

  // Requirements
  const reqs = $('#reqs');
  if (reqs) {
    reqs.innerHTML = '';
    p.req.forEach(r => {
      const sp = document.createElement('span');
      sp.textContent = r;
      reqs.appendChild(sp);
    });
  }
}

function initPlatformTabs() {
  const tabsContainer = $('#tabs');
  if (!tabsContainer) return;
  tabsContainer.innerHTML = '';

  Object.keys(PLATFORMS).forEach(k => {
    const btn = document.createElement('button');
    btn.className = 'tab';
    btn.setAttribute('role', 'tab');
    btn.dataset.k = k;
    btn.textContent = `${PLATFORMS[k].icon} ${PLATFORMS[k].n}`;
    btn.onclick = () => showPlatform(k);
    tabsContainer.appendChild(btn);
  });

  showPlatform(activePlatformKey);

  // Copy command button
  const cpBtn = $('#cp');
  if (cpBtn) {
    cpBtn.onclick = () => {
      const cmdText = $('#cmd') ? $('#cmd').textContent : '';
      if (cmdText) {
        navigator.clipboard.writeText(cmdText).catch(() => {});
        cpBtn.textContent = 'Copied';
        setTimeout(() => { cpBtn.textContent = 'Copy'; }, 1500);
      }
    };
  }

  // Other platforms anchor
  const otherBtn = $('#other');
  if (otherBtn) {
    otherBtn.onclick = () => {
      const installSection = $('#install');
      if (installSection) installSection.scrollIntoView({ behavior: 'smooth' });
    };
  }
}

function triggerRealDownload(platformObj) {
  window.location.href = '/download.html';
}

// Live release loading from API
async function loadLiveReleases() {
  if (typeof AdeetAPI === 'undefined') return;
  const data = await AdeetAPI.getReleases();
  if (data && data.releases && data.releases.length > 0) {
    const latest = data.releases[0];
    const badge = $('.badge');
    if (badge) {
      badge.innerHTML = `<i></i>Windows v${latest.version} Stable · Android v2.0.0`;
    }

    // Bind latest published asset per platform
    const seenWin = false;
    let foundWin = seenWin;
    let foundAnd = false;
    data.releases.forEach(rel => {
      (rel.files || []).forEach(f => {
        if (f.platform === 'windows' && !foundWin && PLATFORMS.win) {
          foundWin = true;
          PLATFORMS.win.version = rel.version;
          PLATFORMS.win.f = f.filename;
          PLATFORMS.win.s = formatBytes(f.file_size);
          PLATFORMS.win.sha256 = f.sha256_hash || f.sha256;
          PLATFORMS.win.downloadUrl = f.download_url || ('/api/releases/download/' + f.filename);
          PLATFORMS.win.status = 'published';
        }
        if (f.platform === 'android' && !foundAnd && PLATFORMS.and) {
          foundAnd = true;
          PLATFORMS.and.version = rel.version;
          PLATFORMS.and.f = f.filename;
          PLATFORMS.and.s = formatBytes(f.file_size);
          PLATFORMS.and.sha256 = f.sha256_hash || f.sha256;
          PLATFORMS.and.downloadUrl = f.download_url || ('/api/releases/download/' + f.filename);
          PLATFORMS.and.status = 'published';
        }
      });
    });
    showPlatform(activePlatformKey);
  }
}

// Interactive Installer Window Widget Demo
const STAGES = ['Downloading installer…', 'Verifying SHA-256 hash…', 'Configuring local workspace…', 'Finishing up…'];
let installTimer = null;
let progress = 0;

function paintInstaller() {
  const fill = $('#fill');
  const pct = $('#pct');
  const wt = $('#wt');
  const ws = $('#ws');
  const spd = $('#spd');

  if (fill) fill.style.width = `${progress}%`;
  if (pct) pct.textContent = `${Math.floor(progress)}%`;

  const stIndex = Math.min(3, Math.floor(progress / 25));
  $$('#st li').forEach((li, idx) => {
    li.className = progress >= 100 || idx < stIndex ? 'ok' : idx === stIndex ? 'on' : '';
  });

  if (progress < 100) {
    if (wt) wt.textContent = STAGES[stIndex];
    if (ws) ws.textContent = 'Please keep this window open while verification finishes.';
    if (spd) spd.textContent = stIndex === 0 ? `${(12 + Math.random() * 5).toFixed(1)} MB/s` : '';
  }
}

function finishInstaller() {
  clearInterval(installTimer);
  installTimer = null;
  progress = 100;
  paintInstaller();

  const installer = $('#installer');
  if (installer) installer.classList.add('done');

  const wt = $('#wt');
  const ws = $('#ws');
  const spd = $('#spd');
  const inst = $('#inst');
  const again = $('#again');

  if (wt) wt.textContent = 'Setup preview complete';
  if (ws) ws.textContent = 'Interactive preview finished. Use the Download button above to download Adeet-AI-Setup-v2.0.1.exe for Windows.';
  if (spd) spd.textContent = '';
  if (inst) {
    inst.disabled = false;
    inst.textContent = 'Download Windows Installer';
    inst.dataset.ready = '1';
  }
  if (again) again.hidden = false;
}

function startInstallerDemo() {
  if (installTimer || ($('#inst') && $('#inst').dataset.ready)) return;
  progress = 0;
  const installer = $('#installer');
  if (installer) installer.classList.remove('done');

  const inst = $('#inst');
  if (inst) {
    inst.disabled = true;
    inst.textContent = 'Installing…';
  }

  installTimer = setInterval(() => {
    progress += Math.random() * 3.5 + 1.2;
    if (progress >= 100) finishInstaller();
    else paintInstaller();
  }, 80);
  paintInstaller();
}

function resetInstallerDemo() {
  clearInterval(installTimer);
  installTimer = null;
  progress = 0;
  paintInstaller();

  const installer = $('#installer');
  if (installer) installer.classList.remove('done');

  const wt = $('#wt');
  const ws = $('#ws');
  const inst = $('#inst');
  const again = $('#again');

  if (wt) wt.textContent = 'Ready to install';
  if (ws) ws.textContent = 'Adeet AI will be installed for your account.';
  $$('#st li').forEach(li => { li.className = ''; });

  if (inst) {
    inst.disabled = false;
    inst.textContent = 'Install';
    delete inst.dataset.ready;
  }
  if (again) again.hidden = true;
}

function initInstallerDemo() {
  const inst = $('#inst');
  const again = $('#again');
  if (inst) {
    inst.onclick = (ev) => {
      if (inst.dataset.ready) {
        const dlBtn = $('#dl') || $('#fdl');
        if (dlBtn) dlBtn.click();
      } else {
        startInstallerDemo();
      }
    };
  }
  if (again) again.onclick = resetInstallerDemo;
}

const activeDownloads = new Map();

function ensureDownloadBanner() {
  let banner = $('#adeet-dl-banner');
  if (banner) return banner;
  banner = document.createElement('div');
  banner.id = 'adeet-dl-banner';
  banner.className = 'dl-status';
  banner.hidden = true;
  document.body.appendChild(banner);
  return banner;
}

function showDownloadBanner(kind, message, options = {}) {
  const banner = ensureDownloadBanner();
  banner.className = `dl-status ${kind}`;
  banner.innerHTML = '';

  const text = document.createElement('span');
  text.textContent = message;
  banner.appendChild(text);

  if (options.retryFn) {
    const retryBtn = document.createElement('button');
    retryBtn.type = 'button';
    retryBtn.className = 'pill dl-action';
    retryBtn.textContent = 'Retry';
    retryBtn.onclick = options.retryFn;
    banner.appendChild(retryBtn);
  }

  if (options.fallbackUrl) {
    const ext = document.createElement('a');
    ext.href = options.fallbackUrl;
    ext.target = '_blank';
    ext.rel = 'noopener noreferrer';
    ext.className = 'pill dl-action';
    ext.textContent = 'GitHub Release';
    banner.appendChild(ext);
  }

  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'dl-close';
  closeBtn.setAttribute('aria-label', 'Dismiss notice');
  closeBtn.textContent = '×';
  closeBtn.onclick = () => { banner.hidden = true; };
  banner.appendChild(closeBtn);
  banner.hidden = false;
}

async function handleVerifiedDownloadClick(ev, btn, downloadPath, filename, metaObj = null) {
  if (ev) ev.preventDefault();
  if (!downloadPath) return;

  const lockKey = downloadPath;
  const now = Date.now();
  const prev = activeDownloads.get(lockKey);
  if (prev && now - prev < 4500) {
    return;
  }
  activeDownloads.set(lockKey, now);

  if (!btn.dataset.originalLabel) {
    btn.dataset.originalLabel = btn.textContent.trim();
  }
  const origLabel = btn.dataset.originalLabel;
  btn.dataset.dlBusy = '1';
  btn.textContent = 'Checking release…';
  showDownloadBanner('info', `Verifying ${filename || 'installer'} availability…`);

  const preflightUrl = downloadPath.includes('?') ? `${downloadPath}&format=json` : `${downloadPath}?format=json`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);

  try {
    const res = await fetch(preflightUrl, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      cache: 'no-store',
      signal: controller.signal
    });
    clearTimeout(timer);

    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const errJson = await res.json();
        detail = errJson.message || errJson.error || detail;
      } catch {}
      throw new Error(detail);
    }

    const info = await res.json();
    if (!info || info.status !== 'ready' || !info.download_url) {
      throw new Error((info && info.message) || 'Release asset is not ready yet.');
    }

    btn.textContent = 'Starting download…';
    const sizeText = info.file_size ? formatBytes(info.file_size) : (metaObj && metaObj.s) || '';
    showDownloadBanner(
      'ok',
      `Download started in browser: ${info.filename || filename} (${sizeText}) · SHA-256 starts ${(info.sha256 || '').slice(0, 12)}…`,
      { fallbackUrl: info.release_url }
    );

    const a = document.createElement('a');
    a.href = downloadPath;
    if (info.filename || filename) a.download = info.filename || filename;
    a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    a.remove();

    setTimeout(() => {
      delete btn.dataset.dlBusy;
      btn.textContent = origLabel;
    }, 3000);
  } catch (err) {
    clearTimeout(timer);
    activeDownloads.delete(lockKey);
    delete btn.dataset.dlBusy;
    btn.textContent = origLabel;
    const msg = err && err.name === 'AbortError'
      ? 'Release check timed out. Check your connection and retry.'
      : `Download check failed: ${err && err.message ? err.message : 'Network error'}`;
    showDownloadBanner('err', msg, {
      retryFn: () => handleVerifiedDownloadClick(null, btn, downloadPath, filename, metaObj),
      fallbackUrl: 'https://github.com/Adeet01/Adeet-AI/releases/tag/v2.0.1'
    });
  }
}

function bindStaticDownloadLinks() {
  $$('a[href*="/api/releases/download/"]').forEach(link => {
    if (link.id === 'dl' || link.id === 'fdl') return;
    const href = link.getAttribute('href');
    if (!href) return;
    const fname = href.split('/').filter(Boolean).pop().split('?')[0];
    link.dataset.originalLabel = link.textContent.trim();
    link.onclick = (ev) => handleVerifiedDownloadClick(ev, link, href, fname);
  });
}

function formatBytes(bytes) {
  if (!bytes || bytes === 0) return '0 Bytes';
  const k = 1024;
  const sizes = ['Bytes', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(1))} ${sizes[i]}`;
}
