/**
 * v19.0 Phase 3 — Partial Sales & Purchase Returns UI
 * Screen: PartialReturns
 */
(function () {
  'use strict';

  function fmtNum(v) {
    return Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  async function renderPartialReturns(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeTab = 'sales';

    container.innerHTML = `
      <div class="glass-card" id="partialReturnsRoot" style="padding:18px;margin-bottom:16px;">
        <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;margin-bottom:16px;">
          <div>
            <h3 style="margin:0 0 4px 0;font-size:18px;">المرتجعات الجزئية والكلية (مبيعات ومشتريات)</h3>
            <div style="font-size:12.5px;color:var(--muted);">إصدار إشعارات دائنة/مدينة مع عكس آلي للضريبة والمخزون ومتوسط التكلفة المرجح (WAC) ومنع تجاوز الكمية</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button id="retTabSales" class="btn btn-primary" type="button">مرتجعات المبيعات (إشعار دائن)</button>
            <button id="retTabPurchases" class="btn btn-secondary" type="button">مرتجعات المشتريات (إشعار مدين)</button>
          </div>
        </div>
        <div id="retBuilderArea" style="margin-bottom:18px;"></div>
        <div id="retHistoryArea"></div>
      </div>
    `;

    async function loadTab() {
      const btnS = document.getElementById('retTabSales');
      const btnP = document.getElementById('retTabPurchases');
      if (btnS && btnP) {
        btnS.className = activeTab === 'sales' ? 'btn btn-primary' : 'btn btn-secondary';
        btnP.className = activeTab === 'purchases' ? 'btn btn-primary' : 'btn btn-secondary';
      }
      const builder = document.getElementById('retBuilderArea');
      const history = document.getElementById('retHistoryArea');
      history.innerHTML = `<div style="padding:16px;text-align:center;color:var(--muted);">جاري تحميل سجل المرتجعات...</div>`;

      const isSales = activeTab === 'sales';
      const invEndpoint = isSales ? '/api/sales/invoices?status=POSTED&page_size=50' : '/api/purchasing/invoices?status=POSTED&page_size=50';
      const retEndpoint = isSales ? '/api/returns/sales' : '/api/returns/purchases';

      try {
        const [invRes, retRes] = await Promise.all([apiFetch(invEndpoint), apiFetch(retEndpoint)]);
        const invs = invRes.items || [];
        const rets = retRes.items || [];

        const invOptions = invs.length
          ? invs.map((x) => `<option value="${x.invoice_id}">${escapeHtml(x.invoice_no)} — ${escapeHtml(isSales ? (x.customer_name || '') : (x.supplier_name || ''))} (${fmtNum(x.net_total_base)})</option>`).join('')
          : `<option value="">لا توجد فواتير مرحّلة</option>`;

        builder.innerHTML = `
          <div class="glass-card" style="padding:14px;background:var(--surface-soft, rgba(148,163,184,0.06));">
            <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end;">
              <div style="flex:1;min-width:220px;">
                <label style="display:block;font-size:12px;color:var(--muted);margin-bottom:4px;">${isSales ? 'اختر فاتورة المبيعات الأصلية' : 'اختر فاتورة المشتريات الأصلية'}</label>
                <select id="retOrigInvSelect" class="input" style="width:100%;">${invOptions}</select>
              </div>
              <div style="min-width:160px;">
                <label style="display:block;font-size:12px;color:var(--muted);margin-bottom:4px;">طريقة التسوية</label>
                <select id="retRefundType" class="input" style="width:100%;">
                  <option value="${isSales ? 'CREDIT_NOTE' : 'DEBIT_NOTE'}">${isSales ? 'إشعار دائن على حساب العميل' : 'إشعار مدين على حساب المورد'}</option>
                  <option value="CASH">استرداد نقدي (صندوق)</option>
                  <option value="BANK">استرداد بنكي</option>
                </select>
              </div>
              <button id="retLoadLinesBtn" class="btn btn-secondary" type="button">عرض البنود القابلة للإرجاع</button>
            </div>
            <div id="retEligibleLinesBox" style="margin-top:12px;"></div>
          </div>
        `;

        document.getElementById('retLoadLinesBtn').addEventListener('click', async () => {
          const invId = Number(document.getElementById('retOrigInvSelect').value || 0);
          const box = document.getElementById('retEligibleLinesBox');
          if (!invId) {
            box.innerHTML = `<div style="color:var(--muted);font-size:13px;">يرجى اختيار فاتورة أولًا.</div>`;
            return;
          }
          box.innerHTML = `<div style="color:var(--muted);font-size:13px;">جاري فحص الكميات المتبقية القابلة للإرجاع...</div>`;
          try {
            const elig = await apiFetch(`/api/returns/${isSales ? 'sales' : 'purchases'}/eligible/${invId}`);
            const rows = (elig.lines || []).map((ln) => `
              <tr>
                <td>${escapeHtml(ln.item_name)}</td>
                <td class="mono">${fmtNum(ln.original_quantity)}</td>
                <td class="mono">${fmtNum(ln.already_returned_quantity)}</td>
                <td class="mono" style="font-weight:700;">${fmtNum(ln.remaining_quantity)}</td>
                <td>
                  <input type="number" step="0.01" min="0" max="${ln.remaining_quantity}" value="0"
                    class="input ret-qty-input" data-orig-line="${ln.original_line_id}" style="width:110px;">
                </td>
              </tr>
            `).join('');

            box.innerHTML = `
              <div style="overflow-x:auto;margin-bottom:10px;">
                <table class="table" style="width:100%;">
                  <thead><tr><th>الصنف</th><th>الكمية الأصلية</th><th>مرتجع سابقًا</th><th>المتبقي للإرجاع</th><th>كمية المرتجع الآن</th></tr></thead>
                  <tbody>${rows}</tbody>
                </table>
              </div>
              <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;">
                <input id="retReasonInput" class="input" type="text" placeholder="سبب المرتجع (اختياري)" style="flex:1;min-width:200px;">
                <button id="retSubmitBtn" class="btn btn-primary" type="button">ترحيل المرتجع وعكس القيد</button>
              </div>
            `;

            document.getElementById('retSubmitBtn').addEventListener('click', async () => {
              const lines = [];
              box.querySelectorAll('.ret-qty-input').forEach((inp) => {
                const q = Number(inp.value || 0);
                if (q > 0) lines.push({ original_line_id: Number(inp.dataset.origLine), quantity: q });
              });
              if (!lines.length) {
                if (window.showToast) window.showToast('يرجى إدخال كمية مرتجعة أكبر من صفر لسطر واحد على الأقل.', 'warning');
                return;
              }
              const ok = window.GlassModalPro && window.GlassModalPro.askConfirm
                ? await window.GlassModalPro.askConfirm({
                    title: 'تأكيد ترحيل المرتجع الجزئي',
                    message: 'سيتم عكس الكمية في المخزون وقيد الضريبة والأستاذ العام فورًا. هل تريد المتابعة؟',
                    confirmText: 'تأكيد الترحيل',
                    cancelText: 'إلغاء',
                  })
                : true;
              if (!ok) return;
              try {
                await apiFetch(retEndpoint, {
                  method: 'POST',
                  body: JSON.stringify({
                    original_invoice_id: invId,
                    refund_type: document.getElementById('retRefundType').value,
                    reason: (document.getElementById('retReasonInput').value || '').trim(),
                    lines,
                  }),
                });
                if (window.showToast) window.showToast('تم ترحيل المرتجع الجزئي وعكس القيد والمخزون بنجاح.', 'success');
                await loadTab();
              } catch (err) {
                if (window.showToast) window.showToast(err.message || 'تعذّر ترحيل المرتجع.', 'error');
              }
            });
          } catch (err) {
            box.innerHTML = `<div style="color:var(--danger, #ef4444);">${escapeHtml(err.message || String(err))}</div>`;
          }
        });

        const histRows = rets.length
          ? rets.map((r) => `
              <tr>
                <td class="mono" style="font-weight:700;">${escapeHtml(r.return_no)}</td>
                <td class="mono">${escapeHtml(r.return_date)}</td>
                <td class="mono">${escapeHtml(r.original_invoice_no || ('#' + r.original_invoice_id))}</td>
                <td>${escapeHtml(isSales ? (r.customer_name || '') : (r.supplier_name || ''))}</td>
                <td>${escapeHtml(r.refund_type)}</td>
                <td class="mono">${fmtNum(r.taxable_base)}</td>
                <td class="mono">${fmtNum(r.vat_amount_base)}</td>
                <td class="mono" style="font-weight:700;">${fmtNum(r.net_total_base)}</td>
              </tr>
            `).join('')
          : `<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:16px;">لا توجد مرتجعات مسجّلة حتى الآن.</td></tr>`;

        history.innerHTML = `
          <h4 style="margin:0 0 8px 0;font-size:15px;">${isSales ? 'سجل مرتجعات المبيعات' : 'سجل مرتجعات المشتريات'}</h4>
          <div style="overflow-x:auto;">
            <table class="table" style="width:100%;">
              <thead>
                <tr>
                  <th>رقم المرتجع</th><th>التاريخ</th><th>الفاتورة الأصلية</th>
                  <th>${isSales ? 'العميل' : 'المورد'}</th><th>التسوية</th>
                  <th>الصافي قبل الضريبة</th><th>الضريبة المعكوسة</th><th>الإجمالي</th>
                </tr>
              </thead>
              <tbody>${histRows}</tbody>
            </table>
          </div>
        `;
      } catch (err) {
        history.innerHTML = `<div style="color:var(--danger, #ef4444);padding:14px;">تعذّر تحميل بيانات المرتجعات: ${escapeHtml(err.message || String(err))}</div>`;
      }
    }

    document.getElementById('retTabSales').addEventListener('click', () => { activeTab = 'sales'; loadTab(); });
    document.getElementById('retTabPurchases').addEventListener('click', () => { activeTab = 'purchases'; loadTab(); });

    await loadTab();
  }

  window.PartialReturnsUI = {
    canHandle(screenName) {
      return screenName === 'PartialReturns';
    },
    async render(item, container, ctx) {
      if (item.screen_name === 'PartialReturns') {
        await renderPartialReturns(item, container, ctx);
      }
    },
  };
})();
