/* Unified Luminous Glass RTL Pagination Component (v6.9 PagerPro)
 * Exposes window.PagerPro = { render, getSavedSize, debounce }
 */
(() => {
  'use strict';

  function getSavedSize(storageKey, defaultSize = 25) {
    try {
      const v = Number(localStorage.getItem(storageKey));
      if ([10, 20, 25, 30, 50, 100].includes(v)) return v;
    } catch (_) {}
    return defaultSize;
  }

  function saveSize(storageKey, size) {
    if (!storageKey) return;
    try { localStorage.setItem(storageKey, String(size)); } catch (_) {}
  }

  function debounce(fn, ms = 300) {
    let t = null;
    const schedule = function (...args) {
      clearTimeout(t);
      t = setTimeout(() => {
        if (!schedule.owner || schedule.owner.isConnected) fn.apply(this, args);
      }, ms);
    };
    schedule.cancel = () => clearTimeout(t);
    return schedule;
  }

  function buildPageList(page, totalPages) {
    if (totalPages <= 7) {
      return Array.from({ length: totalPages }, (_, i) => i + 1);
    }
    const pages = [1];
    const start = Math.max(2, page - 1);
    const end = Math.min(totalPages - 1, page + 1);
    if (start > 2) pages.push('...');
    for (let p = start; p <= end; p++) pages.push(p);
    if (end < totalPages - 1) pages.push('...');
    pages.push(totalPages);
    return pages;
  }

  function render(container, opts) {
    if (!container) return;
    const {
      page = 1,
      pageSize = 25,
      totalCount = 0,
      totalPages = Math.max(1, Math.ceil((totalCount || 0) / Math.max(1, pageSize))),
      pageSizes = [20, 25, 50, 100],
      storageKey = '',
      onChange = null,
    } = opts || {};

    const curPage = Math.max(1, Math.min(Number(page) || 1, totalPages));
    const total = Number(totalCount) || 0;
    const startRow = total === 0 ? 0 : (curPage - 1) * pageSize + 1;
    const endRow = Math.min(total, curPage * pageSize);

    const nums = buildPageList(curPage, totalPages);
    const numsHtml = nums.map((n) => {
      if (n === '...') return '<span class="pager-dots">…</span>';
      return `<button type="button" class="pager-btn ${n === curPage ? 'is-active' : ''}" data-p="${n}">${n}</button>`;
    }).join('');

    const sizeOpts = pageSizes.map((sz) =>
      `<option value="${sz}" ${Number(pageSize) === sz ? 'selected' : ''}>${sz} / صفحة</option>`
    ).join('');

    container.innerHTML = `
      <div class="pager-pro-bar">
        <div class="pager-pro-info">
          عرض <strong>${startRow.toLocaleString('en-US')}–${endRow.toLocaleString('en-US')}</strong> من أصل <strong>${total.toLocaleString('en-US')}</strong> سجل
          <span class="pager-pro-sep">·</span>
          صفحة <strong class="mono">${curPage}</strong> / <strong class="mono">${totalPages}</strong>
        </div>
        <div class="pager-pro-controls">
          <button type="button" class="pager-btn" data-p="1" ${curPage <= 1 ? 'disabled' : ''} title="الصفحة الأولى">«</button>
          <button type="button" class="pager-btn" data-p="${curPage - 1}" ${curPage <= 1 ? 'disabled' : ''} title="السابقة">‹</button>
          ${numsHtml}
          <button type="button" class="pager-btn" data-p="${curPage + 1}" ${curPage >= totalPages ? 'disabled' : ''} title="التالية">›</button>
          <button type="button" class="pager-btn" data-p="${totalPages}" ${curPage >= totalPages ? 'disabled' : ''} title="الأخيرة">»</button>
          <select class="select pager-size-sel" aria-label="عدد السجلات في الصفحة">${sizeOpts}</select>
        </div>
      </div>`;

    container.querySelectorAll('.pager-btn[data-p]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextP = Number(btn.dataset.p);
        if (!Number.isFinite(nextP) || nextP === curPage || nextP < 1 || nextP > totalPages) return;
        if (onChange) onChange(nextP, pageSize);
      });
    });

    const sel = container.querySelector('.pager-size-sel');
    if (sel) {
      sel.addEventListener('change', () => {
        const newSize = Number(sel.value) || 25;
        saveSize(storageKey, newSize);
        if (onChange) onChange(1, newSize);
      });
    }
  }

  const composing = new WeakSet();
  const latest = new WeakMap();

  // Search results replace their input. Do not detach an active composition
  // or apply an older response after the user changes the text.
  function searchCurrent(container, id) {
    const field = container.querySelector('#' + id);
    if (!field) return () => true;
    const value = field.value, token = {};
    latest.set(field, token);
    return () => field.isConnected && latest.get(field) === token &&
      !composing.has(field) && field.value === value;
  }

  function bindSearch(field, schedule) {
    schedule.owner = field;
    field.addEventListener('compositionstart', () => {
      composing.add(field);
      schedule.cancel();
    });
    field.addEventListener('input', e => {
      if (!e.isComposing && !composing.has(field)) schedule(field.value);
    });
    field.addEventListener('compositionend', () => {
      composing.delete(field);
      if (field.isConnected) schedule(field.value);
    });
  }

  window.PagerPro = { render, getSavedSize, debounce, bindSearch, searchCurrent };

  window.captureInputFocus = function () {
    const ae = document.activeElement;
    if (!ae || !ae.id || (ae.tagName !== 'INPUT' && ae.tagName !== 'TEXTAREA')) return null;
    return { id: ae.id, start: ae.selectionStart, end: ae.selectionEnd, direction: ae.selectionDirection, left: ae.scrollLeft, top: ae.scrollTop };
  };
  window.restoreInputFocus = function (snap) {
    if (!snap || !snap.id) return;
    const el = document.getElementById(snap.id);
    if (!el) return;
    el.focus({ preventScroll: true });
    try {
      const len = (el.value || '').length;
      const s = snap.start == null ? len : Math.min(snap.start, len);
      const e = snap.end == null ? len : Math.min(snap.end, len);
      el.setSelectionRange(s, e, snap.direction || 'none');
      el.scrollLeft = snap.left || 0;
      el.scrollTop = snap.top || 0;
    } catch (_) {}
  };

})();
