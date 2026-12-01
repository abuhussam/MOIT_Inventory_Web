/* Proactive Alerts Center (Phase 3 — Bell Popover + Dashboard Panel)
 * Strictly enforces Zero-Stock (balance == 0), Oil-Due Vehicles, and Open Annual Inventories.
 */
(() => {
  'use strict';

  const alertsState = {
    data: null,
    isOpen: false,
    helpers: null,
  };

  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function navigateToAlert(screenName, tabName, balanceFilter) {
    closePopover();
    if (balanceFilter) window.__moitPendingBalanceFilter = balanceFilter;
    if (typeof window.moitNavigateToScreen === 'function') {
      window.moitNavigateToScreen(screenName, { tab: tabName });
    }
  }

  function closePopover() {
    alertsState.isOpen = false;
    const pop = document.getElementById('alertsPopover');
    if (pop) pop.classList.remove('open');
  }

  function renderBellBadge(data) {
    const badge = document.getElementById('alertsBellBadge');
    const bellBtn = document.getElementById('alertsBellBtn');
    if (!badge || !bellBtn) return;

    const total = data ? Number(data.total_count || 0) : 0;
    const critical = data ? Number(data.critical_count || 0) : 0;

    badge.textContent = total > 99 ? '99+' : String(total);
    badge.style.display = total > 0 ? 'inline-flex' : 'none';
    badge.classList.toggle('badge-critical', critical > 0);
    badge.classList.toggle('badge-warning', critical === 0 && total > 0);
    bellBtn.classList.toggle('has-alerts', total > 0);
  }

  function buildAlertRowsHtml(items, emptyText) {
    if (!items || !items.length) {
      return `<div class="alert-empty-row">${emptyText}</div>`;
    }
    return items
      .slice(0, 8)
      .map(
        (it) => `
        <button type="button" class="alert-pop-item sev-${esc(it.severity)}"
                data-screen="${esc(it.target_screen)}" data-tab="${esc(it.target_tab || '')}" data-bfilter="${it.category === 'zero_stock' ? 'ZERO' : ''}">
          <span class="alert-sev-dot"></span>
          <div class="alert-pop-body">
            <div class="alert-pop-title">${esc(it.title)}</div>
            <div class="alert-pop-sub">${esc(it.subtitle)}</div>
            <div class="alert-pop-meta">${esc(it.meta)}</div>
          </div>
        </button>`
      )
      .join('');
  }

  function renderPopover(data) {
    const pop = document.getElementById('alertsPopover');
    if (!pop) return;
    const c = (data && data.counts) || {};
    const total = (data && data.total_count) || 0;

    pop.innerHTML = `
      <div class="alerts-pop-head">
        <div>
          <strong>مركز التنبيهات الاستباقية</strong>
          <div style="font-size:11.5px;color:var(--muted);">
            ${total > 0 ? `${total} تنبيه نشط يتطلب المتابعة` : 'جميع المؤشرات المخزنية سليمة'}
          </div>
        </div>
        <button type="button" id="alertsRefreshPopBtn" class="btn btn-ghost" style="padding:4px 8px;font-size:12px;">↻ تحديث</button>
      </div>
      <div class="alerts-pop-scroll">
        <div class="alerts-cat-label">
          <span>🔴 أصناف رصيدها صفر (Zero Stock)</span>
          <span class="pill ${c.zero_stock > 0 ? 'pill-out' : 'pill-ok'}">${c.zero_stock || 0}</span>
        </div>
        ${buildAlertRowsHtml(data?.zero_stock, 'لا توجد أصناف وصلت إلى رصيد صفر.')}

        <div class="alerts-cat-label">
          <span>🛢️ استحقاق تغيير زيوت المركبات</span>
          <span class="pill ${c.oil_total > 0 ? 'pill-phase' : 'pill-ok'}">${c.oil_total || 0}</span>
        </div>
        ${buildAlertRowsHtml(data?.oil_alerts, 'جميع المركبات ضمن النطاق الآمن للزيت.')}

        <div class="alerts-cat-label">
          <span>📋 جلسات الجرد السنوي المفتوحة</span>
          <span class="pill ${c.open_inventories > 0 ? 'pill-transfer' : 'pill-ok'}">${c.open_inventories || 0}</span>
        </div>
        ${buildAlertRowsHtml(data?.open_inventories, 'لا توجد جلسات جرد سنوي مفتوحة حالياً.')}
      </div>
    `;

    const refBtn = pop.querySelector('#alertsRefreshPopBtn');
    if (refBtn) refBtn.addEventListener('click', (e) => { e.stopPropagation(); refresh(); });

    pop.querySelectorAll('.alert-pop-item').forEach((btn) => {
      btn.addEventListener('click', () => {
        navigateToAlert(btn.dataset.screen, btn.dataset.tab, btn.dataset.bfilter);
      });
    });
  }

  function renderDashboardPanel(data) {
    const box = document.getElementById('proactiveAlertsBox');
    if (!box) return;
    const c = (data && data.counts) || {};
    const allItems = [
      ...(data?.zero_stock || []),
      ...(data?.oil_alerts || []),
      ...(data?.open_inventories || []),
    ];

    const summaryPills = `
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px;">
        <button type="button" class="alert-summary-chip ${c.zero_stock > 0 ? 'sev-critical' : 'sev-ok'}" data-screen="Reports" data-tab="balances">
          <span>أصناف رصيدها صفر:</span>
          <strong>${c.zero_stock || 0}</strong>
        </button>
        <button type="button" class="alert-summary-chip ${c.oil_overdue > 0 ? 'sev-critical' : (c.oil_soon > 0 ? 'sev-warning' : 'sev-ok')}" data-screen="Reports" data-tab="oil">
          <span>زيوت متأخرة / قريبة:</span>
          <strong>${c.oil_overdue || 0} / ${c.oil_soon || 0}</strong>
        </button>
        <button type="button" class="alert-summary-chip ${c.open_inventories > 0 ? 'sev-warning' : 'sev-ok'}" data-screen="AnnualInventory" data-tab="">
          <span>جلسات جرد مفتوحة:</span>
          <strong>${c.open_inventories || 0}</strong>
        </button>
      </div>
    `;

    if (!allItems.length) {
      box.innerHTML = summaryPills + `
        <div style="padding:18px;border-radius:12px;background:rgba(16,185,129,0.08);border:1px solid rgba(16,185,129,0.25);color:var(--emerald);font-weight:600;text-align:center;">
          ✓ الوضع التشغيلي مستقر — لا توجد أصناف برصيد صفر أو مركبات متأخرة عن تغيير الزيت أو جلسات جرد معلّقة.
        </div>`;
    } else {
      box.innerHTML = summaryPills + `
        <div class="alerts-dash-grid">
          ${allItems
            .slice(0, 6)
            .map(
              (it) => `
              <button type="button" class="alert-dash-card sev-${esc(it.severity)}"
                      data-screen="${esc(it.target_screen)}" data-tab="${esc(it.target_tab || '')}" data-bfilter="${it.category === 'zero_stock' ? 'ZERO' : ''}">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                  <span class="alert-dash-title">${esc(it.title)}</span>
                  <span class="pill ${it.severity === 'critical' ? 'pill-out' : 'pill-phase'}" style="font-size:11px;">
                    ${it.category === 'zero_stock' ? 'رصيد صفر' : (it.category === 'oil_due' ? 'صيانة زيت' : 'جرد مفتوح')}
                  </span>
                </div>
                <div class="alert-dash-sub">${esc(it.subtitle)}</div>
                <div class="alert-dash-meta">${esc(it.meta)}</div>
              </button>`
            )
            .join('')}
        </div>`;
    }

    box.querySelectorAll('[data-screen]').forEach((el) => {
      el.addEventListener('click', () => navigateToAlert(el.dataset.screen, el.dataset.tab, el.dataset.bfilter || (el.dataset.tab === 'balances' ? 'ZERO' : '')));
    });
  }

  async function refresh() {
    if (!alertsState.helpers || !alertsState.helpers.apiFetch) return null;
    try {
      const data = await alertsState.helpers.apiFetch('/api/alerts/summary');
      alertsState.data = data;
      renderBellBadge(data);
      renderPopover(data);
      renderDashboardPanel(data);
      return data;
    } catch (_) {
      return null;
    }
  }

  function init(helpers) {
    alertsState.helpers = helpers;
    const bellBtn = document.getElementById('alertsBellBtn');
    const pop = document.getElementById('alertsPopover');
    if (bellBtn && pop && !bellBtn.dataset.bound) {
      bellBtn.dataset.bound = '1';
      bellBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        alertsState.isOpen = !alertsState.isOpen;
        pop.classList.toggle('open', alertsState.isOpen);
        if (alertsState.isOpen && !alertsState.data) refresh();
      });
      document.addEventListener('click', (e) => {
        if (alertsState.isOpen && !pop.contains(e.target) && e.target !== bellBtn) {
          closePopover();
        }
      });
      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && alertsState.isOpen) closePopover();
      });
    }
    window.addEventListener('moit:alerts-refresh', () => refresh());
    return refresh();
  }

  window.AlertsUI = {
    init,
    refresh,
    getState: () => alertsState.data,
  };
})();
