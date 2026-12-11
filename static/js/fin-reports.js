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

  async function downloadExcel(url, fallbackName, isCurrent=()=>true) {
    const res = await fetch(url, { credentials: 'same-origin' });
    if (!res.ok) {
      let detail = 'تعذّر تصدير التقرير.';
      try { const j = await res.json(); if (j && j.detail) detail = j.detail; } catch (_) {}
      throw new Error(detail);
    }
    const blob = await res.blob();
    if(!isCurrent())return false;
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = objUrl;
    a.download = fallbackName || 'financial_report.xlsx';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(objUrl); a.remove(); }, 1000);
    return true;
  }

  // ==========================================================
  // 1. FINANCIAL STATEMENTS (القوائم المالية الختامية)
  // ==========================================================
  async function renderFinancialStatements(item, container, ctx) {
    const { apiFetch, escapeHtml, isActive=()=>true } = ctx;
    const [brRes, ccRes] = await Promise.all([
      apiFetch('/api/accounting/branches'),
      apiFetch('/api/accounting/cost-centers'),
    ]);
    const branches = brRes.items || [];
    const costCenters = ccRes.items || [];

    const initial=ctx.financialReport||{};
    const validDate=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v);
    const selection={
      tab:initial.tab==='income_statement'?'income_statement':'trial_balance',
      dateFrom:validDate(initial.dateFrom)?initial.dateFrom:yearStartIso(),
      dateTo:validDate(initial.dateTo)?initial.dateTo:todayIso(),
      branchId:branches.some(b=>String(b.branch_id)===String(initial.branchId))?String(initial.branchId):'',
      costCenterId:''
    };
    // A stale or unavailable explicit drill-down branch must not silently widen to ALL.
    if(initial.branchId&&selection.branchId!==String(initial.branchId)){
      container.textContent='الفرع المحدد غير متاح ضمن نطاق التقرير؛ افتح القوائم المالية لاختيار نطاق آخر.';
      return;
    }
    let generation=0;

    async function load() {
      if(!isActive())return;
      const seq=++generation;
      const {tab,dateFrom,dateTo,branchId,costCenterId}=selection;
      const current=()=>isActive()&&generation===seq;
      let data = null;
      const oldStatus=container.querySelector('[data-fin-status]');
      if(oldStatus)oldStatus.textContent='جارٍ تحميل النطاق الجديد؛ النتائج السابقة ليست نتائج هذا الطلب.';
      container.querySelectorAll('#fsPrintBtn,#fsExpBtn').forEach(b=>b.disabled=true);
      container.setAttribute('aria-busy','true');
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
        if(!current())return;
        toast(arErr(err, 'تعذّر تحميل التقرير المالي.'), 'error');
      }
      if(!current())return;
      container.setAttribute('aria-busy','false');

      const brOpts = ['<option value="">كل الفروع</option>'].concat(branches.map((b) => `<option value="${b.branch_id}" ${String(b.branch_id) === branchId ? 'selected' : ''}>${escapeHtml(b.branch_name)}</option>`)).join('');
      const ccOpts = ['<option value="">كل مراكز التكلفة</option>'].concat(costCenters.map((c) => `<option value="${c.cost_center_id}" ${String(c.cost_center_id) === costCenterId ? 'selected' : ''}>${escapeHtml(c.center_name)}</option>`)).join('');

      let bodyHtml = '<p role="alert">تعذّر قراءة التقرير لهذا النطاق؛ لا توجد نتيجة مؤكدة للعرض أو التصدير.</p>';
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
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:16px;">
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
              <button type="button" id="fsTabTb" aria-pressed="${tab === 'trial_balance'}" class="erp-subtab ${tab === 'trial_balance' ? 'active' : ''}">⚖️ ميزان المراجعة</button>
              <button type="button" id="fsTabIs" aria-pressed="${tab === 'income_statement'}" class="erp-subtab ${tab === 'income_statement' ? 'active' : ''}">📈 قائمة الدخل</button>
              <button type="button" id="fsTabBs" aria-pressed="${tab === 'balance_sheet'}" class="erp-subtab ${tab === 'balance_sheet' ? 'active' : ''}">🏛️ الميزانية العمومية</button>
            </div>
            <div class="toolbar-group" style="flex-wrap:wrap;">
              ${tab !== 'balance_sheet' ? `<input id="fsFrom" aria-label="من تاريخ" type="date" class="input mono" style="width:142px;" value="${escapeHtml(dateFrom)}">` : ''}
              <input id="fsTo" aria-label="إلى تاريخ" type="date" class="input mono" style="width:142px;" value="${escapeHtml(dateTo)}" title="حتى تاريخ">
              <select id="fsBr" aria-label="الفرع" class="select" style="width:145px;">${brOpts}</select>
              ${tab !== 'balance_sheet' ? `<select id="fsCc" aria-label="مركز التكلفة" class="select" style="width:155px;">${ccOpts}</select>` : ''}
              <button type="button" id="fsRunBtn" class="btn btn-primary">تحديث</button>
              ${item.can_print && data ? '<button type="button" id="fsPrintBtn" class="btn btn-primary">🖨️ طباعة A4 (QR)</button><button type="button" id="fsExpBtn" class="btn">📊 تصدير Excel</button>' : ''}
            </div>
          </div>
          <p class="financial-scope" data-fin-status role="status">${data?'نتيجة مؤكدة':'لا توجد نتيجة مؤكدة'} · ${tab==='balance_sheet'?escapeHtml(dateTo):escapeHtml(dateFrom+' — '+dateTo)} · ${escapeHtml(branches.find(b=>String(b.branch_id)===branchId)?.branch_name||'كل الفروع')} · ${tab==='balance_sheet'?'رصيد حتى التاريخ':escapeHtml(costCenters.find(x=>String(x.cost_center_id)===costCenterId)?.center_name||'كل مراكز التكلفة')}</p>
          ${bodyHtml}
        </div>`;

      if (window.ErpFxPro) window.ErpFxPro.enhanceCards(container);
      function readFilters(nextTab=tab){
        if(!isActive())return;
        const from=container.querySelector('#fsFrom')?.value??selection.dateFrom;
        const to=container.querySelector('#fsTo').value;
        if(!validDate(to)||(nextTab!=='balance_sheet'&&(!validDate(from)||from>to))){
          toast('حدد فترة مالية صحيحة.','error');return;
        }
        Object.assign(selection,{tab:nextTab,dateFrom:from,dateTo:to,branchId:container.querySelector('#fsBr').value,
          costCenterId:container.querySelector('#fsCc')?.value??selection.costCenterId});
        void load();
      }
      container.querySelector('#fsTabTb').onclick=()=>readFilters('trial_balance');
      container.querySelector('#fsTabIs').onclick=()=>readFilters('income_statement');
      container.querySelector('#fsTabBs').onclick=()=>readFilters('balance_sheet');
      container.querySelector('#fsRunBtn').onclick=()=>readFilters();
      const fsPrBtn = container.querySelector('#fsPrintBtn');
      if (fsPrBtn) {
        fsPrBtn.addEventListener('click', () => {
          if (!current() || !data || !window.ErpPrintPro) return;
          // Generate complete printable rows from this confirmed response, not a
          // partial DOM table (balance sheet has two tables, both are needed).
          let cols,bodyRows;
          const amount=x=>fmtNum(x);
          if(tab==='trial_balance'){
            cols=['الكود','الحساب','افتتاحي مدين','افتتاحي دائن','حركة مدين','حركة دائن','ختامي مدين','ختامي دائن'];
            const values=r=>['opening_debit','opening_credit','period_debit','period_credit','closing_debit','closing_credit'].map(k=>amount(r[k]));
            bodyRows=(data.rows||[]).map(r=>[r.account_code,r.account_name,...values(r)]);
            bodyRows.push(['','الإجمالي العام',...values(data.totals)]);
          }else{
            cols=['القسم','الكود','الحساب','المبلغ الأساسي'];
            const group=(name,items)=>(items||[]).map(r=>[name,r.account_code,r.account_name,amount(r.amount_base)]);
            if(tab==='income_statement'){
              bodyRows=[...group('الإيرادات',data.revenues),...group('التكلفة',data.cogs),['','', 'مجمل الربح',amount(data.gross_profit)],...group('المصروفات',data.expenses),['','','صافي الربح / الخسارة',amount(data.net_income)]];
            }else{
              bodyRows=[...group('الأصول',data.assets),['','','إجمالي الأصول',amount(data.total_assets)],...group('الخصوم',data.liabilities),['','','إجمالي الخصوم',amount(data.total_liabilities)],...group('حقوق الملكية',data.equity),['','','إجمالي حقوق الملكية',amount(data.total_equity)],['','','الخصوم وحقوق الملكية',amount(data.total_liabilities_and_equity)]];
            }
          }
          const titles = { trial_balance: 'ميزان المراجعة (Trial Balance)', income_statement: 'قائمة الدخل (Income Statement)', balance_sheet: 'الميزانية العمومية (Balance Sheet)' };
          window.ErpPrintPro.printFinancialReport({
            docTitle: titles[tab] || 'تقرير مالي رسمي',
            docNo: tab.toUpperCase(),
            docDate: (tab === 'balance_sheet' ? dateTo : `${dateFrom} → ${dateTo}`)+' | '+(branchId?branches.find(b=>String(b.branch_id)===branchId)?.branch_name:'كل الفروع')+(tab!=='balance_sheet'?' | '+(costCenterId?costCenters.find(c=>String(c.cost_center_id)===costCenterId)?.center_name:'كل مراكز التكلفة'):''),
            columns: cols,
            rows: bodyRows,
            qrPayload: `FS|${tab}|${dateFrom}|${dateTo}|${branchId||'ALL'}|${tab==='balance_sheet'?'ALL':costCenterId||'ALL'}`,
          });
        });
      }
      const expBtn = container.querySelector('#fsExpBtn');
      if (expBtn) {
        expBtn.addEventListener('click', async () => {
          if(!current()||!data||expBtn.disabled)return;
          expBtn.disabled=true;
          try {
            const exQs = new URLSearchParams({ report_type: tab, date_from: dateFrom, date_to: dateTo, as_of_date: dateTo });
            if (branchId) exQs.set('branch_id', branchId);
            if (costCenterId && tab !== 'balance_sheet') exQs.set('cost_center_id', costCenterId);
            if(await downloadExcel(`/api/fin-reports/export-excel?${exQs.toString()}`, `Financial_${tab}.xlsx`,current))toast('تم تجهيز التقرير للتنزيل.', 'success');
          } catch (err) {
            if(current())toast(arErr(err, 'تعذّر تصدير التقرير.'), 'error');
          }finally{if(current())expBtn.disabled=false;}
        });
      }
    }

    await load();
  }

  // ==========================================================
  // 2. AR / AP AGING REPORTS (أعمار ذمم العملاء والموردين)
  // ==========================================================
  async function renderAgingReports(item, container, ctx) {
    const { apiFetch, escapeHtml, isActive=()=>true } = ctx;
    const initial=ctx.financialReport||{};
    const selection={partyType:initial.partyType==='SUPPLIERS'?'SUPPLIERS':'CUSTOMERS',asOf:typeof initial.asOf==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(initial.asOf)?initial.asOf:todayIso()};
    let generation=0;

    async function load() {
      if(!isActive())return;
      const seq=++generation,{partyType,asOf}=selection,current=()=>isActive()&&generation===seq;
      const oldStatus=container.querySelector('[data-fin-status]');
      if(oldStatus)oldStatus.textContent='جارٍ تحميل النطاق الجديد؛ النتائج السابقة ليست نتائج هذا الطلب.';
      container.querySelectorAll('#agPrintBtn,#agExpBtn').forEach(b=>b.disabled=true);
      container.setAttribute('aria-busy','true');
      let data=null;
      try{data=await apiFetch(`/api/fin-reports/aging?party_type=${partyType}&as_of_date=${encodeURIComponent(asOf)}`);}
      catch(err){if(!current())return;toast(arErr(err,'تعذّر تحميل أعمار الذمم.'),'error');}
      if(!current())return;
      container.setAttribute('aria-busy','false');
      const rows = data?.rows || [];
      const t = data?.totals || {};

      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar" style="margin-bottom:14px;">
            <div class="erp-subtabs">
              <button type="button" id="agTabCus" aria-pressed="${partyType==='CUSTOMERS'}" class="erp-subtab ${partyType === 'CUSTOMERS' ? 'active' : ''}">👥 أعمار ذمم العملاء (AR)</button>
              <button type="button" id="agTabSup" aria-pressed="${partyType==='SUPPLIERS'}" class="erp-subtab ${partyType === 'SUPPLIERS' ? 'active' : ''}">🚚 أعمار ذمم الموردين (AP)</button>
            </div>
            <div class="toolbar-group">
              <input id="agAsOf" aria-label="حتى تاريخ" type="date" class="input mono" style="width:148px;" value="${escapeHtml(asOf)}">
              <button type="button" id="agRunBtn" class="btn btn-primary">تحديث</button>
              ${item.can_print && data ? '<button type="button" id="agPrintBtn" class="btn btn-primary">🖨️ طباعة A4 (QR)</button><button type="button" id="agExpBtn" class="btn">📊 تصدير Excel</button>' : ''}
            </div>
          </div>

          <p class="financial-scope" data-fin-status role="status">${data?'نتيجة مؤكدة':'لا توجد نتيجة مؤكدة'} · ${partyType==='CUSTOMERS'?'ذمم العملاء':'ذمم الموردين'} · جميع الفروع · حتى ${escapeHtml(asOf)}</p>
          ${!data?'<p role="alert">تعذّر قراءة التقرير؛ أعد المحاولة.</p>':''}
          <div class="kpi-grid" style="margin-bottom:16px;">
            <div class="panel kpi-card" style="--kpi-accent:var(--emerald);"><div class="kpi-label">جاري (غير متأخر)</div><div class="kpi-value mono">${fmtNum(t.current)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">متأخر 1 – 30 يوم</div><div class="kpi-value mono">${fmtNum(t.d1_30)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--amber);"><div class="kpi-label">متأخر 31 – 60 يوم</div><div class="kpi-value mono">${fmtNum(t.d31_60)}</div></div>
            <div class="panel kpi-card" style="--kpi-accent:var(--amber);"><div class="kpi-label">متأخر 61 – 90 يوم</div><div class="kpi-value mono">${fmtNum(t.d61_90)}</div></div>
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
                  </tr>`).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:20px;">'+(data?'لا توجد أرصدة آجلة مستحقة حتى هذا التاريخ.':'البيانات غير متاحة')+'</td></tr>'}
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
      function readFilters(nextType=partyType){
        const value=container.querySelector('#agAsOf').value;
        if(!isActive()||!value){toast('حدد تاريخ التقرير.','error');return;}
        Object.assign(selection,{partyType:nextType,asOf:value});void load();
      }
      container.querySelector('#agTabCus').onclick=()=>readFilters('CUSTOMERS');
      container.querySelector('#agTabSup').onclick=()=>readFilters('SUPPLIERS');
      container.querySelector('#agRunBtn').onclick=()=>readFilters();
      const agPrBtn = container.querySelector('#agPrintBtn');
      if (agPrBtn) {
        agPrBtn.addEventListener('click', () => {
          if (!current() || !data || !window.ErpPrintPro) return;
          const tbl = container.querySelector('.table-wrap table');
          const cols = tbl ? Array.from(tbl.querySelectorAll('thead th')).map((th) => th.textContent.trim()) : [];
          const values=r=>['current','d1_30','d31_60','d61_90','d90_plus','total'].map(k=>fmtNum(r[k]));
          const bodyRows=rows.map(r=>[r.party_code,r.party_name,...values(r)]);
          bodyRows.push(['','الإجمالي العام',...values(t)]);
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
      const expBtn = container.querySelector('#agExpBtn');
      if (expBtn) {
        expBtn.addEventListener('click', async () => {
          if(!current()||!data||expBtn.disabled)return;
          expBtn.disabled=true;
          try {
            if(await downloadExcel(`/api/fin-reports/export-excel?report_type=aging&party_type=${partyType}&as_of_date=${encodeURIComponent(asOf)}`, `Aging_${partyType}.xlsx`,current))toast('تم تجهيز تقرير أعمار الديون للتنزيل.', 'success');
          } catch (err) {
            if(current())toast(arErr(err, 'تعذّر تصدير التقرير.'), 'error');
          }finally{if(current())expBtn.disabled=false;}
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
