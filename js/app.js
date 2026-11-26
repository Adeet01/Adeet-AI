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
  loadLiveReleases();
});

// Platform Specifications
const PLATFORMS = {
  win: {
    key: 'windows',
    n: 'Windows',
    icon: '⊞',
    f: 'Adeet-AI-Setup.exe',
    s: '23 MB',
    cmd: 'winget install AdeetAI.AdeetAI',
    arch: 'x64 (64-bit Intel / AMD)',
    req: ['Windows 10 or 11 (64-bit)', '4 GB RAM minimum', 'Intel / AMD x64 Processor', '1 GB Free Disk Space'],
    steps: [
      'Run the downloaded Adeet AI setup executable.',
      'Allow Windows Defender SmartScreen / User Account Control.',
      'Adeet AI will install for your user account without requiring administrator rights.',
      'Launch Adeet AI directly from your Desktop or Start Menu.'
    ],
    status: 'available',
    downloadUrl: '/api/releases/download/Adeet-AI-v1.0.0-windows-x64.exe',
    sha256: '240d1cb0d0abb037ac93afa33b773697154154b2c07b30ac0bd2693ba3479d1c'
  },
  mac: {
    key: 'macos',
    n: 'macOS',
    icon: '',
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
    f: 'Adeet-AI-Android.apk',
    s: 'Coming Soon',
    cmd: 'https://play.google.com/store/apps/details?id=ai.adeet.assistant',
    arch: 'ARM64-v8a',
    req: ['Android 8.0 (Oreo) or later', '3 GB RAM', 'ARM64 Mobile Processor'],
    steps: [
      'Android APK build is currently in private packaging testing.',
      'Download the official .apk once published by the Creator.',
      'Allow installation from this source if prompted by Android Package Installer.',
      'Open Adeet AI and sign in with your account.'
    ],
    status: 'coming_soon',
    downloadUrl: null,
    sha256: null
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

  const meta = $('#meta');
  if (meta) {
    if (p.status === 'available') {
      meta.textContent = `${p.f} · ${p.s} · ${p.arch} · ${p.req[0]}`;
    } else {
      meta.textContent = `Coming Soon — This platform build is not published yet · ${p.req[0]}`;
    }
  }

  // Update command line
  const cmd = $('#cmd');
  const cmdLab = $('#cmdLab');
  if (cmd && cmdLab) {
    cmdLab.textContent = key === 'and' ? 'Google Play Store package' : 'Install with one command';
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
    if (p.status === 'available') {
      fsize.textContent = `${p.s} · SHA256: ${p.sha256 ? p.sha256.substring(0, 12) + '...' : 'Verified'}`;
    } else {
      fsize.textContent = 'Coming Soon — This platform build is not published yet';
    }
  }

  // Download button state
  const isAvailable = p.status === 'available' && p.downloadUrl;
  [fdl, dl].forEach(btn => {
    if (!btn) return;
    if (isAvailable) {
      btn.disabled = false;
      btn.textContent = `⬇ Download for ${p.n}`;
      btn.onclick = () => triggerRealDownload(p);
    } else {
      btn.disabled = true;
      btn.textContent = `Coming Soon (${p.n})`;
      btn.onclick = () => alert(`The native build for ${p.n} is currently in development and will be published via the Creator Dashboard soon.`);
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
  if (!platformObj.downloadUrl) return;
  // Trigger real browser download
  const link = document.createElement('a');
  link.href = platformObj.downloadUrl;
  link.setAttribute('download', platformObj.f);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);

  // Scroll to installer widget to show setup guidance
  const installer = $('#installer');
  if (installer) {
    installer.scrollIntoView({ behavior: 'smooth', block: 'center' });
    startInstallerDemo();
  }
}

// Live release loading from API
async function loadLiveReleases() {
  if (typeof AdeetAPI === 'undefined') return;
  const data = await AdeetAPI.getReleases();
  if (data && data.releases && data.releases.length > 0) {
    const latest = data.releases[0];
    const badge = $('.badge');
    if (badge) {
      badge.innerHTML = `<i></i>Version ${latest.version} · Ready to install`;
    }

    // Check if files exist for platforms
    latest.files.forEach(f => {
      if (f.platform === 'windows' && PLATFORMS.win) {
        PLATFORMS.win.status = 'available';
        PLATFORMS.win.f = f.filename;
        PLATFORMS.win.s = formatBytes(f.file_size);
        PLATFORMS.win.sha256 = f.sha256;
        PLATFORMS.win.downloadUrl = f.download_url;
      } else if (f.platform === 'macos' && PLATFORMS.mac) {
        PLATFORMS.mac.status = 'available';
        PLATFORMS.mac.f = f.filename;
        PLATFORMS.mac.s = formatBytes(f.file_size);
        PLATFORMS.mac.sha256 = f.sha256;
        PLATFORMS.mac.downloadUrl = f.download_url;
      } else if (f.platform === 'android' && PLATFORMS.and) {
        PLATFORMS.and.status = 'available';
        PLATFORMS.and.f = f.filename;
        PLATFORMS.and.s = formatBytes(f.file_size);
        PLATFORMS.and.sha256 = f.sha256;
        PLATFORMS.and.downloadUrl = f.download_url;
      }
    });
    // Refresh display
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

  if (wt) wt.textContent = 'Adeet AI is ready';
  if (ws) ws.textContent = 'Installed successfully. Launch the app from your Start Menu or Desktop.';
  if (spd) spd.textContent = '';
  if (inst) {
    inst.disabled = false;
    inst.textContent = 'Launch Adeet AI';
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
    inst.onclick = () => {
      if (inst.dataset.ready) {
        alert('Adeet AI executable is ready! Launch it from your system application menu or run AdeetAI.exe.');
      } else {
        startInstallerDemo();
      }
    };
  }
  if (again) again.onclick = resetInstallerDemo;
}

function formatBytes(bytes) {
  if (!bytes || bytes === 0) return '0 Bytes';
  const k = 1024;
  const sizes = ['Bytes', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(1))} ${sizes[i]}`;
}
