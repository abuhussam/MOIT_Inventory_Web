/* Item 360° Slide-Over Glass Drawer (v7.5)
 * Shows full item profile, per-store live balances, conversion units, and latest 5 movements.
 * Exposes window.ItemDrawer360 = { open }
 */
(() => {
  'use strict';

  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  async function open(itemId, apiFetchFn) {
    const fetcher = apiFetchFn || (async (url) => {
      const r = await fetch(url, { credentials: 'same-origin' });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || 'تعذر تحميل بطاقة الصنف.');
      return d;
    });

    let bd = document.getElementById('itemDrawer360Backdrop');
    if (bd) bd.remove();
    bd = document.createElement('div');
    bd.id = 'itemDrawer360Backdrop';
    bd.className = 'drawer360-backdrop open';
    bd.innerHTML = `
      <aside class="drawer360-panel">
        <div class="drawer360-head">
          <div>
            <div style="font-size:11.5px;color:#2DD4BF;font-weight:700;">بطاقة الصنف الشاملة 360°</div>
            <h3 id="d360Title" style="margin:2px 0 0;">جاري التحميل...</h3>
          </div>
          <button type="button" id="d360Close" class="btn btn-ghost btn-sm">✕</button>
        </div>
        <div id="d360Body" class="drawer360-body">
          <div style="padding:36px;text-align:center;color:var(--muted);">جاري تجميع الأرصدة والحركات...</div>
        </div>
      </aside>`;
    document.body.appendChild(bd);

    const close = () => bd.remove();
    document.getElementById('d360Close').addEventListener('click', close);
    bd.addEventListener('click', (e) => { if (e.target === bd) close(); });

    try {
      const res = await fetcher(`/api/master/items/${itemId}/summary360`);
      const it = res.item || {};
      const bals = res.store_balances || [];
      const units = res.units || [];
      const movs = res.recent_movements || [];
      const totalQty = Number(res.total_balance || 0);

      document.getElementById('d360Title').textContent = `${it.item_code || ''} — ${it.item_name || ''}`;
      document.getElementById('d360Body').innerHTML = `
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px;">
          <span class="pill ${totalQty <= 0 ? 'pill-out' : 'pill-ok'}">إجمالي الرصيد: ${totalQty} ${esc(it.unit_name || '')}</span>${res.total_breakdown ? `<span class="pill pill-phase">التفصيل: ${esc(res.total_breakdown)}</span>` : ''}
          <span class="pill pill-transfer">المخازن: ${bals.length}</span>
          <span class="pill pill-phase">التصنيف: ${esc(it.category_path || '—')}</span>
        </div>

        <h4 class="d360-sec-title">📦 الأرصدة الحية حسب المخزن</h4>
        <div class="d360-list">
          ${bals.length ? bals.map((b) => `
            <div class="d360-row">
              <div style="min-width:0;">
                <div style="font-size:13px;">${esc(b.store_path)}</div>
                ${b.unit_breakdown ? `<div style="font-size:11px;color:#2DD4BF;margin-top:2px;">${esc(b.unit_breakdown)}</div>` : ''}
              </div>
              <span class="pill ${Number(b.quantity) === 0 ? 'pill-out' : 'pill-ok'} mono">${b.quantity} ${esc(it.unit_name || '')}</span>
            </div>`).join('') : '<div class="d360-empty">لا توجد أرصدة مسجلة لهذا الصنف حالياً.</div>'}
        </div>

        <h4 class="d360-sec-title">⚖️ وحدات القياس ومعاملات التحويل</h4>
        <div class="d360-list">
          ${units.length ? units.map((u) => `
            <div class="d360-row">
              <span>${esc(u.unit_name)} ${u.is_default ? '<span class="pill pill-ok" style="font-size:10.5px;">افتراضية</span>' : ''}</span>
              <span class="mono" style="color:#7DD3FC;">× ${u.conversion_factor}</span>
            </div>`).join('') : `<div class="d360-empty">الوحدة الأساسية فقط: ${esc(it.unit_name || '—')}</div>`}
        </div>

        <h4 class="d360-sec-title">🔄 أحدث الحركات على الصنف</h4>
        <div class="d360-list">
          ${movs.length ? movs.map((m) => `
            <div class="d360-row">
              <div>
                <div class="mono" style="font-weight:700;font-size:12.5px;">${esc(m.trans_no)} · ${esc(m.trans_type_ar)}</div>
                <div style="font-size:11.5px;color:#94A3B8;">${esc(m.trans_date)} — ${esc(m.store_path || '')}</div>
              </div>
              <span class="pill ${m.trans_type === 'IN' ? 'pill-in' : (m.trans_type === 'OUT' ? 'pill-out' : 'pill-transfer')} mono">${m.quantity} ${esc(m.unit_name || '')}</span>
            </div>`).join('') : '<div class="d360-empty">لا توجد حركات مسجلة لهذا الصنف بعد.</div>'}
        </div>`;
    } catch (err) {
      document.getElementById('d360Body').innerHTML = `<div style="padding:24px;color:#FB7185;text-align:center;">${esc(err.message)}</div>`;
    }
  }

  window.ItemDrawer360 = { open };
})();
