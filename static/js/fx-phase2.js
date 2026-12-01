(() => {
  'use strict';

  const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---------------- 1. ZERO-DEP LUXURY WEB AUDIO ENGINE ----------------
  let audioCtx = null;
  let soundEnabled = true; try { soundEnabled = localStorage.getItem('moit_inv_sound') !== 'off'; } catch (_) {}

  function getAudio() {
    if (!soundEnabled) return null;
    if (!audioCtx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) audioCtx = new AC();
    }
    if (audioCtx && audioCtx.state === 'suspended') audioCtx.resume().catch(() => {});
    return audioCtx;
  }

  function playTone(freqStart, freqEnd, duration, gainPeak = 0.03, type = 'sine', delay = 0) {
    const ctx = getAudio();
    if (!ctx) return;
    try {
      const now = ctx.currentTime + delay;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freqStart, now);
      osc.frequency.exponentialRampToValueAtTime(freqEnd, now + duration);
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.linearRampToValueAtTime(gainPeak, now + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + duration + 0.02);
    } catch (_) {}
  }

  function playTabTick() {
    playTone(620, 880, 0.045, 0.022, 'sine');
  }

  function playApprovalChime() {
    playTone(523.25, 659.25, 0.12, 0.032, 'triangle', 0);
    playTone(659.25, 1046.5, 0.18, 0.028, 'sine', 0.065);
  }

  function initSoundToggle() {
    const btn = document.getElementById('soundToggle');
    if (!btn) return;
    const sync = () => {
      btn.textContent = soundEnabled ? '🔊' : '🔇';
      btn.title = soundEnabled ? 'كتم المؤثرات الصوتية' : 'تفعيل المؤثرات الصوتية';
    };
    sync();
    btn.addEventListener('click', () => {
      soundEnabled = !soundEnabled;
      try { localStorage.setItem('moit_inv_sound', soundEnabled ? 'on' : 'off'); } catch (_) {}
      sync();
      if (soundEnabled) playTabTick();
    });
  }

  // ---------------- 2. MAGNETIC CLICK RIPPLE ----------------
  let lastClickPos = { x: window.innerWidth * 0.5, y: window.innerHeight * 0.5 };

  document.addEventListener('pointerdown', (e) => {
    lastClickPos = { x: e.clientX, y: e.clientY };
    if (prefersReduced) return;
    const target = e.target.closest('.btn, .tab-btn, .nav-item');
    if (!target) return;

    if (target.classList.contains('tab-btn') || target.classList.contains('nav-item')) {
      playTabTick();
    }

    const r = target.getBoundingClientRect();
    const size = Math.max(r.width, r.height) * 1.4;
    const wave = document.createElement('span');
    wave.className = 'fx-ripple';
    wave.style.width = `${size}px`;
    wave.style.height = `${size}px`;
    wave.style.left = `${e.clientX - r.left - size / 2}px`;
    wave.style.top = `${e.clientY - r.top - size / 2}px`;
    target.appendChild(wave);
    setTimeout(() => wave.remove(), 560);
  }, { passive: true });

  // ---------------- 3. LIQUID SPRING SLIDING TAB PILL ----------------
  const tabPrevRects = new Map();

  function positionPill(bar, pill, activeBtn, animateFromPrev, groupKey) {
    if (!activeBtn || !activeBtn.offsetWidth || !bar.offsetWidth) return;
    const targetLeft = activeBtn.offsetLeft;
    const targetTop = activeBtn.offsetTop;
    const targetWidth = activeBtn.offsetWidth;
    const targetHeight = activeBtn.offsetHeight;

    const prev = tabPrevRects.get(groupKey);
    if (animateFromPrev && prev && !prefersReduced) {
      pill.style.transition = 'none';
      pill.style.left = `${prev.left}px`;
      pill.style.width = `${prev.width}px`;
      pill.style.top = `${prev.top}px`;
      pill.style.height = `${prev.height}px`;
      pill.getBoundingClientRect();
      pill.style.transition = '';
    }
    pill.style.left = `${targetLeft}px`;
    pill.style.width = `${targetWidth}px`;
    pill.style.top = `${targetTop}px`;
    pill.style.height = `${targetHeight}px`;
    tabPrevRects.set(groupKey, { left: targetLeft, width: targetWidth, top: targetTop, height: targetHeight });
  }

  function enhanceTabsBars() {
    const bars = Array.from(document.querySelectorAll('.tabs-bar'));
    bars.forEach((bar) => {
      bar.style.position = 'relative';
      const activeBtn = bar.querySelector('.tab-btn.active');
      if (!activeBtn) return;
      const groupKey = bar.id || Array.from(bar.querySelectorAll('.tab-btn')).map((b) => b.dataset.tab || b.dataset.ctab || b.textContent.trim()).join('|');
      let pill = bar.querySelector('.fx-tab-pill');
      const isNew = !pill;
      if (!pill) {
        pill = document.createElement('span');
        pill.className = 'fx-tab-pill';
        bar.insertBefore(pill, bar.firstChild);
      }
      const syncNow = (anim) => {
        const cur = bar.querySelector('.tab-btn.active');
        if (cur) positionPill(bar, pill, cur, anim, groupKey);
      };
      requestAnimationFrame(() => {
        syncNow(isNew);
        setTimeout(() => syncNow(false), 60);
        setTimeout(() => syncNow(false), 280);
      });
    });
  }

  window.addEventListener('resize', () => enhanceTabsBars(), { passive: true });
  document.addEventListener('click', (e) => {
    if (e.target.closest('.tabs-bar .tab-btn, .tab-bar .tab-btn, .tx-next-tab')) {
      requestAnimationFrame(() => enhanceTabsBars());
      setTimeout(() => enhanceTabsBars(), 70);
    }
  }, { passive: true });
  window.fxSyncTabs = enhanceTabsBars;

  // ---------------- 4. CANVAS MICRO-SPARKS + DIGITAL APPROVAL SEAL ----------------
  function burstSparks(x, y) {
    if (prefersReduced) return;
    const canvas = document.createElement('canvas');
    canvas.className = 'fx-spark-canvas';
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
    document.body.appendChild(canvas);
    const ctx = canvas.getContext('2d');
    const colors = ['#38BDF8', '#34D399', '#FBBF24', '#A78BFA', '#F8FAFC'];
    const particles = Array.from({ length: 24 }, (_, i) => {
      const angle = (Math.PI * 2 * i) / 24 + (Math.random() - 0.5) * 0.3;
      const speed = 2.4 + Math.random() * 4.4;
      return {
        x, y,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 1.2,
        r: 1.8 + Math.random() * 2.4,
        color: colors[i % colors.length],
        alpha: 1,
      };
    });

    let frame = 0;
    function step() {
      frame++;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      let alive = false;
      for (const p of particles) {
        p.x += p.vx;
        p.y += p.vy;
        p.vy += 0.14;
        p.vx *= 0.96;
        p.alpha -= 0.028;
        if (p.alpha > 0.02) {
          alive = true;
          ctx.globalAlpha = p.alpha;
          ctx.fillStyle = p.color;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      if (alive && frame < 45) requestAnimationFrame(step);
      else canvas.remove();
    }
    requestAnimationFrame(step);
  }

  function showDigitalSeal(label = 'تم الاعتماد والحفظ الرقمي') {
    let seal = document.getElementById('fxDigitalSeal');
    if (seal) seal.remove();
    seal = document.createElement('div');
    seal.id = 'fxDigitalSeal';
    seal.className = 'fx-seal';
    seal.innerHTML = `
      <svg class="fx-seal-ring" viewBox="0 0 44 44" width="38" height="38" aria-hidden="true">
        <circle cx="22" cy="22" r="19" fill="none" stroke="var(--emerald)" stroke-width="2.5" stroke-dasharray="120" stroke-dashoffset="0"/>
        <path d="M13 22.5 L19.5 28.5 L31.5 16" fill="none" stroke="var(--emerald)" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>
      <div>
        <div style="font-weight:700;font-size:13.5px;color:var(--text);">${label}</div>
        <div style="font-size:11.5px;color:var(--emerald);">توقيع خادم المخازن والأرشفة ✓</div>
      </div>`;
    document.body.appendChild(seal);
    setTimeout(() => {
      seal.classList.add('fx-seal-out');
      setTimeout(() => seal.remove(), 320);
    }, 2100);
  }

  window.fxCelebrateSave = function (label) {
    playApprovalChime();
    burstSparks(lastClickPos.x, lastClickPos.y);
    showDigitalSeal(label || 'تم الاعتماد والحفظ الرقمي');
  };

  // Intercept successful mutating API calls (POST / PUT) to trigger Digital Seal + Sparks automatically
  const origFetch = window.fetch.bind(window);
  window.fetch = async function (input, init) {
    const res = await origFetch(input, init);
    try {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      const method = ((init && init.method) || 'GET').toUpperCase();
      if (res.ok && (method === 'POST' || method === 'PUT') && url.includes('/api/') && !url.includes('/api/auth/login') && !url.includes('/api/auth/logout') && !url.includes('/unlock')) {
        window.fxCelebrateSave();
      }
    } catch (_) {}
    return res;
  };

  // ---------------- 5. ANIMATED TELEMETRY KPI COUNTERS ----------------
  function animateKpiValue(el) {
    if (prefersReduced || !el) return;
    const rawText = (el.textContent || '').trim();
    const cleaned = rawText.replace(/,/g, '');
    if (!/^\d+(\.\d+)?$/.test(cleaned)) return;
    const target = parseFloat(cleaned);
    if (el.dataset.fxCountedVal === cleaned) return;
    el.dataset.fxCountedVal = cleaned;

    const decimals = cleaned.includes('.') ? cleaned.split('.')[1].length : 0;
    const duration = 520;
    const start = performance.now();

    function tick(now) {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      const cur = target * eased;
      el.textContent = decimals > 0
        ? cur.toFixed(decimals)
        : Math.round(cur).toLocaleString('en-US');
      if (p < 1) requestAnimationFrame(tick);
      else {
        el.textContent = decimals > 0 ? target.toFixed(decimals) : target.toLocaleString('en-US');
        el.classList.add('fx-kpi-pop');
        setTimeout(() => el.classList.remove('fx-kpi-pop'), 420);
      }
    }
    requestAnimationFrame(tick);
  }

  function scanPhase2(root) {
    enhanceTabsBars(root);
    if (!root || !root.querySelectorAll) return;
    const kpis = root.matches && root.matches('.kpi-value') ? [root] : Array.from(root.querySelectorAll('.kpi-value'));
    kpis.forEach(animateKpiValue);
  }

  function initPhase2() {
    initSoundToggle();
    scanPhase2(document.body);
    if (!window.MutationObserver) return;
    const obs = new MutationObserver((mutations) => {
      for (const m of mutations) {
        if (m.type === 'characterData' && m.target.parentElement && m.target.parentElement.classList.contains('kpi-value')) {
          animateKpiValue(m.target.parentElement);
        }
        for (const node of m.addedNodes) {
          if (node.nodeType === 1) scanPhase2(node);
        }
      }
    });
    obs.observe(document.body, { childList: true, subtree: true, characterData: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initPhase2);
  } else {
    initPhase2();
  }
})();
