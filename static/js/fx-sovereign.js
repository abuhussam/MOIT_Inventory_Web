(() => {
  'use strict';

  const EMBLEM_SVG = `
    <svg viewBox="0 0 64 64" width="44" height="44" aria-hidden="true">
      <defs>
        <linearGradient id="sovGold" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#FDE68A"/>
          <stop offset="50%" stop-color="#F59E0B"/>
          <stop offset="100%" stop-color="#B45309"/>
        </linearGradient>
      </defs>
      <rect x="4" y="4" width="56" height="56" rx="14" fill="#062330" stroke="url(#sovGold)" stroke-width="2.2"/>
      <path d="M32 14 L48 22 L48 36 C48 45 41 51 32 54 C23 51 16 45 16 36 L16 22 Z" fill="rgba(245,158,11,0.14)" stroke="url(#sovGold)" stroke-width="2"/>
      <path d="M23 31 L32 26 L41 31 L41 41 L32 46 L23 41 Z" fill="none" stroke="#34D399" stroke-width="2" stroke-linejoin="round"/>
      <path d="M23 31 L32 36 L41 31 M32 36 L32 46" fill="none" stroke="#34D399" stroke-width="1.8"/>
    </svg>`;

  // ---------------- 1. RADIANT AURORA PRISM & CONSTELLATION SPLASH (v7.3) ----------------
  function showSovereignSplash(force = false) {
    try {
      if (!force && sessionStorage.getItem('moit_inv_splash_seen') === '1') return;
      sessionStorage.setItem('moit_inv_splash_seen', '1');
    } catch (_) {}

    let el = document.getElementById('fxSovereignSplash');
    if (el) el.remove();

    el = document.createElement('div');
    el.id = 'fxSovereignSplash';
    el.className = 'prism-splash';
    el.innerHTML = `
      <div class="prism-aurora-bg">
        <div class="prism-orb orb-cyan"></div>
        <div class="prism-orb orb-violet"></div>
        <div class="prism-orb orb-magenta"></div>
        <div class="prism-orb orb-emerald"></div>
        <div class="prism-orb orb-gold"></div>
      </div>
      <canvas id="prismSplashCanvas" class="prism-canvas"></canvas>

      <div class="prism-top-bar">
        <span class="prism-ver-pill">✨ AURORA PRISM · v7.3 TURBO</span>
        <button type="button" id="sovSkipBtn" class="prism-skip-btn">تخطي المقدمة »</button>
      </div>

      <div class="prism-stage">
        <div class="prism-card">
          <div class="prism-card-inner">
            <div class="prism-emblem-shell">
              <div class="prism-ring ring-outer"></div>
              <div class="prism-ring ring-mid"></div>
              <div class="prism-ring ring-inner"></div>
              <div class="prism-core-badge">${EMBLEM_SVG}</div>
            </div>

            <h1 class="prism-title">المنظومة الموحدة للحسابات والمخازن والأرشفة</h1>
            <div class="prism-sub">نظام ERP متكامل للحسابات والمبيعات والمخازن والأرشفة الإلكترونية</div>

            <div class="prism-chips">
              <div class="prism-chip chip-emerald" data-step="1">
                <span class="prism-chip-dot"></span>
                <span>قاعدة البيانات والفهارس</span>
                <span class="mono prism-chip-tag">SQL-TURBO</span>
              </div>
              <div class="prism-chip chip-cyan" data-step="2">
                <span class="prism-chip-dot"></span>
                <span>الحركات والجرد والترقيم</span>
                <span class="mono prism-chip-tag">TX-ATOMIC</span>
              </div>
              <div class="prism-chip chip-violet" data-step="3">
                <span class="prism-chip-dot"></span>
                <span>خزنة الأرشفة والشجرة الذكية</span>
                <span class="mono prism-chip-tag">DMS-VAULT</span>
              </div>
              <div class="prism-chip chip-gold" data-step="4">
                <span class="prism-chip-dot"></span>
                <span>التنبيهات والتدقيق وQR</span>
                <span class="mono prism-chip-tag">QR-AUDIT</span>
              </div>
            </div>

            <div class="prism-prog-area">
              <div class="prism-prog-head">
                <span id="sovProgLabel">جاري إطلاق المحرك الفائق والواجهات...</span>
                <strong id="sovProgPct" class="mono prism-pct">0%</strong>
              </div>
              <div class="prism-prog-track">
                <div id="sovProgFill" class="prism-prog-fill"><span class="prism-comet"></span></div>
              </div>
            </div>
          </div>
        </div>
      </div>`;
    document.body.appendChild(el);

    // Live vibrant constellation particle canvas
    let rafId = 0;
    const canvas = document.getElementById('prismSplashCanvas');
    if (canvas && canvas.getContext) {
      const ctx = canvas.getContext('2d');
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const resize = () => {
        canvas.width = window.innerWidth * dpr;
        canvas.height = window.innerHeight * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      };
      resize();
      const palette = ['#22D3EE', '#34D399', '#A78BFA', '#F472B6', '#FBBF24'];
      const pts = Array.from({ length: 48 }, () => ({
        x: Math.random() * window.innerWidth,
        y: Math.random() * window.innerHeight,
        vx: (Math.random() - 0.5) * 0.9,
        vy: (Math.random() - 0.5) * 0.9,
        r: 1.6 + Math.random() * 2.4,
        c: palette[Math.floor(Math.random() * palette.length)],
      }));

      const tick = () => {
        const w = window.innerWidth, h = window.innerHeight;
        ctx.clearRect(0, 0, w, h);
        for (let i = 0; i < pts.length; i++) {
          const p = pts[i];
          p.x += p.vx; p.y += p.vy;
          if (p.x < 0 || p.x > w) p.vx *= -1;
          if (p.y < 0 || p.y > h) p.vy *= -1;
          for (let j = i + 1; j < pts.length; j++) {
            const q = pts[j];
            const dist = Math.hypot(p.x - q.x, p.y - q.y);
            if (dist < 135) {
              ctx.strokeStyle = p.c;
              ctx.globalAlpha = (1 - dist / 135) * 0.28;
              ctx.lineWidth = 1;
              ctx.beginPath();
              ctx.moveTo(p.x, p.y);
              ctx.lineTo(q.x, q.y);
              ctx.stroke();
            }
          }
          ctx.globalAlpha = 0.85;
          ctx.fillStyle = p.c;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;
        rafId = requestAnimationFrame(tick);
      };
      rafId = requestAnimationFrame(tick);
    }

    let closed = false;
    const dismiss = () => {
      if (closed) return;
      closed = true;
      if (rafId) cancelAnimationFrame(rafId);
      el.classList.add('prism-splash-out');
      setTimeout(() => el.remove(), 460);
    };
    document.getElementById('sovSkipBtn').addEventListener('click', dismiss);

    const steps = [
      { pct: 26, step: 1, msg: 'تنشيط فهارس البحث الفوري وقاعدة البيانات...' },
      { pct: 54, step: 2, msg: 'تجهيز محرك الحركات والترقيم الذكي...' },
      { pct: 81, step: 3, msg: 'تشغيل خزنة الأرشفة والشجرة التفاعلية...' },
      { pct: 100, step: 4, msg: 'اكتملت التهيئة — أهلاً بك في المنظومة' },
    ];
    steps.forEach((s, i) => {
      setTimeout(() => {
        if (closed) return;
        const fill = document.getElementById('sovProgFill');
        const pctEl = document.getElementById('sovProgPct');
        const lbl = document.getElementById('sovProgLabel');
        const chk = el.querySelector(`.prism-chip[data-step="${s.step}"]`);
        if (fill) fill.style.width = `${s.pct}%`;
        if (pctEl) pctEl.textContent = `${s.pct}%`;
        if (lbl) lbl.textContent = s.msg;
        if (chk) chk.classList.add('is-lit');
      }, 240 + i * 440);
    });
    setTimeout(dismiss, 2400);
  }

  window.replaySovereignSplash = () => showSovereignSplash(true);

  // ---------------- 2. SOVEREIGN EMERALD-TEAL TOP COMMAND BAR ----------------
  function injectSovereignCommandBar() {
    const mainArea = document.querySelector('.main-area');
    const topbar = document.querySelector('.topbar');
    if (!mainArea || !topbar || document.getElementById('sovTopBanner')) return;

    const banner = document.createElement('div');
    banner.id = 'sovTopBanner';
    banner.className = 'sov-top-banner';
    banner.innerHTML = `
      <div class="sov-top-row">
        <div class="sov-brand-wrap">
          <div class="sov-brand-emblem">${EMBLEM_SVG}</div>
          <div>
            <div class="sov-brand-title">المنظومة الموحدة للحسابات والمخازن والأرشفة</div>
            <div class="sov-brand-sub">نظام ERP متكامل للحسابات والمخازن والأرشفة · SQL Server · 40 شاشة</div>
          </div>
        </div>
        <div class="sov-pills-row">
          <button type="button" class="sov-pill sov-p-emerald" data-jump="ExecutiveKPIs">📊 المؤشرات التنفيذية</button>
          <button type="button" class="sov-pill sov-p-cyan" data-jump="GeneralJournal">📒 اليومية العامة</button>
          <button type="button" class="sov-pill sov-p-emerald" data-jump="Transactions">⇄ الحركات المخزنية</button>
          <button type="button" class="sov-pill sov-p-cyan" data-jump="AnnualInventory">📋 الجرد السنوي</button>
          <button type="button" class="sov-pill sov-p-violet" data-jump="Reports">📊 مركز التقارير والزيوت</button>
          <button type="button" class="sov-pill sov-p-gold" data-jump="Archive">🔐 خزنة الأرشيف DMS</button>
          <button type="button" class="sov-pill sov-p-teal" id="sovReplayBtn">✨ سينمائي</button>
        </div>
      </div>`;
    mainArea.insertBefore(banner, topbar);

    const updateAuthorization=()=>banner.querySelectorAll('[data-jump]').forEach(b=>{
      b.disabled=window.moitCanNavigateToScreen?.(b.dataset.jump)!==true;
      b.setAttribute('aria-disabled',String(b.disabled));
    });
    document.addEventListener('moit:authorized-navigation',updateAuthorization);
    updateAuthorization();
    banner.querySelectorAll('[data-jump]').forEach(b=>b.onclick=()=>{
      if(!b.disabled)window.moitNavigateToScreen?.(b.dataset.jump);
    });
    document.getElementById('sovReplayBtn').addEventListener('click', () => showSovereignSplash(true));

  }

  // ---------------- 3. SOVEREIGN DARK EMERALD ENGINE BANNER INSIDE DASHBOARD ----------------
  function injectDashboardSovereignCard() {
    const dash = document.getElementById('dashboardView');
    if (!dash || document.getElementById('sovDashCard')) return;
    const card = document.createElement('div');
    card.id = 'sovDashCard';
    card.className = 'sov-engine-banner';
    card.innerHTML = `
      <div class="sov-engine-emblem">${EMBLEM_SVG}</div>
      <div style="flex:1;min-width:260px;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:10px;">
          <strong style="font-size:16px;color:#ECFDF5;">✓ منظومة المخازن والأرشفة تعمل بكامل القنوات التشغيلية</strong>
          <span class="sov-engine-chip">منظومة ERP متكاملة · 40 شاشة</span>
        </div>
        <div class="sov-stage-chips">
          <span class="sov-s-chip">1. المخازن والتصنيفات الشجرية</span>
          <span class="sov-s-chip">2. محرك الحركات والرصيد اللحظي</span>
          <span class="sov-s-chip">3. الجرد السنوي والتسويات</span>
          <span class="sov-s-chip">4. رادار استحقاق الزيوت والتقارير</span>
          <span class="sov-s-chip">5. خزنة الأرشيف السري DMS</span>
        </div>
        <div class="sov-engine-bar"><div class="sov-engine-bar-fill"></div></div>
      </div>`;
    const kpiGrid = dash.querySelector('.kpi-grid');
    if (kpiGrid) kpiGrid.insertAdjacentElement('afterend', card);
  }

  function boot() {
    if (document.querySelector('.app-shell')) {
      injectSovereignCommandBar();
      injectDashboardSovereignCard();
      showSovereignSplash(false);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
