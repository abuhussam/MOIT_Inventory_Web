(() => {
  'use strict';

  const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Custom Crisp SVG Icon Set for Every Screen in the Sidebar
  const ICONS = {
    Dashboard: '<path d="M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z"/>',
    Transactions: '<path d="M7 10l-4 4 4 4v-3h10v-2H7v-3zm10-6l4 4-4 4V9H7V7h10V4z"/>',
    AnnualInventory: '<path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2M9 5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2M9 5h6m-6 7l2 2 4-4"/>',
    Reports: '<path d="M4 19h16M7 16V9m5 7V5m5 11v-4"/>',
    Stores: '<path d="M3 9l9-5 9 5v11H3V9zm4 11v-6h10v6"/>',
    Categories: '<path d="M4 6h6v5H4V6zm10 0h6v5h-6V6zM4 14h6v5H4v-5zm10 0h6v5h-6v-5z"/>',
    Items: '<path d="M12 2L3 7v10l9 5 9-5V7l-9-5zm0 2.3L18.5 8 12 11.7 5.5 8 12 4.3zM5 9.8l6 3.4v6.5l-6-3.4V9.8zm14 0v6.5l-6 3.4v-6.5l6-3.4z"/>',
    Units: '<path d="M3 8h18v8H3V8zm4 0v4m4-4v3m4-3v4"/>',
    TransactionLookups: '<path d="M3 15h14l3-4h-3V7H3v8zm3 3a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm10 0a2 2 0 1 0 0-4 2 2 0 0 0 0 4z"/>',
    Archive: '<path d="M4 6h16v4H4V6zm2 4h12v10H6V10zm4 4h4"/>',
    ArchiveReports: '<path d="M6 3h9l5 5v13H6V3zm8 1v5h5M9 15v3m3-5v5m3-3v3"/>',
    ArchiveSecurityGroups: '<path d="M12 3l8 3v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6l8-3z"/>',
    Users: '<path d="M16 11a4 4 0 1 0-8 0 4 4 0 0 0 8 0zm-12 9a8 8 0 0 1 16 0"/>',
    BackupRestore: '<path d="M12 4C7.5 4 4 5.5 4 7.5v9C4 18.5 7.5 20 12 20s8-1.5 8-3.5v-9C20 5.5 16.5 4 12 4zm0 5c-4.5 0-8-1.5-8-3.5M20 12c0 2-3.5 3.5-8 3.5S4 14 4 12"/>',
  };

  function injectSidebarIcons(root) {
    const navButtons = document.querySelectorAll('.sidebar .nav-item[data-screen]');
    navButtons.forEach((btn) => {
      if (btn.dataset.fxIconized) return;
      btn.dataset.fxIconized = '1';
      const sname = btn.dataset.screen;
      const svgPath = ICONS[sname] || ICONS.Dashboard;
      const chip = document.createElement('span');
      chip.className = 'nav-icon-chip';
      chip.innerHTML = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${svgPath}</svg>`;

      const textSpan = btn.querySelector('span');
      const wrap = document.createElement('span');
      wrap.className = 'nav-item-lead';
      wrap.appendChild(chip);
      if (textSpan) wrap.appendChild(textSpan);
      btn.insertBefore(wrap, btn.firstChild);
    });
  }

  // Subtle Magnetic Pull on Primary & Danger Buttons
  if (!prefersReduced) {
    document.addEventListener('pointermove', (e) => {
      const btn = e.target.closest && e.target.closest('.btn-primary, .btn-danger');
      document.querySelectorAll('.fx-mag-active').forEach((el) => {
        if (el !== btn) {
          el.classList.remove('fx-mag-active');
          el.style.transform = '';
        }
      });
      if (!btn || btn.disabled) return;
      const r = btn.getBoundingClientRect();
      const dx = ((e.clientX - r.left) / r.width - 0.5) * 7;
      const dy = ((e.clientY - r.top) / r.height - 0.5) * 5;
      btn.classList.add('fx-mag-active');
      btn.style.transform = `translate(${dx.toFixed(1)}px, ${dy.toFixed(1)}px)`;
    }, { passive: true });
  }

  function initCyberControls() {
    injectSidebarIcons(document.body);
    if (!window.MutationObserver) return;
    const obs = new MutationObserver((mutations) => {
      for (const m of mutations) {
        for (const node of m.addedNodes) {
          if (node.nodeType === 1) injectSidebarIcons(node);
        }
      }
    });
    obs.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initCyberControls);
  } else {
    initCyberControls();
  }
})();
