/**
 * v19.0 Phase 2 — Value Added Tax (VAT) Return & GL Reconciliation UI
 * Screen: VatReturn
 */
(function () {
  'use strict';

  function fmtNum(val) {
    const n = Number(val || 0);
    return n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function treatmentBadge(tr) {
    const map = {
      STANDARD: ['خاضع قياسي', 'badge-info'],
      ZERO_RATED: ['صفري 0%', 'badge-success'],
      EXEMPT: ['معفى', 'badge-warn'],
      DISABLED: ['بدون ضريبة', 'badge-muted'],
    };
    const [lbl, cls] = map[tr] || [tr || '—', 'badge-muted'];
    return `<span class="badge ${cls}">${lbl}</span>`;
  }

  async function renderVatReturn(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    const today = new Date();
    const defaultFrom = `${today.getFullYear()}-01-01`;
    const defaultTo = today.toISOString().slice(0, 10);

    container.innerHTML = `
      <div class="glass-card" id="vatReturnRoot" style="padding:18px;margin-bottom:16px;">
        <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;justify-content:space-between;margin-bottom:16px;">
          <div>
            <h3 style="margin:0 0 4px 0;font-size:18px;">إقرار ضريبة القيمة المضافة (VAT Return)</h3>
            <div style="font-size:12.5px;color:var(--muted);">مطابقة حية بين فواتير المبيعات والمشتريات المرحّلة وحسابي الأستاذ العام (210401 مخرجات / 1107 مدخلات)</div>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end;">
            <div>
              <label style="display:block;font-size:11.5px;color:var(--muted);margin-bottom:4px;">من تاريخ</label>
              <input id="vatDateFrom" type="date" class="input" value="${defaultFrom}" style="min-width:140px;">
            </div>
            <div>
              <label style="display:block;font-size:11.5px;color:var(--muted);margin-bottom:4px;">إلى تاريخ</label>
              <input id="vatDateTo" type="date" class="input" value="${defaultTo}" style="min-width:140px;">
            </div>
            <button id="vatRefreshBtn" class="btn btn-primary" type="button">تحديث الإقرار</button>
            ${item.can_print === true ? '<button id="vatPrintBtn" class="btn btn-secondary" type="button">طباعة الإقرار</button>' : ''}
          </div>
        </div>
        <div id="vatReturnBody"><div style="padding:24px;text-align:center;color:var(--muted);">جاري تحميل بيانات الإقرار الضريبي...</div></div>
      </div>
    `;

    const printButton = container.querySelector('#vatPrintBtn');
    const fromInput = container.querySelector('#vatDateFrom');
    const toInput = container.querySelector('#vatDateTo');
    let version = 0;
    let loaded = null;
    function syncPrint() {
      if (printButton) printButton.disabled = !loaded ||
        loaded.from !== fromInput.value || loaded.to !== toInput.value;
    }
    for (const field of [fromInput, toInput]) {
      field.addEventListener('input', syncPrint);
      field.addEventListener('change', syncPrint);
    }

    async function loadData() {
      const requestVersion = ++version;
      loaded = null;
      syncPrint();
      const dFrom = fromInput.value || defaultFrom;
      const dTo = toInput.value || defaultTo;
      fromInput.value = dFrom;
      toInput.value = dTo;
      const bodyEl = document.getElementById('vatReturnBody');
      bodyEl.innerHTML = `<div style="padding:24px;text-align:center;color:var(--muted);">جاري تحميل بيانات الإقرار الضريبي...</div>`;
      try {
        const data = await apiFetch(`/api/vat/return?date_from=${encodeURIComponent(dFrom)}&date_to=${encodeURIComponent(dTo)}`);
        if (requestVersion !== version || !bodyEl.isConnected) return;
        const org = data.organization || {};
        const ss = data.sales_summary || {};
        const ps = data.purchases_summary || {};
        const net = data.net_position || {};
        const gl = data.gl_reconciliation || {};
        const recColor = gl.is_reconciled ? 'var(--success, #10b981)' : 'var(--danger, #ef4444)';
        const incomplete = data.data_quality && !data.data_quality.complete;
        const recLabel = incomplete ? 'الإقرار غير مكتمل — تفاصيل تاريخية أو تخصيص ضريبي يحتاج تدقيقًا' : (gl.is_reconciled ? 'مطابق للأستاذ العام 100%' : 'يوجد فارق مع الأستاذ العام');

        const salesRowsHtml = (data.sales_invoices || []).length
          ? data.sales_invoices.map((r) => `
              <tr>
                <td class="mono">${escapeHtml(r.invoice_no)}</td>
                <td class="mono">${escapeHtml(r.invoice_date)}</td>
                <td>${escapeHtml(r.party_name)}</td>
                <td class="mono">${escapeHtml(r.party_tax_no || '—')}</td>
                <td>${treatmentBadge(r.vat_treatment)}</td>
                <td class="mono">${fmtNum(r.vat_rate)}%</td>
                <td class="mono">${fmtNum(r.taxable_base)}</td>
                <td class="mono" style="font-weight:700;">${fmtNum(r.vat_amount_base)}</td>
                <td class="mono">${fmtNum(r.net_total_base)}</td>
              </tr>
            `).join('')
          : `<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:16px;">لا توجد فواتير مبيعات مرحّلة ضمن الفترة المحددة.</td></tr>`;

        const purchRowsHtml = (data.purchase_invoices || []).length
          ? data.purchase_invoices.map((r) => `
              <tr>
                <td class="mono">${escapeHtml(r.invoice_no)}</td>
                <td class="mono">${escapeHtml(r.invoice_date)}</td>
                <td>${escapeHtml(r.party_name)}</td>
                <td class="mono">${escapeHtml(r.party_tax_no || '—')}</td>
                <td>${treatmentBadge(r.vat_treatment)}</td>
                <td class="mono">${fmtNum(r.vat_rate)}%</td>
                <td class="mono">${fmtNum(r.taxable_base)}</td>
                <td class="mono" style="font-weight:700;">${fmtNum(r.vat_amount_base)}</td>
                <td class="mono">${fmtNum(r.net_total_base)}</td>
              </tr>
            `).join('')
          : `<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:16px;">لا توجد فواتير مشتريات مرحّلة ضمن الفترة المحددة.</td></tr>`;

        bodyEl.innerHTML = `
          <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;padding:10px 14px;border-radius:10px;background:var(--surface-soft, rgba(148,163,184,0.08));margin-bottom:16px;font-size:13px;">
            <div><strong>المنشأة:</strong> ${escapeHtml(org.org_display_name || 'المنشأة')} &nbsp;|&nbsp; <strong>الرقم الضريبي:</strong> <span class="mono">${escapeHtml(org.org_tax_no || 'غير محدد')}</span></div>
            <div><strong>حالة الوحدة:</strong> ${org.mod_vat ? 'مفعّلة' : 'معطّلة (عرض تاريخي)'} &nbsp;|&nbsp; <strong>النسبة الافتراضية:</strong> <span class="mono">${fmtNum(org.default_vat_rate)}%</span></div>
          </div>

          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:18px;">
            <div class="glass-card" style="padding:14px;">
              <div style="font-size:12px;color:var(--muted);">ضريبة المخرجات (المبيعات — 210401)</div>
              <div class="mono" style="font-size:22px;font-weight:800;margin-top:6px;">${fmtNum(net.output_vat_base)}</div>
              <div style="font-size:11.5px;color:var(--muted);margin-top:4px;">عدد الفواتير: ${ss.invoices_count || 0}</div>
            </div>
            <div class="glass-card" style="padding:14px;">
              <div style="font-size:12px;color:var(--muted);">ضريبة المدخلات المستردة (المشتريات — 1107)</div>
              <div class="mono" style="font-size:22px;font-weight:800;margin-top:6px;">${fmtNum(net.input_vat_base)}</div>
              <div style="font-size:11.5px;color:var(--muted);margin-top:4px;">عدد الفواتير: ${ps.invoices_count || 0}</div>
            </div>
            <div class="glass-card" style="padding:14px;">
              <div style="font-size:12px;color:var(--muted);">${escapeHtml(net.position_label_ar || 'صافي الضريبة')}</div>
              <div class="mono" style="font-size:22px;font-weight:800;margin-top:6px;">${fmtNum(net.net_vat_payable_base)}</div>
              <div style="font-size:11.5px;color:var(--muted);margin-top:4px;">المخرجات − المدخلات</div>
            </div>
            <div class="glass-card" style="padding:14px;border-inline-start:4px solid ${recColor};">
              <div style="font-size:12px;color:var(--muted);">مطابقة الأستاذ العام (GL)</div>
              <div style="font-size:14.5px;font-weight:700;color:${recColor};margin-top:8px;">${recLabel}</div>
              <div class="mono" style="font-size:11.5px;color:var(--muted);margin-top:4px;">فارق مخرجات: ${fmtNum(gl.variance_output_base)} | مدخلات: ${fmtNum(gl.variance_input_base)}</div>
            </div>
          </div>

          ${incomplete ? `<div class="glass-card" role="alert" style="padding:12px;margin-bottom:12px;border-inline-start:4px solid var(--danger, #ef4444);">لا يعتمد هذا الإقرار قبل مراجعة الحالات غير المحسومة (${data.data_quality.issues.length}). ${data.data_quality.issues.map(r => `${escapeHtml(r.kind)} #${escapeHtml(String(r.document_id))}: ${escapeHtml(r.reason)}`).join(' | ')}</div>` : ''}
          <h4 style="margin:0 0 8px 0;font-size:15px;">ملخص بنود الإقرار الضريبي</h4>
          <div style="overflow-x:auto;margin-bottom:20px;">
            <table class="table" style="width:100%;">
              <thead>
                <tr>
                  <th>البند</th>
                  <th>المبلغ الخاضع / الأساس</th>
                  <th>مبلغ الضريبة</th>
                </tr>
              </thead>
              <tbody>
                <tr><td>1. المبيعات الخاضعة للنسبة القياسية</td><td class="mono">${fmtNum(ss.standard_taxable_base)}</td><td class="mono" style="font-weight:700;">${fmtNum(ss.output_vat_base)}</td></tr>
                <tr><td>2. المبيعات الخاضعة بنسبة 0% (صفرية)</td><td class="mono">${fmtNum(ss.zero_rated_base)}</td><td class="mono">0.00</td></tr>
                <tr><td>3. المبيعات المعفاة من الضريبة</td><td class="mono">${fmtNum(ss.exempt_base)}</td><td class="mono">0.00</td></tr>
                <tr><td>4. المشتريات الخاضعة للنسبة القياسية (الضريبة المستردة فقط في العمود الأخير)</td><td class="mono">${fmtNum(ps.standard_taxable_base)}</td><td class="mono" style="font-weight:700;">${fmtNum(ps.input_vat_base)}</td></tr>
                <tr><td>5. المشتريات الصفرية (0%) والمعفاة</td><td class="mono">${fmtNum((ps.zero_rated_base || 0) + (ps.exempt_base || 0))}</td><td class="mono">0.00</td></tr>
                <tr style="font-weight:800;background:var(--surface-soft, rgba(148,163,184,0.08));">
                  <td>6. صافي ضريبة القيمة المضافة المستحقة / (القابلة للاسترداد)</td>
                  <td class="mono">—</td>
                  <td class="mono">${fmtNum(net.net_vat_payable_base)}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <h4 style="margin:0 0 8px 0;font-size:15px;">تفاصيل فواتير المبيعات (ضريبة المخرجات)</h4>
          <div style="overflow-x:auto;margin-bottom:20px;">
            <table class="table" style="width:100%;">
              <thead>
                <tr>
                  <th>رقم الفاتورة</th><th>التاريخ</th><th>العميل</th><th>الرقم الضريبي</th>
                  <th>المعالجة</th><th>النسبة</th><th>الأساس الخاضع</th><th>الضريبة</th><th>الصافي</th>
                </tr>
              </thead>
              <tbody>${salesRowsHtml}</tbody>
            </table>
          </div>

          <h4 style="margin:0 0 8px 0;font-size:15px;">تفاصيل فواتير المشتريات (ضريبة المدخلات)</h4>
          <div style="overflow-x:auto;">
            <table class="table" style="width:100%;">
              <thead>
                <tr>
                  <th>رقم الفاتورة</th><th>التاريخ</th><th>المورد</th><th>الرقم الضريبي</th>
                  <th>المعالجة</th><th>النسبة</th><th>الأساس الخاضع</th><th>الضريبة</th><th>الصافي</th>
                </tr>
              </thead>
              <tbody>${purchRowsHtml}</tbody>
            </table>
          </div>
        `;
        loaded = {from: dFrom, to: dTo};
        syncPrint();
      } catch (err) {
        if (requestVersion !== version || !bodyEl.isConnected) return;
        bodyEl.innerHTML = `<div style="padding:18px;color:var(--danger, #ef4444);">تعذّر تحميل الإقرار الضريبي: ${escapeHtml(err.message || String(err))}</div>`;
      }
    }

    document.getElementById('vatRefreshBtn').addEventListener('click', loadData);
    document.getElementById('vatPrintBtn')?.addEventListener('click', () => {
      syncPrint();
      if (!printButton || printButton.disabled) return;
      if (window.ErpPrintPro && typeof window.ErpPrintPro.printElement === 'function') {
        window.ErpPrintPro.printElement(document.getElementById('vatReturnRoot'), 'إقرار ضريبة القيمة المضافة');
      } else {
        window.showToast?.('تعذرت تهيئة الطباعة. أعد تحميل الصفحة.');
      }
    });

    await loadData();
  }

  window.VatReturnUI = {
    canHandle(screenName) {
      return screenName === 'VatReturn';
    },
    async render(item, container, ctx) {
      if (item.screen_name === 'VatReturn') {
        await renderVatReturn(item, container, ctx);
      }
    },
  };
})();
