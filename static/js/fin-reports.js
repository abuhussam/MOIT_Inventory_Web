/**
 * ERP Phase 6 — Sovereign Luminous Glass Financial Statements & AR/AP Aging UI (v13.5)
 * Screens: FinancialStatements (Trial Balance, Income Statement, Balance Sheet), AgingReports (AR & AP)
 * Zero native dialogs, full RTL, RBAC-gated, live Balance Equation verification & RTL Excel export.
 */
(() => {
  'use strict';

  function toast(msg, type) {
    if (window.showToast) window.showToast(msg, type || 'success');
  }
  function arErr(err, fallback) {
    const m = (err && err.message) ? String(err.message).trim() : '';
    if (!m || /^[A-Za-z0-9_ :.,()/-]+$/.test(m)) return fallback || 'حدث خطأ أثناء تنفيذ العملية، يرجى المحاولة مرة أخرى.';
    return m;
  }

  function fmtNum(v, decimals = 4) {
    if (v == null || v === '' || !Number.isFinite(Number(v))) return 'غير متوفر';
    return Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  }

  function todayIso() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  function yearStartIso() {
    return `${new Date().getFullYear()}-01-01`;
  }

  async function downloadExcel(url, fallbackName) {
    const res = await fetch(url, { credentials: 'same-origin' });
    if (!res.ok) {
      let detail = 'تعذّر تصدير التقرير.';
      try { const j = await res.json(); if (j && j.detail) detail = j.detail; } catch (_) {}
      throw new Error(detail);
    }
    const blob = await res.blob();
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = objUrl;
    a.download = fallbackName || 'financial_report.xlsx';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(objUrl); a.remove(); }, 1000);
  }

  // ==========================================================
  // 1. FINANCIAL STATEMENTS (القوائم المالية الختامية)
  // ==========================================================
  async function renderFinancialStatements(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    const [brRes, ccRes] = await Promise.all([
      apiFetch('/api/accounting/branches'),
      apiFetch('/api/accounting/cost-centers'),
    ]);
    const branches = brRes.items || [];
    const costCenters = ccRes.items || [];

    let tab = 'trial_balance';
    let dateFrom = yearStartIso();
    let dateTo = todayIso();
    let branchId = '';
    let costCenterId = '';

    async function load() {
      let data = null;
      const qs = new URLSearchParams();
      if (tab === 'balance_sheet') {
        qs.set('as_of_date', dateTo);
      } else {
        qs.set('date_from', dateFrom);
        qs.set('date_to', dateTo);
      }
      if (branchId) qs.set('branch_id', branchId);
      if (costCenterId && tab !== 'balance_sheet') qs.set('cost_center_id', costCenterId);

      try {
        const apiUrl = tab === 'trial_balance'
          ? `/api/fin-reports/trial-balance?${qs.toString()}`
          : (tab === 'income_statement'
            ? `/api/fin-reports/income-statement?${qs.toString()}`
            : `/api/fin-reports/balance-sheet?${qs.toString()}`);
        data = await apiFetch(apiUrl);
      } catch (err) {
        toast(arErr(err, 'تعذّر تحميل التقرير المالي.'), 'error');
      }

      const brOpts = ['<option value="">كل الفروع</option>'].concat(branches.map((b) => `<option value="${b.branch_id}" ${String(b.branch_id) === branchId ? 'selected' : ''}>${escapeHtml(b.branch_name)}</option>`)).join('');
      const ccOpts = ['<option value="">كل مراكز التكلفة</option>'].concat(costCenters.map((c) => `<option value="${c.cost_center_id}" ${String(c.cost_center_id) === costCenterId ? 'selected' : ''}>${escapeHtml(c.center_name)}</option>`)).join('');

      let bodyHtml = '';
      if (data && tab === 'trial_balance') {
        const t = data.totals;
        bodyHtml = `
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
            <span class="pill ${data.is_balanced ? 'pill-ok' : 'pill-out'}">${data.is_balanced ? '⚖️ ميزان المراجعة متوازن بدقة 100%' : '⚠️ يوجد فرق في التوازن'}</span>
            <small style="color:var(--muted);">عدد الحسابات المتحركة: ${(data.rows || []).length}</small>
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr><th>الكود</th><th>اسم الحساب</th><th>افتتاحي مدين</th><th>افتتاحي دائن</th><th>حركة مدين</th><th>حركة دائن</th><th>ختامي مدين</th><th>ختامي دائن</th></tr>
              </thead>
              <tbody>
                ${(data.rows || []).map((r) => `
                  <tr>
                    <td class="mono">${escapeHtml(r.account_code)}</td>
                    <td style="font-weight:600;">${escapeHtml(r.account_name)}</td>
                    <td class="mono">${fmtNum(r.opening_debit)}</td>
                    <td class="mono">${fmtNum(r.opening_credit)}</td>
                    <td class="mono">${fmtNum(r.period_debit)}</td>
                    <td class="mono">${fmtNum(r.period_credit)}</td>
                    <td class="mono" style="font-weight:700;color:var(--emerald);">${fmtNum(r.closing_debit)}</td>
                    <td class="mono" style="font-weight:700;color:var(--primary);">${fmtNum(r.closing_credit)}</td>
                  </tr>`).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:20px;">لا توجد قيود مرحلة في هذه الفترة.</td></tr>'}
              </tbody>
              <tfoot>
                <tr style="font-weight:800;background:rgba(45,212,191,0.1);">
                  <td colspan="2">الإجمالي العام</td>
                  <td class="mono">${fmtNum(t.opening_debit)}</td>
                  <td class="mono">${fmtNum(t.opening_credit)}</td>
                  <td class="mono">${fmtNum(t.period_debit)}</td>
                  <td class="mono">${fmtNum(t.period_credit)}</td>
                  <td class="mono">${fmtNum(t.closing_debit)}</td>
                  <td class="mono">${fmtNum(t.closing_credit)}</td>
                </tr>
              </tfoot>
            </table>
          </div>`;
      } else if (data && tab === 'income_statement') {
        bodyHtml = `
          <div class="kpi-grid" style="margin-bottom:16px;">
            <div class="panel kpi-card" style="--kpi-accent:var(--emerald);"><div class="kpi-label">إجمالي الإيرادات</div><div class="kpi-value mono">${fmtNum(data.total_revenue)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--amber);"><div class="kpi-label">تكلفة البضاعة المباعة (COGS)</div><div class="kpi-value mono">${fmtNum(data.total_cogs)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">مجمل الربح (Gross Profit)</div><div class="kpi-value mono">${fmtNum(data.gross_profit)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:${data.net_income >= 0 ? 'var(--emerald)' : 'var(--rose)'};"><div class="kpi-label">صافي الربح / (الخسارة)</div><div class="kpi-value mono">${fmtNum(data.net_income)}</div></div>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>البند / القسم</th><th>الكود</th><th>الحساب</th><th>المبلغ (أساسي)</th></tr></thead>
              <tbody>
                ${(data.revenues || []).map((x) => `<tr><td><span class="pill pill-ok">إيراد</span></td><td class="mono">${escapeHtml(x.account_code)}</td><td>${escapeHtml(x.account_name)}</td><td class="mono">${fmtNum(x.amount_base)}</td></tr>`).join('')}
                ${(data.cogs || []).map((x) => `<tr><td><span class="pill pill-transfer">تكلفة مبيعات</span></td><td class="mono">${escapeHtml(x.account_code)}</td><td>${escapeHtml(x.account_name)}</td><td class="mono">(${fmtNum(x.amount_base)})</td></tr>`).join('')}
                <tr style="font-weight:800;background:rgba(45,212,191,0.08);"><td colspan="3">مجمل الربح (Gross Profit)</td><td class="mono">${fmtNum(data.gross_profit)}</td></tr>
                ${(data.expenses || []).map((x) => `<tr><td><span class="pill pill-out">مصروف تشغيلي</span></td><td class="mono">${escapeHtml(x.account_code)}</td><td>${escapeHtml(x.account_name)}</td><td class="mono">(${fmtNum(x.amount_base)})</td></tr>`).join('')}
                <tr style="font-weight:800;background:rgba(16,185,129,0.14);"><td colspan="3">صافي الربح / (الخسارة) للفترة</td><td class="mono">${fmtNum(data.net_income)}</td></tr>
              </tbody>
            </table>
          </div>`;
      } else if (data && tab === 'balance_sheet') {
        bodyHtml = `
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
            <span class="pill ${data.is_balanced ? 'pill-ok' : 'pill-out'}">${data.is_balanced ? '🏛️ المعادلة المحاسبية متوازنة: الأصول = الخصوم + حقوق الملكية' : '⚠️ المعادلة غير متوازنة'}</span>
          </div>
          <div class="kpi-grid" style="margin-bottom:16px;">
            <div class="panel kpi-card" style="--kpi-accent:var(--emerald);"><div class="kpi-label">إجمالي الأصول</div><div class="kpi-value mono">${fmtNum(data.total_assets)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--rose);"><div class="kpi-label">إجمالي الخصوم</div><div class="kpi-value mono">${fmtNum(data.total_liabilities)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--violet);"><div class="kpi-label">إجمالي حقوق الملكية</div><div class="kpi-value mono">${fmtNum(data.total_equity)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">الخصوم + حقوق الملكية</div><div class="kpi-value mono">${fmtNum(data.total_liabilities_and_equity)}</div></div>
          </div>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px;">
            <div class="table-wrap">
              <table>
                <thead><tr><th colspan="3" style="text-align:center;">الأصول (Assets)</th></tr><tr><th>الكود</th><th>الحساب</th><th>الرصيد</th></tr></thead>
                <tbody>
                  ${(data.assets || []).map((x) => `<tr><td class="mono">${escapeHtml(x.account_code)}</td><td>${escapeHtml(x.account_name)}</td><td class="mono">${fmtNum(x.amount_base)}</td></tr>`).join('') || '<tr><td colspan="3" style="text-align:center;color:var(--muted);">—</td></tr>'}
                </tbody>
                <tfoot><tr style="font-weight:800;"><td colspan="2">إجمالي الأصول</td><td class="mono">${fmtNum(data.total_assets)}</td></tr></tfoot>
              </table>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th colspan="3" style="text-align:center;">الخصوم وحقوق الملكية (Liabilities & Equity)</th></tr><tr><th>الكود</th><th>الحساب</th><th>الرصيد</th></tr></thead>
                <tbody>
                  ${(data.liabilities || []).map((x) => `<tr><td class="mono">${escapeHtml(x.account_code)}</td><td>${escapeHtml(x.account_name)}</td><td class="mono">${fmtNum(x.amount_base)}</td></tr>`).join('')}
                  ${(data.equity || []).map((x) => `<tr><td class="mono">${escapeHtml(x.account_code)}</td><td>${escapeHtml(x.account_name)}</td><td class="mono">${fmtNum(x.amount_base)}</td></tr>`).join('')}
                </tbody>
                <tfoot><tr style="font-weight:800;"><td colspan="2">إجمالي الخصوم وحقوق الملكية</td><td class="mono">${fmtNum(data.total_liabilities_and_equity)}</td></tr></tfoot>
              </table>
            </div>
          </div>`;
      }

      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar" style="margin-bottom:14px;">
            <div class="erp-subtabs">
              <button type="button" id="fsTabTb" class="erp-subtab ${tab === 'trial_balance' ? 'active' : ''}">⚖️ ميزان المراجعة</button>
              <button type="button" id="fsTabIs" class="erp-subtab ${tab === 'income_statement' ? 'active' : ''}">📈 قائمة الدخل</button>
              <button type="button" id="fsTabBs" class="erp-subtab ${tab === 'balance_sheet' ? 'active' : ''}">🏛️ الميزانية العمومية</button>
            </div>
            <div class="toolbar-group" style="flex-wrap:wrap;">
              ${tab !== 'balance_sheet' ? `<input id="fsFrom" type="date" class="input mono" style="width:142px;" value="${escapeHtml(dateFrom)}">` : ''}
              <input id="fsTo" type="date" class="input mono" style="width:142px;" value="${escapeHtml(dateTo)}" title="حتى تاريخ">
              <select id="fsBr" class="select" style="width:145px;">${brOpts}</select>
              ${tab !== 'balance_sheet' ? `<select id="fsCc" class="select" style="width:155px;">${ccOpts}</select>` : ''}
              <button type="button" id="fsRunBtn" class="btn btn-primary">تحديث</button>
              ${item.can_print ? '<button type="button" id="fsPrintBtn" class="btn btn-primary">🖨️ طباعة A4 (QR)</button><button type="button" id="fsExpBtn" class="btn">📊 تصدير Excel</button>' : ''}
            </div>
          </div>
          ${bodyHtml}
        </div>`;

      if (window.ErpFxPro) window.ErpFxPro.enhanceCards(container);
      document.getElementById('fsTabTb').addEventListener('click', () => { tab = 'trial_balance'; load(); });
      document.getElementById('fsTabIs').addEventListener('click', () => { tab = 'income_statement'; load(); });
      document.getElementById('fsTabBs').addEventListener('click', () => { tab = 'balance_sheet'; load(); });
      document.getElementById('fsRunBtn').addEventListener('click', () => {
        const fEl = document.getElementById('fsFrom');
        if (fEl) dateFrom = fEl.value;
        dateTo = document.getElementById('fsTo').value;
        branchId = document.getElementById('fsBr').value;
        const cEl = document.getElementById('fsCc');
        if (cEl) costCenterId = cEl.value;
        load();
      });
      const fsPrBtn = document.getElementById('fsPrintBtn');
      if (fsPrBtn) {
        fsPrBtn.addEventListener('click', () => {
          if (!window.ErpPrintPro) return;
          const tbl = container.querySelector('.table-wrap table');
          const cols = tbl ? Array.from(tbl.querySelectorAll('thead th')).map((th) => th.textContent.trim()) : [];
          const bodyRows = tbl ? Array.from(tbl.querySelectorAll('tbody tr')).map((tr) => Array.from(tr.querySelectorAll('td')).map((td) => td.textContent.trim())) : [];
          const titles = { trial_balance: 'ميزان المراجعة (Trial Balance)', income_statement: 'قائمة الدخل (Income Statement)', balance_sheet: 'الميزانية العمومية (Balance Sheet)' };
          window.ErpPrintPro.printFinancialReport({
            docTitle: titles[tab] || 'تقرير مالي رسمي',
            docNo: tab.toUpperCase(),
            docDate: tab === 'balance_sheet' ? dateTo : `${dateFrom} → ${dateTo}`,
            columns: cols,
            rows: bodyRows,
            qrPayload: `FS|${tab}|${dateFrom}|${dateTo}`,
          });
        });
      }
      const expBtn = document.getElementById('fsExpBtn');
      if (expBtn) {
        expBtn.addEventListener('click', async () => {
          try {
            const exQs = new URLSearchParams({ report_type: tab, date_from: dateFrom, date_to: dateTo, as_of_date: dateTo });
            if (branchId) exQs.set('branch_id', branchId);
            if (costCenterId && tab !== 'balance_sheet') exQs.set('cost_center_id', costCenterId);
            await downloadExcel(`/api/fin-reports/export-excel?${exQs.toString()}`, `Financial_${tab}.xlsx`);
            toast('تم تصدير التقرير المالي إلى Excel بنجاح.', 'success');
          } catch (err) {
            toast(arErr(err, 'تعذّر تصدير التقرير.'), 'error');
          }
        });
      }
    }

    await load();
  }

  // ==========================================================
  // 2. AR / AP AGING REPORTS (أعمار ذمم العملاء والموردين)
  // ==========================================================
  async function renderAgingReports(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let partyType = 'CUSTOMERS';
    let asOf = todayIso();

    async function load() {
      const data = await apiFetch(`/api/fin-reports/aging?party_type=${partyType}&as_of_date=${encodeURIComponent(asOf)}`);
      const rows = data.rows || [];
      const t = data.totals || {};

      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar" style="margin-bottom:14px;">
            <div class="erp-subtabs">
              <button type="button" id="agTabCus" class="erp-subtab ${partyType === 'CUSTOMERS' ? 'active' : ''}">👥 أعمار ذمم العملاء (AR)</button>
              <button type="button" id="agTabSup" class="erp-subtab ${partyType === 'SUPPLIERS' ? 'active' : ''}">🚚 أعمار ذمم الموردين (AP)</button>
            </div>
            <div class="toolbar-group">
              <input id="agAsOf" type="date" class="input mono" style="width:148px;" value="${escapeHtml(asOf)}">
              <button type="button" id="agRunBtn" class="btn btn-primary">تحديث</button>
              ${item.can_print ? '<button type="button" id="agPrintBtn" class="btn btn-primary">🖨️ طباعة A4 (QR)</button><button type="button" id="agExpBtn" class="btn">📊 تصدير Excel</button>' : ''}
            </div>
          </div>

          <div class="kpi-grid" style="margin-bottom:16px;">
            <div class="panel kpi-card" style="--kpi-accent:var(--emerald);"><div class="kpi-label">جاري (غير متأخر)</div><div class="kpi-value mono">${fmtNum(t.current)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">متأخر 1 – 30 يوم</div><div class="kpi-value mono">${fmtNum(t.d1_30)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--amber);"><div class="kpi-label">متأخر 31 – 90 يوم</div><div class="kpi-value mono">${fmtNum((t.d31_60 || 0) + (t.d61_90 || 0))}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--rose);"><div class="kpi-label">متأخر أكثر من 90 يوم</div><div class="kpi-value mono">${fmtNum(t.d90_plus)}</div></div>
          </div>

          <div class="table-wrap">
            <table>
              <thead><tr><th>الكود</th><th>${partyType === 'CUSTOMERS' ? 'العميل' : 'المورد'}</th><th>جاري</th><th>1-30 يوم</th><th>31-60 يوم</th><th>61-90 يوم</th><th>+90 يوم</th><th>الإجمالي المستحق</th></tr></thead>
              <tbody>
                ${rows.map((r) => `
                  <tr>
                    <td class="mono">${escapeHtml(r.party_code)}</td>
                    <td style="font-weight:700;">${escapeHtml(r.party_name)}</td>
                    <td class="mono">${fmtNum(r.current)}</td>
                    <td class="mono">${fmtNum(r.d1_30)}</td>
                    <td class="mono">${fmtNum(r.d31_60)}</td>
                    <td class="mono">${fmtNum(r.d61_90)}</td>
                    <td class="mono" style="color:var(--rose);font-weight:700;">${fmtNum(r.d90_plus)}</td>
                    <td class="mono" style="font-weight:800;">${fmtNum(r.total)}</td>
                  </tr>`).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:20px;">لا توجد أرصدة آجلة مستحقة حتى هذا التاريخ.</td></tr>'}
              </tbody>
              <tfoot>
                <tr style="font-weight:800;background:rgba(45,212,191,0.08);">
                  <td colspan="2">الإجمالي العام</td>
                  <td class="mono">${fmtNum(t.current)}</td>
                  <td class="mono">${fmtNum(t.d1_30)}</td>
                  <td class="mono">${fmtNum(t.d31_60)}</td>
                  <td class="mono">${fmtNum(t.d61_90)}</td>
                  <td class="mono">${fmtNum(t.d90_plus)}</td>
                  <td class="mono">${fmtNum(t.total)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </div>`;

      if (window.ErpFxPro) window.ErpFxPro.enhanceCards(container);
      document.getElementById('agTabCus').addEventListener('click', () => { partyType = 'CUSTOMERS'; load(); });
      document.getElementById('agTabSup').addEventListener('click', () => { partyType = 'SUPPLIERS'; load(); });
      document.getElementById('agRunBtn').addEventListener('click', () => { asOf = document.getElementById('agAsOf').value; load(); });
      const agPrBtn = document.getElementById('agPrintBtn');
      if (agPrBtn) {
        agPrBtn.addEventListener('click', () => {
          if (!window.ErpPrintPro) return;
          const tbl = container.querySelector('.table-wrap table');
          const cols = tbl ? Array.from(tbl.querySelectorAll('thead th')).map((th) => th.textContent.trim()) : [];
          const bodyRows = tbl ? Array.from(tbl.querySelectorAll('tbody tr')).map((tr) => Array.from(tr.querySelectorAll('td')).map((td) => td.textContent.trim())) : [];
          window.ErpPrintPro.printFinancialReport({
            docTitle: partyType === 'CUSTOMERS' ? 'تقرير أعمار ذمم العملاء (AR Aging)' : 'تقرير أعمار ذمم الموردين (AP Aging)',
            docNo: `AGING-${partyType}`,
            docDate: asOf,
            columns: cols,
            rows: bodyRows,
            qrPayload: `AGING|${partyType}|${asOf}`,
          });
        });
      }
      const expBtn = document.getElementById('agExpBtn');
      if (expBtn) {
        expBtn.addEventListener('click', async () => {
          try {
            await downloadExcel(`/api/fin-reports/export-excel?report_type=aging&party_type=${partyType}&as_of_date=${encodeURIComponent(asOf)}`, `Aging_${partyType}.xlsx`);
            toast('تم تصدير تقرير أعمار الديون إلى Excel بنجاح.', 'success');
          } catch (err) {
            toast(arErr(err, 'تعذّر تصدير التقرير.'), 'error');
          }
        });
      }
    }

    await load();
  }

  const HANDLERS = {
    FinancialStatements: renderFinancialStatements,
    AgingReports: renderAgingReports,
  };

  window.FinReportsUI = {
    canHandle(screenName) {
      return Boolean(HANDLERS[screenName]);
    },
    async render(item, container, ctx) {
      const fn = HANDLERS[item.screen_name];
      if (fn) await fn(item, container, ctx);
    },
  };
})();
