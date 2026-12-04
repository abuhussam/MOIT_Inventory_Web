(() => {
  'use strict';

  const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // 1. Ambient Neural Nodes Canvas (inline fixed positioning guarantees zero top blank space)
  function initNeuralCanvas() {
    if (prefersReduced || document.getElementById('fxNeuralBg')) return;
    const canvas = document.createElement('canvas');
    canvas.id = 'fxNeuralBg';
    canvas.className = 'fx-neural-bg';
    canvas.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:0;';
    document.body.insertBefore(canvas, document.body.firstChild);
    const ctx = canvas.getContext('2d');
    if (!ctx) { canvas.remove(); return; }
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    let rafId = 0;
    let lastFrame = 0;
    let suspended = false;
    const frameInterval = 1000 / 30;
    const canRun = () => !suspended && !document.hidden && !motion.matches && canvas.isConnected;
    const stop = () => {
      if (rafId) cancelAnimationFrame(rafId);
      rafId = 0;
      lastFrame = 0;
    };
    const schedule = () => { if (!rafId && canRun()) rafId = requestAnimationFrame(draw); };
    const sync = () => {
      if (!canRun()) { stop(); if (motion.matches) ctx.clearRect(0,0,w,h); }
      else schedule();
    };

    let w = (canvas.width = window.innerWidth);
    let h = (canvas.height = window.innerHeight);
    window.addEventListener('resize', () => {
      w = canvas.width = window.innerWidth;
      h = canvas.height = window.innerHeight;
    }, { passive: true });

    const mouse = { x: -9999, y: -9999 };
    window.addEventListener('pointermove', (e) => { mouse.x = e.clientX; mouse.y = e.clientY; }, { passive: true });

    const nodes = Array.from({ length: 24 }, () => ({
      x: Math.random() * w,
      y: Math.random() * h,
      vx: (Math.random() - 0.5) * 0.38,
      vy: (Math.random() - 0.5) * 0.38,
      r: 1.5 + Math.random() * 1.6,
    }));

    function draw(timestamp) {
      rafId = 0;
      if (!canRun()) return;
      if (!lastFrame || timestamp - lastFrame >= frameInterval) {
        const elapsed = lastFrame ? Math.min(timestamp - lastFrame, 100) / (1000 / 60) : 1;
        lastFrame = timestamp;
        ctx.clearRect(0, 0, w, h);
        const isLight = document.documentElement.getAttribute('data-theme') === 'light';
        const nodeColor = isLight ? 'rgba(29, 78, 216, 0.22)' : 'rgba(56, 189, 248, 0.32)';
        const lineRgb = isLight ? '29, 78, 216' : '56, 189, 248';

        for (let i = 0; i < nodes.length; i++) {
          const n = nodes[i];
          n.x += n.vx * elapsed;
          n.y += n.vy * elapsed;
          if (n.x < 0 || n.x > w) n.vx *= -1;
          if (n.y < 0 || n.y > h) n.vy *= -1;

          ctx.fillStyle = nodeColor;
          ctx.beginPath();
          ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
          ctx.fill();

          for (let j = i + 1; j < nodes.length; j++) {
            const m = nodes[j];
            const dist = Math.hypot(n.x - m.x, n.y - m.y);
            if (dist < 150) {
              const alpha = (1 - dist / 150) * (isLight ? 0.10 : 0.15);
              ctx.strokeStyle = `rgba(${lineRgb}, ${alpha.toFixed(3)})`;
              ctx.lineWidth = 1;
              ctx.beginPath();
              ctx.moveTo(n.x, n.y);
              ctx.lineTo(m.x, m.y);
              ctx.stroke();
            }
          }

          const mDist = Math.hypot(n.x - mouse.x, n.y - mouse.y);
          if (mDist < 165) {
            const alpha = (1 - mDist / 165) * (isLight ? 0.16 : 0.26);
            ctx.strokeStyle = `rgba(16, 185, 129, ${alpha.toFixed(3)})`;
            ctx.lineWidth = 1.1;
            ctx.beginPath();
            ctx.moveTo(n.x, n.y);
            ctx.lineTo(mouse.x, mouse.y);
            ctx.stroke();
          }
        }
      }
      schedule();
    }
    document.addEventListener('visibilitychange', sync);
    motion.addEventListener('change', sync);
    window.addEventListener('pagehide', () => { suspended = true; stop(); });
    window.addEventListener('pageshow', () => { suspended = false; sync(); });
    sync();
  }

  // 2. Smooth Cyber Wipe Transition Between Screens
  function triggerCyberWipe() {
    if (prefersReduced) return;
    let wipe = document.getElementById('fxCyberWipe');
    if (wipe) wipe.remove();
    wipe = document.createElement('div');
    wipe.id = 'fxCyberWipe';
    wipe.className = 'fx-cyber-wipe';
    document.body.appendChild(wipe);
    setTimeout(() => wipe.remove(), 420);
  }

  document.addEventListener('click', (e) => {
    if (e.target.closest && e.target.closest('.sidebar .nav-item[data-screen]')) {
      triggerCyberWipe();
    }
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initNeuralCanvas);
  } else {
    initNeuralCanvas();
  }
})();
