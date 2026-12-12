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

  let openTabs = [];
  let activeScreen = '';

  let storageKey = null;
  let allowedScreens = new Map();
  let canCreateMovement=false;

  function resetSession() {
    if (storageKey) { try { sessionStorage.removeItem(storageKey); } catch (_) {} }
    storageKey = null;
    allowedScreens = new Map();
    canCreateMovement=false;
    openTabs=[];
    activeScreen='';
    renderTabsBar();
  }
  function configureSession(identity, items) {
    try { localStorage.removeItem(STORAGE_KEY); } catch (_) {}
    if (!identity || !Array.isArray(items)) { resetSession(); return; }
    allowedScreens = new Map(items.map(i => [i.screen_name,i.title_ar]));
    canCreateMovement=items.some(i=>i.screen_name==='Transactions'&&i.can_add===true);
    storageKey = STORAGE_KEY + ':' + encodeURIComponent(identity);
    const home=allowedScreens.has('Dashboard')?'Dashboard':(items[0]?.screen_name||'');
    openTabs=home?[{screen_name:home,title_ar:allowedScreens.get(home),pinned:true}]:[];
    activeScreen=home;
    try {
      const raw = JSON.parse(sessionStorage.getItem(storageKey) || '[]');
      if (Array.isArray(raw)) for (const t of raw) {
        if (openTabs.length >= MAX_TABS) break;
        if (!t || !allowedScreens.has(t.screen_name) || openTabs.some(x=>x.screen_name===t.screen_name)) continue;
        openTabs.push({screen_name:t.screen_name,title_ar:allowedScreens.get(t.screen_name),pinned:t.pinned===true});
      }
    } catch (_) {}
    saveTabs();
    renderTabsBar();
  }
  function saveTabs() {
    if (!storageKey) return;
    try { sessionStorage.setItem(storageKey, JSON.stringify(openTabs.map(t=>({screen_name:t.screen_name,pinned:t.pinned})))); } catch (_) {}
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

    const previousFocus=document.activeElement;
    const previousScreen=previousFocus?.closest?.('.ws-tab')?.dataset.screen;
    const focusAction=previousFocus?.dataset?.pin?'pin':previousFocus?.dataset?.close?'close':'select';
    const tabsHtml = openTabs.map((t) => {
      const isAct = t.screen_name === activeScreen;
      const canClose = t.screen_name !== 'Dashboard' && !t.pinned;
      return `
        <div class="ws-tab ${isAct ? 'is-active' : ''} ${t.pinned ? 'is-pinned' : ''}" data-screen="${esc(t.screen_name)}">
          <button type="button" class="ws-tab-title" aria-current="${isAct?'page':'false'}">${esc(t.title_ar)}</button>
          ${t.screen_name !== 'Dashboard' ? `<button type="button" class="ws-tab-pin" data-pin="${esc(t.screen_name)}" aria-label="${t.pinned ? 'إلغاء تثبيت ' : 'تثبيت '}${esc(t.title_ar)}" aria-pressed="${t.pinned===true}" title="${t.pinned ? 'إلغاء التثبيت' : 'تثبيت التبويب'}">${t.pinned ? '📌' : '📍'}</button>` : ''}
          ${canClose ? `<button type="button" class="ws-tab-close" data-close="${esc(t.screen_name)}" aria-label="إغلاق ${esc(t.title_ar)}" title="إغلاق التبويب">×</button>` : ''}
        </div>`;
    }).join('');

    bar.innerHTML = `
      <div class="ws-tabs-list" role="navigation" aria-label="تبويبات مساحة العمل">${tabsHtml}</div>
      <div class="ws-tabs-right">
        <button type="button" id="wsQuickNewTxBtn" class="ws-util-btn" ${canCreateMovement?'':'disabled aria-disabled="true"'} title="حركة مخزنية جديدة (Alt+N)">⚡ سند جديد <kbd>Alt+N</kbd></button>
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
        const removeTab = () => {
          openTabs = openTabs.filter(x => x.screen_name !== target);
          saveTabs();
          renderTabsBar();
        };
        if (activeScreen === target && typeof window.moitNavigateToScreen === 'function') {
          const fallback=openTabs.find(x=>x.screen_name!==target)?.screen_name;
          if(fallback)Promise.resolve(window.moitNavigateToScreen(fallback)).then(ok => { if (ok !== false && activeScreen !== target) removeTab(); });
        } else removeTab();
      });
    });

    const qBtn = document.getElementById('wsQuickNewTxBtn');
    if (qBtn) qBtn.addEventListener('click', () => triggerQuickNewTx('ANY'));
    const sBtn = document.getElementById('wsShortcutsBtn');
    if (sBtn) sBtn.addEventListener('click', openShortcutsModal);
    const selected=Array.from(bar.querySelectorAll('.ws-tab')).find(x=>x.dataset.screen===activeScreen);
    const strip=bar.querySelector('.ws-tabs-list');
    if(selected&&strip.scrollWidth>strip.clientWidth){
      const a=selected.getBoundingClientRect(),b=strip.getBoundingClientRect();
      if(a.left<b.left||a.right>b.right)strip.scrollLeft+=a.left<b.left?a.left-b.left:a.right-b.right;
    }
    if(previousScreen){
      const same=Array.from(bar.querySelectorAll('.ws-tab')).find(x=>x.dataset.screen===previousScreen)||selected;
      const focus=same?.querySelector(focusAction==='pin'?'.ws-tab-pin':focusAction==='close'?'.ws-tab-close':'.ws-tab-title')||same?.querySelector('.ws-tab-title');
      focus?.focus({preventScroll:true});
    }
  }

  function registerOpenTab(screenName, titleAr) {
    if (!screenName || !allowedScreens.has(screenName)) return false;
    const existing = openTabs.find(t=>t.screen_name===screenName);
    if (!existing && openTabs.length >= MAX_TABS) {
      const clean = openTabs.findIndex(t => t.screen_name !== 'Dashboard' && t.screen_name !== activeScreen && !t.pinned && !t.dirty);
      if (clean < 0) {
        if (window.showToast) window.showToast('مساحة العمل ممتلئة (6 تبويبات). أغلق تبويباً غير مثبت بعد حفظ مدخلاته.', 'error');
        return false;
      }
      openTabs.splice(clean,1);
    }
    activeScreen = screenName;
    if (!existing) openTabs.push({screen_name:screenName,title_ar:allowedScreens.get(screenName),pinned:false});
    else existing.title_ar = allowedScreens.get(screenName);
    saveTabs();
    renderTabsBar();
    return true;
  }

  function triggerQuickNewTx(txType = 'ANY') {
    if(!canCreateMovement||!['ANY','IN','OUT','TRANSFER'].includes(txType)||topDialog()){
      if(window.showToast)window.showToast('إنشاء حركة جديدة غير متاح في السياق الحالي.','error');
      return false;
    }
    if (activeScreen === 'Transactions') {
      const btn = document.getElementById('newTxBtn');
      if (btn && actionable(btn)) {
        btn.dispatchEvent(new CustomEvent('moit:new-transaction',{detail:{type:txType}}));
        return true;
      }
      return false;
    }
    return typeof window.moitNavigateToScreen === 'function' ?
      window.moitNavigateToScreen('Transactions',{quickNewTxType:txType}) : false;
  }

  function openShortcutsModal() {
    if(topDialog())return;
    let bd = document.getElementById('wsShortcutsBackdrop');
    if (bd) return;
    bd = document.createElement('div');
    bd.id = 'wsShortcutsBackdrop';
    bd.className = 'modal-backdrop open';
    bd.setAttribute('role','dialog');
    bd.setAttribute('aria-modal','true');
    bd.setAttribute('aria-labelledby','wsScTitle');
    const previousFocus = document.activeElement;
    bd.innerHTML = `
      <div class="panel modal-box" style="max-width:620px;">
        <div class="section-head">
          <h3 id="wsScTitle">⌨️ دليل اختصارات لوحة المفاتيح السريعة</h3>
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
    const close = () => {
      bd.remove();
      if (previousFocus?.isConnected) previousFocus.focus({preventScroll:true});
    };
    bd._workspaceClose = close;
    const closeButton = document.getElementById('wsScClose');
    closeButton.addEventListener('click', close);
    bd.addEventListener('keydown', e => {
      if(e.key==='Tab'){e.preventDefault();closeButton.focus();}
      if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close();}
    });
    closeButton.focus({preventScroll:true});
    bd.addEventListener('click', (e) => { if (e.target === bd) close(); });
  }

  function isTypingTarget(el) {
    if (!el) return false;
    const tag = (el.tagName || '').toLowerCase();
    return tag === 'input' || tag === 'textarea' || tag === 'select' || el.isContentEditable;
  }

  function actionable(el) {
    return el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible' &&
      !el.closest('[inert], [aria-hidden="true"], [aria-busy="true"]') && !el.matches(':disabled, [aria-disabled="true"]');
  }
  function topDialog() {
    const layers = Array.from(document.querySelectorAll('.modal-backdrop.open, [role="dialog"][aria-modal="true"], dialog[open]')).filter(el => el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible' && !el.closest('[inert], [aria-hidden="true"]'));
    layers.sort((a,b)=>(Number(getComputedStyle(a).zIndex)||0)-(Number(getComputedStyle(b).zIndex)||0));
    return layers[layers.length-1] || null;
  }
  function activeTarget(selector) {
    const top = topDialog();
    const root = top || document.getElementById(activeScreen === 'Dashboard' ? 'dashboardView' : 'masterView');
    if (!root || !actionable(root)) return null;
    const matches = Array.from(root.querySelectorAll(selector)).filter(actionable);
    return matches.length === 1 ? matches[0] : null;
  }

  function bindGlobalShortcuts() {
    if (document.body.dataset.wsShortcutsBound) return;
    document.body.dataset.wsShortcutsBound = '1';

    document.addEventListener('keydown', (e) => {
      if(e.defaultPrevented||e.isComposing||e.repeat)return;
      const key = (e.key || '').toLowerCase();
      const typing = isTypingTarget(document.activeElement);

      // Esc closes shortcuts modal if open
      if (e.key === 'Escape') {
        const sc = document.getElementById('wsShortcutsBackdrop');
        if (sc) { e.preventDefault(); sc._workspaceClose?.(); return; }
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
        const printBtn = activeTarget('#rfPrint, #tsPrint, #imPrint, #oilPrint, #auditPrintBtn, #fsPrintBtn, #agPrintBtn');
        if (printBtn) {
          e.preventDefault();
          printBtn.click();
          return;
        }
      }

      // Alt shortcuts work everywhere
      if (e.altKey && !e.ctrlKey && !e.metaKey && !topDialog() && !e.defaultPrevented) {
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
        const sEl = activeTarget('#txSearch, #arcSearch, #iSearch, #mSearch, #cSearch, #afSearch, #rfSearch, #invLineSearch');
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
    try { localStorage.removeItem(STORAGE_KEY); } catch (_) {}
    bindGlobalShortcuts();
    renderTabsBar();
  });

  window.WorkspacePro = {
    registerOpenTab,
    configureSession,
    resetSession,
    openShortcutsModal,
    triggerQuickNewTx,
  };
})();
