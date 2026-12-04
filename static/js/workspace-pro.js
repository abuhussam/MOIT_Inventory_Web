/* Productivity & Navigation Pro (v7.4):
 * 1. Multi-Tab Open Workspace Bar (up to 6 tabs, pin/close, localStorage persistence)
 * 2. Global Keyboard Shortcuts (/, Alt+N, Alt+1/2/3, Ctrl+S, Ctrl+P, Alt+D, Shift+?)
 * 3. Luminous Glass Keyboard Shortcuts Cheat-Sheet Modal
 * Exposes window.WorkspacePro = { registerOpenTab, openShortcutsModal }
 */
(() => {
  'use strict';

  const STORAGE_KEY = 'moit_workspace_tabs_v1';
  const MAX_TABS = 6;

  let openTabs = [
    { screen_name: 'Dashboard', title_ar: 'لوحة القيادة', pinned: true },
  ];
  let activeScreen = 'Dashboard';

  function loadSavedTabs() {
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
      if (Array.isArray(raw) && raw.length) {
        openTabs = raw.slice(0, MAX_TABS);
        if (!openTabs.some((t) => t.screen_name === 'Dashboard')) {
          openTabs.unshift({ screen_name: 'Dashboard', title_ar: 'لوحة القيادة', pinned: true });
        }
      }
    } catch (_) {}
  }

  function saveTabs() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(openTabs)); } catch (_) {}
  }

  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function ensureBarMount() {
    let bar = document.getElementById('workspaceTabsBar');
    if (bar) return bar;
    const mainArea = document.querySelector('.main-area');
    const content = document.querySelector('.content');
    if (!mainArea || !content) return null;
    bar = document.createElement('div');
    bar.id = 'workspaceTabsBar';
    bar.className = 'ws-tabs-bar';
    mainArea.insertBefore(bar, content);
    return bar;
  }

  function renderTabsBar() {
    const bar = ensureBarMount();
    if (!bar) return;

    const tabsHtml = openTabs.map((t) => {
      const isAct = t.screen_name === activeScreen;
      const canClose = t.screen_name !== 'Dashboard' && !t.pinned;
      return `
        <div class="ws-tab ${isAct ? 'is-active' : ''} ${t.pinned ? 'is-pinned' : ''}" data-screen="${esc(t.screen_name)}">
          <span class="ws-tab-title">${esc(t.title_ar)}</span>
          ${t.screen_name !== 'Dashboard' ? `<button type="button" class="ws-tab-pin" data-pin="${esc(t.screen_name)}" title="${t.pinned ? 'إلغاء التثبيت' : 'تثبيت التبويب'}">${t.pinned ? '📌' : '📍'}</button>` : ''}
          ${canClose ? `<button type="button" class="ws-tab-close" data-close="${esc(t.screen_name)}" title="إغلاق التبويب">×</button>` : ''}
        </div>`;
    }).join('');

    bar.innerHTML = `
      <div class="ws-tabs-list">${tabsHtml}</div>
      <div class="ws-tabs-right">
        <button type="button" id="wsQuickNewTxBtn" class="ws-util-btn" title="حركة مخزنية جديدة (Alt+N)">⚡ سند جديد <kbd>Alt+N</kbd></button>
        <button type="button" id="wsShortcutsBtn" class="ws-util-btn" title="دليل اختصارات لوحة المفاتيح (Shift+?)">⌨️ اختصارات</button>
      </div>`;

    bar.querySelectorAll('.ws-tab').forEach((el) => {
      el.addEventListener('click', (e) => {
        if (e.target.closest('.ws-tab-close') || e.target.closest('.ws-tab-pin')) return;
        const scr = el.dataset.screen;
        if (typeof window.moitNavigateToScreen === 'function') {
          window.moitNavigateToScreen(scr);
        }
      });
    });

    bar.querySelectorAll('.ws-tab-pin').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const t = openTabs.find((x) => x.screen_name === btn.dataset.pin);
        if (t) { t.pinned = !t.pinned; saveTabs(); renderTabsBar(); }
      });
    });

    bar.querySelectorAll('.ws-tab-close').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const target = btn.dataset.close;
        openTabs = openTabs.filter((x) => x.screen_name !== target);
        saveTabs();
        if (activeScreen === target && typeof window.moitNavigateToScreen === 'function') {
          window.moitNavigateToScreen('Dashboard');
        } else {
          renderTabsBar();
        }
      });
    });

    const qBtn = document.getElementById('wsQuickNewTxBtn');
    if (qBtn) qBtn.addEventListener('click', () => triggerQuickNewTx('ANY'));
    const sBtn = document.getElementById('wsShortcutsBtn');
    if (sBtn) sBtn.addEventListener('click', openShortcutsModal);
  }

  function registerOpenTab(screenName, titleAr) {
    if (!screenName) return;
    activeScreen = screenName;
    const existing = openTabs.find((t) => t.screen_name === screenName);
    if (!existing) {
      if (openTabs.length >= MAX_TABS) {
        const dropIdx = openTabs.findIndex((t) => t.screen_name !== 'Dashboard' && !t.pinned);
        if (dropIdx >= 0) openTabs.splice(dropIdx, 1);
      }
      openTabs.push({ screen_name: screenName, title_ar: titleAr || screenName, pinned: false });
      saveTabs();
    } else if (titleAr && existing.title_ar !== titleAr) {
      existing.title_ar = titleAr;
      saveTabs();
    }
    renderTabsBar();
  }

  function triggerQuickNewTx(txType = 'ANY') {
    window.__moitQuickNewTxType = txType;
    if (activeScreen === 'Transactions') {
      const btn = document.getElementById('newTxBtn');
      if (btn) btn.click();
    } else if (typeof window.moitNavigateToScreen === 'function') {
      window.moitNavigateToScreen('Transactions');
    }
  }

  function openShortcutsModal() {
    let bd = document.getElementById('wsShortcutsBackdrop');
    if (bd) bd.remove();
    bd = document.createElement('div');
    bd.id = 'wsShortcutsBackdrop';
    bd.className = 'modal-backdrop open';
    bd.innerHTML = `
      <div class="panel modal-box" style="max-width:620px;">
        <div class="section-head">
          <h3>⌨️ دليل اختصارات لوحة المفاتيح السريعة</h3>
          <button type="button" id="wsScClose" class="btn btn-ghost btn-sm">✕</button>
        </div>
        <div class="ws-sc-grid">
          <div class="ws-sc-row"><span>البحث الشامل والفوري (شاشات + بيانات)</span><kbd>Ctrl + K</kbd></div>
          <div class="ws-sc-row"><span>التركيز الفوري على خانة البحث في الشاشة</span><kbd>/</kbd></div>
          <div class="ws-sc-row"><span>إنشاء حركة مخزنية جديدة فوراً</span><kbd>Alt + N</kbd></div>
          <div class="ws-sc-row"><span>إنشاء سند قبض (IN) مباشرة</span><kbd>Alt + 1</kbd></div>
          <div class="ws-sc-row"><span>إنشاء سند صرف (OUT) مباشرة</span><kbd>Alt + 2</kbd></div>
          <div class="ws-sc-row"><span>إنشاء سند تحويل (TRANSFER) مباشرة</span><kbd>Alt + 3</kbd></div>
          <div class="ws-sc-row"><span>البحث السريع عن صنف داخل السند</span><kbd>F2</kbd></div>
          <div class="ws-sc-row"><span>حفظ النموذج المفتوح حالياً</span><kbd>Ctrl + S</kbd></div>
          <div class="ws-sc-row"><span>طباعة التقرير الحالي (A4 + QR)</span><kbd>Ctrl + P</kbd></div>
          <div class="ws-sc-row"><span>العودة إلى لوحة القيادة الرئيسية</span><kbd>Alt + D</kbd></div>
          <div class="ws-sc-row"><span>إغلاق أي نافذة منبثقة</span><kbd>Esc</kbd></div>
          <div class="ws-sc-row"><span>فتح دليل الاختصارات هذا</span><kbd>Shift + ?</kbd></div>
        </div>
      </div>`;
    document.body.appendChild(bd);
    const close = () => bd.remove();
    document.getElementById('wsScClose').addEventListener('click', close);
    bd.addEventListener('click', (e) => { if (e.target === bd) close(); });
  }

  function isTypingTarget(el) {
    if (!el) return false;
    const tag = (el.tagName || '').toLowerCase();
    return tag === 'input' || tag === 'textarea' || tag === 'select' || el.isContentEditable;
  }

  function bindGlobalShortcuts() {
    if (document.body.dataset.wsShortcutsBound) return;
    document.body.dataset.wsShortcutsBound = '1';

    document.addEventListener('keydown', (e) => {
      const key = (e.key || '').toLowerCase();
      const typing = isTypingTarget(document.activeElement);

      // Esc closes shortcuts modal if open
      if (e.key === 'Escape') {
        const sc = document.getElementById('wsShortcutsBackdrop');
        if (sc) { sc.remove(); return; }
      }

      // Ctrl+S: Save currently open modal form
      if ((e.ctrlKey || e.metaKey) && key === 's') {
        if (e.defaultPrevented) return;
        e.preventDefault();
        if (e.repeat || e.isComposing) return;
        const visible = el => el.getClientRects().length > 0 &&
          getComputedStyle(el).visibility === 'visible' && !el.closest('[inert], [aria-hidden="true"]');
        const layers = Array.from(document.querySelectorAll('.modal-backdrop.open, [role="dialog"][aria-modal="true"], dialog[open]')).filter(visible);
        layers.sort((a, b) => (Number(getComputedStyle(a).zIndex) || 0) - (Number(getComputedStyle(b).zIndex) || 0));
        const top = layers[layers.length - 1];
        if (!top || !top.contains(document.activeElement) || top.matches('.closing, [aria-busy="true"]')) return;
        const form = document.activeElement.closest('form');
        if (!form || !top.contains(form) || form.matches('[aria-busy="true"]')) return;
        const buttons = Array.from(form.querySelectorAll('button[type="submit"]')).filter(el => visible(el) && !el.matches(':disabled, [aria-disabled="true"], [aria-busy="true"]'));
        if (buttons.length === 1 && form.reportValidity()) buttons[0].click();
        return;
      }

      // Ctrl+P: Print active report / audit A4
      if ((e.ctrlKey || e.metaKey) && key === 'p') {
        const printBtn = document.querySelector('#rfPrint, #tsPrint, #imPrint, #oilPrint, #auditPrintBtn');
        if (printBtn) {
          e.preventDefault();
          printBtn.click();
          return;
        }
      }

      // Alt shortcuts work everywhere
      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        if (key === 'n') { e.preventDefault(); triggerQuickNewTx('ANY'); return; }
        if (key === '1') { e.preventDefault(); triggerQuickNewTx('IN'); return; }
        if (key === '2') { e.preventDefault(); triggerQuickNewTx('OUT'); return; }
        if (key === '3') { e.preventDefault(); triggerQuickNewTx('TRANSFER'); return; }
        if (key === 'd') {
          e.preventDefault();
          if (typeof window.moitNavigateToScreen === 'function') window.moitNavigateToScreen('Dashboard');
          return;
        }
      }

      if (typing) return;

      // '/' focuses active search input
      if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const sEl = document.querySelector('#txSearch, #arcSearch, #iSearch, #mSearch, #cSearch, #afSearch, #rfSearch, #invLineSearch');
        if (sEl) {
          e.preventDefault();
          sEl.focus();
          sEl.select && sEl.select();
          return;
        }
      }

      // '?' opens keyboard shortcuts cheat-sheet
      if (e.key === '?' && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        openShortcutsModal();
      }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    loadSavedTabs();
    bindGlobalShortcuts();
    renderTabsBar();
  });

  window.WorkspacePro = {
    registerOpenTab,
    openShortcutsModal,
    triggerQuickNewTx,
  };
})();
