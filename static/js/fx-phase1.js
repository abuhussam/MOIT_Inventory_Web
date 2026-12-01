(() => {
  'use strict';

  const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // 1. 60fps Global Cursor Spotlight + Per-Panel Magnetic Border Refraction
  let rafId = 0;
  let lastX = window.innerWidth * 0.5;
  let lastY = window.innerHeight * 0.35;

  function updateSpotlight() {
    rafId = 0;
    document.documentElement.style.setProperty('--mx', `${lastX}px`);
    document.documentElement.style.setProperty('--my', `${lastY}px`);

    const panels = document.querySelectorAll('.panel');
    for (let i = 0; i < panels.length; i++) {
      const el = panels[i];
      const r = el.getBoundingClientRect();
      if (lastX >= r.left - 180 && lastX <= r.right + 180 && lastY >= r.top - 180 && lastY <= r.bottom + 180) {
        el.style.setProperty('--px', `${lastX - r.left}px`);
        el.style.setProperty('--py', `${lastY - r.top}px`);
        el.classList.add('fx-lit');
      } else if (el.classList.contains('fx-lit')) {
        el.classList.remove('fx-lit');
      }
    }
  }

  if (!prefersReduced) {
    window.addEventListener('pointermove', (e) => {
      lastX = e.clientX;
      lastY = e.clientY;
      if (!rafId) rafId = window.requestAnimationFrame(updateSpotlight);
    }, { passive: true });
  }

  // 2. Automatic Staggered Cascade Entrance for Panels, KPI Cards & Table Rows
  function animateNodeTree(root) {
    if (prefersReduced || !root || root.nodeType !== 1) return;

    const cards = root.matches && root.matches('.kpi-card, .section-card')
      ? [root]
      : Array.from(root.querySelectorAll ? root.querySelectorAll('.kpi-card, .section-card') : []);

    cards.forEach((card, idx) => {
      if (card.dataset.fxEntered) return;
      card.dataset.fxEntered = '1';
      card.style.setProperty('--fx-delay', `${Math.min(idx * 45, 220)}ms`);
      card.classList.add('fx-enter-card');
    });

    const rows = root.querySelectorAll ? Array.from(root.querySelectorAll('tbody tr')) : [];
    rows.forEach((tr, idx) => {
      if (tr.dataset.fxEntered) return;
      tr.dataset.fxEntered = '1';
      tr.style.setProperty('--fx-delay', `${Math.min(idx * 26, 260)}ms`);
      tr.classList.add('fx-enter-row');
    });
  }

  function initObserver() {
    animateNodeTree(document.body);
    if (prefersReduced || !window.MutationObserver) return;

    const obs = new MutationObserver((mutations) => {
      for (const m of mutations) {
        for (const node of m.addedNodes) {
          if (node.nodeType === 1) animateNodeTree(node);
        }
      }
    });
    obs.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initObserver);
  } else {
    initObserver();
  }
})();
