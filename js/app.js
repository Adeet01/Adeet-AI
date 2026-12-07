/**
 * ADEET AI — OFFICIAL WEBSITE CONTROLLER
 * Warm Cream Light (default) & Dark Espresso themes, reference UI motion engine,
 * platform switcher, interactive setup demo, and SHA-256 verified release downloads.
 */

const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);
const root = document.documentElement;

function getSavedTheme() {
  try {
    const t = localStorage.getItem('adeet_theme');
    return t === 'dark' ? 'dark' : 'light';
  } catch (e) {
    return 'light';
  }
}

function applyTheme(theme) {
  const normalized = theme === 'dark' ? 'dark' : 'light';
  root.dataset.theme = normalized;
  try {
    localStorage.setItem('adeet_theme', normalized);
  } catch (e) {}

  const btn = $('#themeBtn');
  const label = $('#themeLabel');
  const icon = $('#themeIcon');
  if (label) label.textContent = normalized === 'dark' ? 'Dark' : 'Light';
  if (btn) btn.setAttribute('aria-pressed', String(normalized === 'dark'));
  if (icon) {
    icon.innerHTML = normalized === 'dark'
      ? '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>'
      : '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M2 12h2m16 0h2M4.9 19.1l1.4-1.4m11.4-11.4 1.4-1.4"/>';
  }
}

// Apply immediately before DOMContentLoaded so there is zero theme mismatch
applyTheme(getSavedTheme());

document.addEventListener('DOMContentLoaded', () => {
  applyTheme(getSavedTheme());

  const themeBtn = $('#themeBtn');
  if (themeBtn) {
    themeBtn.addEventListener('click', () => {
      const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
      applyTheme(next);
    });
  }

  initMobileMenu();
  initMotionEngine();
  initPlatformTabs();
  initInstallerDemo();
  bindStaticDownloadLinks();
  loadLiveReleases();
});

function initMobileMenu() {
  const bg = $('#bg');
  const links = $('#links');
  if (!bg || !links) return;

  const closeMenu = () => {
    links.classList.remove('open');
    bg.setAttribute('aria-expanded', 'false');
  };

  bg.addEventListener('click', (e) => {
    e.stopPropagation();
    const open = links.classList.toggle('open');
    bg.setAttribute('aria-expanded', String(open));
  });

  links.addEventListener('click', (e) => {
    if (e.target.closest('a')) closeMenu();
  });

  document.addEventListener('click', (e) => {
    if (links.classList.contains('open') && !e.target.closest('nav.site-nav')) {
      closeMenu();
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && links.classList.contains('open')) {
      closeMenu();
      bg.focus();
    }
  });
}

function initMotionEngine() {
  const rm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const fine = window.matchMedia('(hover: hover) and (pointer: fine)').matches;

  // Reveal all .rv elements when scrolled into view
  try {
    const io = new IntersectionObserver((es) => {
      es.forEach((e) => {
        if (e.isIntersecting) {
          e.target.classList.add('in');
          io.unobserve(e.target);
        }
      });
    }, { threshold: 0.1 });
    $$('.rv').forEach((n) => io.observe(n));
  } catch (e) {
    $$('.rv').forEach((n) => n.classList.add('in'));
  }

  // Word-split H2 headings
  $$('h2').forEach((h) => {
    let i = 0;
    [...h.childNodes].forEach((n) => {
      if (n.nodeType !== 3) return;
      const frag = document.createDocumentFragment();
      n.textContent.split(/(\s+)/).forEach((t) => {
        if (!t.trim()) {
          frag.append(t);
          return;
        }
        const o = document.createElement('span');
        o.className = 'wd';
        const x = document.createElement('span');
        x.style.setProperty('--i', i++);
        x.textContent = t;
        o.append(x);
        frag.append(o);
      });
      n.replaceWith(frag);
    });
  });

  // Hero subtitle word reveal
  const sub = $('#sub');
  if (sub && !rm) {
    sub.innerHTML = sub.textContent.trim().split(/\s+/).map((w, i) =>
      `<span class="w2" style="animation-delay:${0.35 + i * 0.05}s">${w}</span>`
    ).join(' ');
  }

  // Hero H1 per-character stagger (preserve nested <em> / <br>)
  const h1 = $('.hero h1');
  if (h1 && !rm) {
    let c = 0;
    [...h1.childNodes].forEach((n) => {
      if (n.nodeType === 3 && n.textContent.trim()) {
        const f = document.createDocumentFragment();
        n.textContent.trim().split(/\s+/).forEach((w, k, a) => {
          const o = document.createElement('span');
          o.className = 'word';
          [...w].forEach((ch) => {
            const e = document.createElement('span');
            e.className = 'ch';
            e.style.setProperty('--c', c++);
            e.textContent = ch;
            o.append(e);
          });
          f.append(o);
          if (k < a.length - 1) {
            f.append(' ');
            c++;
          }
        });
        n.replaceWith(f);
      }
    });
  }

  // Card hover radial highlight
  $$('.card, .box.panel').forEach((c) => {
    c.addEventListener('pointermove', (e) => {
      const r = c.getBoundingClientRect();
      c.style.setProperty('--mx', (e.clientX - r.left) + 'px');
      c.style.setProperty('--my', (e.clientY - r.top) + 'px');
    }, { passive: true });
  });

  // Ripple on interactive buttons
  $$('.btn, .cta, .go').forEach((b) => {
    b.addEventListener('pointerdown', (e) => {
      if (rm) return;
      const r = b.getBoundingClientRect();
      const d = Math.max(r.width, r.height) * 2;
      const o = document.createElement('span');
      o.className = 'rp';
      o.style.cssText = `width:${d}px;height:${d}px;left:${e.clientX - r.left - d / 2}px;top:${e.clientY - r.top - d / 2}px`;
      b.append(o);
      setTimeout(() => o.remove(), 700);
    });
  });

  // Scroll progress, sticky nav state, orb & marquee scroll physics
  const pr = $('#prog');
  const nv = $('nav.site-nav');
  const orb = $('.hero .orb');
  let ly = window.scrollY;
  let vv = 0;
  let velRunning = false;
  let scTick = false;

  const stepVel = () => {
    vv *= 0.88;
    if (Math.abs(vv) < 0.05) {
      vv = 0;
      velRunning = false;
    }
    root.style.setProperty('--v', vv.toFixed(2));
    if (velRunning) requestAnimationFrame(stepVel);
  };

  const onScroll = () => {
    if (scTick) return;
    scTick = true;
    requestAnimationFrame(() => {
      const sy = window.scrollY;
      const maxH = document.documentElement.scrollHeight - window.innerHeight;
      if (pr) pr.style.width = maxH > 0 ? (sy / maxH) * 100 + '%' : '0';
      if (nv) nv.classList.toggle('sc', sy > 12);
      if (!rm) {
        root.style.setProperty('--hs', Math.min(sy / 720, 1).toFixed(3));
        root.style.setProperty('--sy', String(sy));
        if (orb) orb.style.setProperty('--py', Math.min(sy * 0.28, 220) + 'px');
        vv = Math.max(-14, Math.min(14, vv * 0.6 + (sy - ly) * 0.5));
        ly = sy;
        if (!velRunning && Math.abs(vv) > 0.1) {
          velRunning = true;
          requestAnimationFrame(stepVel);
        }
      }
      scTick = false;
    });
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  // Section rail scrollspy
  const rl = [...$$('#rail a')];
  if (rl.length > 0) {
    try {
      const so = new IntersectionObserver((es) => {
        es.forEach((e) => {
          if (e.isIntersecting) {
            rl.forEach((a) => a.classList.toggle('on', a.dataset.s === e.target.id));
          }
        });
      }, { rootMargin: '-45% 0px -50% 0px' });
      rl.forEach((a) => {
        const t = document.getElementById(a.dataset.s);
        if (t) so.observe(t);
      });
    } catch (e) {}
  }

  // Feature SVG line-draw lengths
  $$('.f .ico svg *').forEach((e) => e.setAttribute('pathLength', '1'));

  // Desktop magnetic CTA buttons & 3D tilt on setup window
  if (fine && !rm) {
    $$('.btn.p, .cta').forEach((b) => {
      b.addEventListener('pointermove', (e) => {
        const r = b.getBoundingClientRect();
        b.style.translate = `${(e.clientX - r.left - r.width / 2) * 0.16}px ${(e.clientY - r.top - r.height / 2) * 0.24}px`;
      });
      b.addEventListener('pointerleave', () => { b.style.translate = ''; });
    });

    const w = $('.win');
    if (w) {
      w.addEventListener('pointermove', (e) => {
        const r = w.getBoundingClientRect();
        const x = (e.clientX - r.left) / r.width - 0.5;
        const y = (e.clientY - r.top) / r.height - 0.5;
        w.style.transition = 'none';
        w.style.transform = `perspective(900px) rotateY(${x * 8}deg) rotateX(${-y * 8}deg) translateZ(0)`;
      });
      w.addEventListener('pointerleave', () => {
        w.style.transition = 'transform .6s cubic-bezier(.2,.7,.2,1)';
        w.style.transform = '';
      });
    }
  }

  // Rotating hero headline word
  const rot = $('#rot');
  if (rot && !rm) {
    const words = ['in seconds.', 'with one click.', 'on your device.', 'with confidence.'];
    let wi = 0;
    setInterval(() => {
      if (document.hidden) return;
      rot.classList.add('out');
      setTimeout(() => {
        wi = (wi + 1) % words.length;
        rot.textContent = words[wi];
        rot.classList.remove('out');
        rot.classList.add('pre');
        void rot.offsetWidth;
        rot.classList.remove('pre');
      }, 450);
    }, 3400);
  }

  // Eyebrow character reveal on scroll
  if (!rm) {
    const CH = 'ABCDEFGHJKLMNPQRSTUVWXYZ0123456789';
    $$('.eyebrow').forEach((el) => {
      const tx = el.textContent;
      new MutationObserver((m, o) => {
        if (!el.classList.contains('in')) return;
        o.disconnect();
        const t0 = performance.now();
        (function tick(n) {
          const p = Math.min((n - t0) / 650, 1);
          const k = Math.floor(p * tx.length);
          el.textContent = tx.slice(0, k) + tx.slice(k).split('').map((c) => c === ' ' ? ' ' : CH[(Math.random() * CH.length) | 0]).join('');
          if (p < 1) requestAnimationFrame(tick);
          else el.textContent = tx;
        })(t0);
      }).observe(el, { attributes: true, attributeFilter: ['class'] });
    });
  }

  // Hero particle canvas
  const cv = $('#pc');
  if (cv && !rm && cv.getContext) {
    const x = cv.getContext('2d');
    const hero = cv.parentElement;
    let w = 0, h = 0, dpr = Math.min(window.devicePixelRatio || 1, 2), ps = [], mx = -999, my = -999, vis = true, col = '200,93,56', f = 0;
    const resize = () => {
      w = hero.clientWidth;
      h = hero.clientHeight;
      cv.width = w * dpr;
      cv.height = h * dpr;
      x.setTransform(dpr, 0, 0, dpr, 0, 0);
      const n = w < 600 ? 22 : Math.min(58, Math.round(w / 22));
      ps = Array.from({ length: n }, () => ({
        x: Math.random() * w,
        y: Math.random() * h * 0.85,
        vx: (Math.random() - 0.5) * 0.35,
        vy: (Math.random() - 0.5) * 0.35,
        r: Math.random() * 1.6 + 0.8
      }));
    };
    resize();
    window.addEventListener('resize', resize, { passive: true });
    hero.addEventListener('pointermove', (e) => {
      const r = hero.getBoundingClientRect();
      mx = e.clientX - r.left;
      my = e.clientY - r.top;
    }, { passive: true });
    hero.addEventListener('pointerleave', () => { mx = my = -999; });
    try {
      new IntersectionObserver((es) => { vis = es[0].isIntersecting; }).observe(hero);
    } catch (e) {}
    (function draw() {
      requestAnimationFrame(draw);
      if (!vis || document.hidden) return;
      if (f++ % 90 === 0) {
        const a = getComputedStyle(root).getPropertyValue('--acc').trim();
        if (/^#/.test(a) && a.length === 7) {
          col = [1, 3, 5].map((i) => parseInt(a.substr(i, 2), 16)).join(',');
        }
      }
      x.clearRect(0, 0, w, h);
      for (const p of ps) {
        p.x += p.vx;
        p.y += p.vy;
        if (p.x < 0 || p.x > w) p.vx *= -1;
        if (p.y < 0 || p.y > h) p.vy *= -1;
        const dx = mx - p.x, dy = my - p.y, d = Math.hypot(dx, dy);
        if (d < 140) { p.x -= dx * 0.004; p.y -= dy * 0.004; }
        x.fillStyle = `rgba(${col},.5)`;
        x.beginPath();
        x.arc(p.x, p.y, p.r, 0, 6.283);
        x.fill();
      }
      for (let i = 0; i < ps.length; i++) {
        for (let j = i + 1; j < ps.length; j++) {
          const a = ps[i], b = ps[j], d = Math.hypot(a.x - b.x, a.y - b.y);
          if (d < 115) {
            x.strokeStyle = `rgba(${col},${(1 - d / 115) * 0.25})`;
            x.lineWidth = 1;
            x.beginPath();
            x.moveTo(a.x, a.y);
            x.lineTo(b.x, b.y);
            x.stroke();
          }
        }
      }
      if (mx > 0) {
        for (const p of ps) {
          const d = Math.hypot(mx - p.x, my - p.y);
          if (d < 150) {
            x.strokeStyle = `rgba(${col},${(1 - d / 150) * 0.45})`;
            x.beginPath();
            x.moveTo(p.x, p.y);
            x.lineTo(mx, my);
            x.stroke();
          }
        }
      }
    })();
  }
}

// Platform Specifications
const PLATFORMS = {
  win: {
    key: 'windows',
    n: 'Windows',
    version: '2.0.1',
    releaseDate: 'Dec 4, 2026',
    f: 'Adeet-AI-Setup-v2.0.1.exe',
    s: '243.2 MB',
    cmd: 'winget install AdeetAI.AdeetAI',
    arch: 'x64 (Windows 10 / 11)',
    req: ['Windows 10 or 11 (64-bit)', '4 GB RAM minimum', 'Intel / AMD x64', '1 GB Free Space'],
    status: 'published',
    downloadUrl: '/api/releases/download/Adeet-AI-Setup-v2.0.1.exe',
    sha256: '9e43812641e39a7290c1df9c2d879494f85bc2504fbf57ff240b5069c221db3f'
  },
  mac: {
    key: 'macos',
    n: 'macOS',
    version: 'Coming Soon',
    releaseDate: 'Pending',
    f: 'Adeet-AI-macOS.dmg',
    s: 'Coming Soon',
    cmd: 'brew install --cask adeet-ai',
    arch: 'Apple Silicon & Intel',
    req: ['macOS 12 (Monterey)+', '4 GB RAM', 'Apple Silicon / x64'],
    status: 'coming_soon',
    downloadUrl: null,
    sha256: null
  },
  and: {
    key: 'android',
    n: 'Android',
    version: '2.0.2',
    releaseDate: 'Dec 5, 2026',
    f: 'Adeet-AI-Android-v2.0.2.apk',
    s: '2.78 MB',
    cmd: 'https://github.com/Adeet01/Adeet-AI/releases/download/v2.0.2-android/Adeet-AI-Android-v2.0.2.apk',
    arch: 'Android 7.0+ (API 24+)',
    req: ['Android 7.0+ (API 24+)', '2 GB RAM', 'ARM64 / ARMv7'],
    status: 'published',
    downloadUrl: '/api/releases/download/Adeet-AI-Android-v2.0.2.apk',
    sha256: '57cfe56b2c0f20433bb219344b9c3fcd90c04386502a8e778744ba6574f75dd0'
  }
};

const ua = navigator.userAgent;
let activePlatformKey = /Android/i.test(ua) ? 'and' : /Win/i.test(ua) ? 'win' : /Mac/i.test(ua) ? 'mac' : 'win';
let cmdTypeTimer = null;

function showPlatform(key) {
  activePlatformKey = key;
  const p = PLATFORMS[key];
  if (!p) return;

  $$('.tab').forEach((t) => t.setAttribute('aria-selected', String(t.dataset.k === key)));

  const osName = $('#osName');
  if (osName) osName.textContent = p.n;

  const isLive = (p.status === 'published' || p.status === 'available') && Boolean(p.downloadUrl);

  const meta = $('#meta');
  if (meta) {
    meta.textContent = isLive
      ? `${p.f} · ${p.s} · v${p.version} · ${p.releaseDate}`
      : `Coming Soon — This platform build is not published yet · ${p.req[0]}`;
  }

  const cmd = $('#cmd');
  const cmdLab = $('#cmdLab');
  if (cmd && cmdLab) {
    clearTimeout(cmdTypeTimer);
    cmd.classList.remove('typing');
    cmdLab.textContent = key === 'and' ? 'Direct APK release link' : 'Install with one command';
    cmd.textContent = p.cmd;
    cmd.dataset.full = p.cmd;
  }

  const fname = $('#fname');
  const fsize = $('#fsize');
  const fdl = $('#fdl');
  const dl = $('#dl');

  if (fname) fname.textContent = p.f;
  if (fsize) {
    if (isLive) {
      const tag = key === 'and' ? `v${p.version} Production Signed` : `v${p.version} Latest Stable`;
      fsize.textContent = `${p.s} · ${tag} · ${p.releaseDate}`;
    } else {
      fsize.textContent = 'Coming Soon — This platform build is not published yet';
    }
  }

  [fdl, dl].forEach((btn) => {
    if (!btn) return;
    if (isLive) {
      btn.disabled = false;
      btn.removeAttribute('aria-disabled');
      btn.textContent = btn === fdl
        ? 'Download'
        : (key === 'and' ? `Download APK (${p.version})` : `Download for ${p.n}`);
      if (btn.tagName === 'A') btn.setAttribute('href', p.downloadUrl);
      btn.dataset.originalLabel = btn.textContent;
      btn.onclick = (ev) => handleVerifiedDownloadClick(ev, btn, p.downloadUrl, p.f, p);
    } else {
      btn.disabled = true;
      btn.setAttribute('aria-disabled', 'true');
      btn.textContent = `Coming Soon (${p.n})`;
      if (btn.tagName === 'A') btn.removeAttribute('href');
      btn.onclick = (ev) => {
        ev.preventDefault();
        showDownloadBanner('info', `${p.n} native build is currently in the pipeline and will publish via the Creator Dashboard.`);
      };
    }
  });

  const reqsEl = $('#reqs');
  if (reqsEl) {
    reqsEl.innerHTML = p.req.map((r) => `<span class="req-pill">${r}</span>`).join('');
  }
}

function initPlatformTabs() {
  const tabsEl = $('#tabs');
  if (!tabsEl) return;

  tabsEl.innerHTML = Object.entries(PLATFORMS).map(([k, p]) =>
    `<button type="button" class="tab" role="tab" data-k="${k}" aria-selected="${k === activePlatformKey}">${p.n}</button>`
  ).join('');

  tabsEl.addEventListener('click', (e) => {
    const b = e.target.closest('.tab');
    if (b) showPlatform(b.dataset.k);
  });

  showPlatform(activePlatformKey);

  // Subtle winget typewriter once on intersect
  const ct = $('#cmd');
  const rm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (ct && !rm) {
    const full = ct.textContent;
    ct.dataset.full = full;
    ct.textContent = '';
    try {
      let ran = false;
      new IntersectionObserver((es, o) => {
        es.forEach((e) => {
          if (e.isIntersecting && !ran) {
            ran = true;
            o.disconnect();
            ct.classList.add('typing');
            let i = 0;
            const targetCmd = ct.dataset.full || full;
            const typeStep = () => {
              ct.textContent = targetCmd.slice(0, ++i);
              if (i < targetCmd.length) cmdTypeTimer = setTimeout(typeStep, 32 + Math.random() * 40);
              else cmdTypeTimer = setTimeout(() => ct.classList.remove('typing'), 1400);
            };
            cmdTypeTimer = setTimeout(typeStep, 300);
          }
        });
      }, { threshold: 0.5 }).observe(ct);
    } catch (e) {
      ct.textContent = full;
    }
  }

  const cpBtn = $('#cp');
  if (cpBtn) {
    cpBtn.addEventListener('click', () => {
      const cmdText = $('#cmd') ? ($('#cmd').dataset.full || $('#cmd').textContent) : '';
      if (cmdText) {
        if (navigator.clipboard) navigator.clipboard.writeText(cmdText).catch(() => {});
        cpBtn.textContent = 'Copied';
        setTimeout(() => { cpBtn.textContent = 'Copy'; }, 1500);
      }
    });
  }
}

async function loadLiveReleases() {
  if (typeof AdeetAPI === 'undefined') return;
  const data = await AdeetAPI.getReleases();
  if (data && data.releases && data.releases.length > 0) {
    const latest = data.releases[0];
    const chipText = $('#heroChipText');
    if (chipText) chipText.textContent = `Windows v${latest.version} Stable · Android v2.0.2`;

    let foundWin = false;
    let foundAnd = false;
    data.releases.forEach((rel) => {
      (rel.files || []).forEach((f) => {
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

// Interactive Installer Demo Widget
const STAGES = ['Downloading installer…', 'Verifying SHA-256 hash…', 'Configuring local workspace…', 'Finishing up…'];
let installTimer = null;
let progress = 0;

function launchConfetti(el) {
  if (!el || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const r = el.getBoundingClientRect();
  const cx = r.left + r.width / 2;
  const cy = r.top + r.height / 2;
  const colors = ['#d4704d', '#e0ac52', '#e5895f', '#3f6b3a', '#efe6d6'];
  for (let i = 0; i < 32; i++) {
    const p = document.createElement('i');
    p.className = 'cf';
    p.style.cssText = `left:${cx}px;top:${cy}px;background:${colors[i % 5]}`;
    document.body.append(p);
    const a = Math.random() * Math.PI * 2;
    const v = 80 + Math.random() * 170;
    p.animate(
      [
        { transform: 'translate(0,0) rotate(0)', opacity: 1 },
        { transform: `translate(${Math.cos(a) * v}px,${Math.sin(a) * v + 100}px) rotate(${Math.random() * 720}deg) scale(.5)`, opacity: 0 }
      ],
      { duration: 900 + Math.random() * 600, easing: 'cubic-bezier(.15,.7,.3,1)' }
    ).onfinish = () => p.remove();
  }
}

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
    li.className = progress >= 100 || idx < stIndex ? 'dn' : idx === stIndex ? 'on' : '';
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
  if (ws) ws.textContent = 'Ready for verified local installation.';
  if (spd) spd.textContent = '';
  if (inst) {
    inst.disabled = false;
    inst.textContent = 'Installed ✓';
    inst.dataset.ready = '1';
    launchConfetti(inst);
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
    progress += Math.random() * 4 + 1.8;
    if (progress >= 100) finishInstaller();
    else paintInstaller();
  }, 75);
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
  $$('#st li').forEach((li) => { li.className = ''; });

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
        const dlBtn = $('#dl') || $('#fdl');
        if (dlBtn) dlBtn.click();
      } else {
        startInstallerDemo();
      }
    };
  }
  if (again) again.onclick = resetInstallerDemo;

  // Auto-run preview once when scrolled into view
  const win = $('#installer');
  if (win && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    try {
      let autoRan = false;
      new IntersectionObserver((es, o) => {
        es.forEach((e) => {
          if (e.isIntersecting && !autoRan) {
            autoRan = true;
            o.disconnect();
            setTimeout(startInstallerDemo, 450);
          }
        });
      }, { threshold: 0.55 }).observe(win);
    } catch (e) {}
  }
}

// Verified Download Preflight + Status Banner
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
  if (prev && now - prev < 4500) return;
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
  $$('a[href*="/api/releases/download/"]').forEach((link) => {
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
