(() => {
  'use strict';

  const TAB_ICONS = {
    StockBalances: '📦',
    TransactionsSummary: '⇄',
    ItemMovement: '📈',
    VehicleOilDue: '🛢️',
    PrintSettings: '⚙️',
    directors: '👤',
    entities: '🏛️',
    drivers: '🪪',
    sectors: '🗂️',
    vehicles: '🚙',
  };

  function classifyActionButtons(root) {
    if (!root || !root.querySelectorAll) return;
    const buttons = root.querySelectorAll('button.btn');
    buttons.forEach((btn) => {
      if (btn.dataset.fxStyled || btn.classList.contains('btn-primary') || btn.classList.contains('btn-danger') || btn.classList.contains('btn-ghost')) return;
      const txt = (btn.textContent || '').trim();
      const id = btn.id || '';

      if (id.endsWith('Xlsx') || txt.includes('Excel')) {
        btn.classList.add('btn-excel');
        if (!txt.startsWith('📊')) btn.textContent = `📊 ${txt}`;
        btn.dataset.fxStyled = '1';
      } else if (id.endsWith('Print') || txt.includes('طباعة')) {
        btn.classList.add('btn-print');
        if (!txt.startsWith('🖨️')) btn.textContent = `🖨️ ${txt}`;
        btn.dataset.fxStyled = '1';
      } else if (btn.classList.contains('edit-btn') || btn.classList.contains('edit-v') || btn.classList.contains('edit-l') || btn.classList.contains('edit-u') || txt === 'تعديل') {
        btn.classList.add('btn-gold');
        if (!txt.startsWith('✎')) btn.textContent = `✎ ${txt}`;
        btn.dataset.fxStyled = '1';
      } else if (btn.classList.contains('units-btn') || btn.classList.contains('open-inv') || txt.includes('تحديث') || txt.includes('لقطة')) {
        btn.classList.add('btn-teal');
        btn.dataset.fxStyled = '1';
      }
    });
  }

  function enhanceInnerTabIcons(root) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll('.tabs-bar .tab-btn[data-tab]').forEach((tb) => {
      if (tb.dataset.fxTabIcon) return;
      const icon = TAB_ICONS[tb.dataset.tab];
      if (!icon) return;
      tb.dataset.fxTabIcon = '1';
      tb.innerHTML = `<span class="tab-ico">${icon}</span><span>${tb.textContent}</span>`;
    });
  }

  function runPolish(root) {
    classifyActionButtons(root);
    enhanceInnerTabIcons(root);
    if (window.fxSyncTabs) window.fxSyncTabs();
  }

  function init() {
    runPolish(document.body);
    if (!window.MutationObserver) return;
    const obs = new MutationObserver((mutations) => {
      for (const m of mutations) {
        for (const node of m.addedNodes) {
          if (node.nodeType === 1) runPolish(node);
        }
      }
    });
    obs.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
