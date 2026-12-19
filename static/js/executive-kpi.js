/**
 * ERP Phase 8 — Sovereign Luminous Glass Executive KPIs Command Center (v14.0 Gold Master)
 * Screen: ExecutiveKPIs
 * Zero native dialogs, full RTL, RBAC-gated, SVG 12-Month Chart, Risk Radar & Boardroom Excel Export.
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

  // Geometry may use finite Number values; unavailable/invalid values never
  // become zero. No financial aggregation or posting is performed here.
  function metricNumber(v) {
    if (typeof v !== 'number' && typeof v !== 'string') return null;
    if (typeof v === 'string' && (!v.trim() || !/^[+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?$/i.test(v.trim()))) return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  function fmtNum(v, decimals = 2) {
    const n = metricNumber(v);
    return n === null ? 'غير متاح' : (Object.is(n, -0) ? 0 : n).toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  }
  function escSvg(v) {
    return String(v ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  }

  async function downloadExcel(url, fallbackName, isCurrent = () => true) {
    const res = await fetch(url, { credentials: 'same-origin' });
    if (!res.ok) throw new Error('تعذّر تصدير التقرير التنفيذي.');
    const blob = await res.blob();
    if (!isCurrent()) return false;
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = objUrl;
    a.download = fallbackName || 'Executive_KPIs.xlsx';
    document.body.appendChild(a);
    try { a.click(); }
    finally { setTimeout(() => { URL.revokeObjectURL(objUrl); a.remove(); }, 1000); }
    return true;
  }

  function buildMonthlySvg(months) {
    const series = [
      { key: 'sales_base', label: 'المبيعات', color: '#2DD4BF' },
      { key: 'gross_profit_base', label: 'مجمل الربح', color: '#10B981' },
      { key: 'purchases_base', label: 'المشتريات', color: '#D4A34F' },
    ];
    const byMonth = new Map(), duplicates = new Set();
    for (const m of Array.isArray(months) ? months : []) {
      const n = metricNumber(m?.month);
      if (n === null || !Number.isInteger(n) || n < 1 || n > 12) continue;
      if (byMonth.has(n)) duplicates.add(n);
      else byMonth.set(n, m);
    }
    const records = Array.from({length:12}, (_, i) => {
      const m = duplicates.has(i+1) ? {} : (byMonth.get(i+1) || {});
      return {month:i+1, values:series.map(s => ({raw:m[s.key], n:metricNumber(m[s.key])}))};
    });
    const observed = records.flatMap(r => r.values.map(v=>v.n)).filter(n=>n!==null);
    const scale = Math.max(1, ...observed.map(n=>Math.abs(n)));
    const lo = Math.min(0, ...observed.map(n=>n/scale));
    let hi = Math.max(0, ...observed.map(n=>n/scale));
    if (hi === lo) hi = 1;
    const W=760,H=230,padL=48,padT=18,padB=30,chartH=H-padT-padB;
    const slotW=(W-padL-12)/12,barW=(slotW-11)/3;
    const y = n => padT + (hi-n/scale)/(hi-lo)*chartH;
    const zeroY=y(0), pos=n=>n.toFixed(2);
    const bars = records.map((r,i)=>{
      const x0=padL+i*slotW+4;
      const marks=r.values.map((v,j)=>{
        const s=series[j],x=x0+j*(barW+2);
        const label=escSvg(s.label+' — شهر '+r.month+': '+fmtNum(v.raw,4));
        const attrs='data-month="'+r.month+'" data-series="'+s.key+'"';
        if(v.n===null) return '<text '+attrs+' data-value-state="missing" x="'+pos(x+barW/2)+'" y="'+pos(Math.max(padT+9,zeroY-5))+'" text-anchor="middle" font-size="10" fill="currentColor"><title>'+label+'</title>×</text>';
        if(v.n===0) return '<line '+attrs+' data-value-state="zero" x1="'+pos(x)+'" x2="'+pos(x+barW)+'" y1="'+pos(zeroY)+'" y2="'+pos(zeroY)+'" stroke="'+s.color+'" stroke-width="3"><title>'+label+'</title></line>';
        const yy=y(v.n);
        return '<rect '+attrs+' data-value-state="'+(v.n<0?'negative':'positive')+'" x="'+pos(x)+'" y="'+pos(Math.min(yy,zeroY))+'" width="'+pos(barW)+'" height="'+pos(Math.abs(yy-zeroY))+'" rx="2" fill="'+s.color+'"><title>'+label+'</title></rect>';
      }).join('');
      return marks+'<text x="'+pos(x0+barW*1.5)+'" y="'+(H-8)+'" text-anchor="middle" font-size="10" fill="currentColor">'+String(r.month).padStart(2,'0')+'</text>';
    }).join('');
    const tableRows=records.map(r=>'<tr><th scope="row">'+String(r.month).padStart(2,'0')+'</th>'+r.values.map(v=>'<td class="mono">'+escSvg(fmtNum(v.raw,4))+'</td>').join('')+'</tr>').join('');
    return '<div class="sovereign-kpi-chart"><svg role="img" aria-label="نشاط الفواتير الشهري؛ القيم السالبة أسفل خط الصفر، وعلامة ضرب للبيانات غير المتاحة" viewBox="0 0 '+W+' '+H+'">'+
      '<line data-zero-axis x1="'+padL+'" y1="'+pos(zeroY)+'" x2="'+(W-8)+'" y2="'+pos(zeroY)+'" stroke="currentColor" stroke-opacity="0.65"/>'+
      '<text x="'+(padL-8)+'" y="'+pos(zeroY+4)+'" text-anchor="end" font-size="10" fill="currentColor">0</text>'+bars+'</svg>'+
      '<p class="section-sub sovereign-chart-note">القيم السالبة أسفل الصفر؛ × غير متاح، والشرطة الملونة على المحور صفر مرصود. القيم بالعملة الأساسية.</p>'+
      '<details class="sovereign-kpi-data"><summary>عرض البيانات الشهرية في جدول</summary><div class="table-wrap"><table><caption>القيم الشهرية بالعملة الأساسية</caption><thead><tr><th scope="col">الشهر</th>'+series.map(s=>'<th scope="col">'+s.label+'</th>').join('')+'</tr></thead><tbody>'+tableRows+'</tbody></table></div></details></div>';
  }

  async function renderExecutiveKPIs(item, container, ctx) {
    const { apiFetch, escapeHtml, isActive = () => true } = ctx;
    if(!isActive())return;
    container.innerHTML='<section class="panel section-card sovereign-kpi"><h3>المؤشرات التنفيذية</h3><p role="status" aria-live="polite">جارٍ قراءة نطاق الفروع...</p></section>';
    let brRes;
    try { brRes = await apiFetch('/api/accounting/branches'); }
    catch(err) {
      if (!isActive()) return;
      container.innerHTML='<section class="panel section-card sovereign-kpi"><h3>المؤشرات التنفيذية</h3><p role="alert">تعذّر قراءة الفروع المصرح بها.</p><button type="button" class="btn" data-kpi-retry>إعادة المحاولة</button></section>';
      container.querySelector('[data-kpi-retry]').onclick=()=>renderExecutiveKPIs(item,container,ctx);
      return;
    }
    if (!isActive()) return;
    const branches = brRes.items || [];
    let selYear = new Date().getFullYear();
    let selBranch = '';
    let requestVersion = 0, loadVersion = 0;
    let hasConfirmed = false;
    let captureInFlight = false, pendingValuation = null;

    async function load() {
      if(captureInFlight || pendingValuation) {
        toast('أكمل طلب توثيق التقييم أو استعد نتيجته أولاً.','error');
        return;
      }
      const request = ++requestVersion, requestYear=selYear, requestBranch=selBranch;
      const qs = new URLSearchParams({ year: String(requestYear) });
      if (requestBranch) qs.set('branch_id', requestBranch);
      const oldStatus=container.querySelector('#kpiRefreshStatus');
      const oldRun=container.querySelector('#kpiRunBtn'),oldExport=container.querySelector('#kpiExpBtn');
      if(oldStatus) oldStatus.textContent='جارٍ التحديث؛ القيم الظاهرة تخص آخر قراءة ناجحة.';
      if(oldRun) oldRun.disabled=true;
      if(oldExport) oldExport.disabled=true;
      container.setAttribute('aria-busy','true');
      let dash;
      try { dash=await apiFetch(`/api/kpi/executive?${qs.toString()}`); }
      catch(err) {
        if(!isActive()||request!==requestVersion)return;
        container.setAttribute('aria-busy','false');
        if(hasConfirmed && oldStatus) {
          oldStatus.textContent='تعذّر تحديث الفترة المطلوبة. البيانات الظاهرة تخص آخر قراءة ناجحة؛ يمكنك إعادة المحاولة.';
          if(oldRun)oldRun.disabled=false;
          if(oldExport)oldExport.disabled=false;
        } else {
          container.innerHTML='<section class="panel section-card sovereign-kpi"><h3>المؤشرات التنفيذية</h3><p role="alert">تعذّر تحميل المؤشرات. لا توجد قيم مؤكدة للعرض.</p><button type="button" class="btn" data-kpi-retry>إعادة المحاولة</button></section>';
          container.querySelector('[data-kpi-retry]').onclick=()=>load();
        }
        return;
      }
      if (!isActive() || request !== requestVersion) return;
      const version=++loadVersion;
      hasConfirmed=true;
      container.setAttribute('aria-busy','false');
      const scope = dash.scope;
      const k = dash.kpis;
      const r = dash.risk_radar;
      const canDrill=screen=>typeof ctx.openFinancialReport==='function'&&ctx.canNavigate?.(screen)===true;
      const drill=(key,label,screen)=>canDrill(screen)?`<button type="button" class="btn btn-sm kpi-drill" data-kpi-drill="${key}">${label}</button>`:'';
      const marginDefined=k.margin_defined===true||(k.margin_defined===undefined&&metricNumber(k.total_revenue)>0);
      const marginText=v=>marginDefined&&metricNumber(v)!==null?fmtNum(v)+'%':'غير معرّف';
      const severity=(v,alert)=>metricNumber(v)===null?'':metricNumber(v)>0?alert:'pill-ok';

      const brOpts = ['<option value="">كل الفروع (موحد)</option>'].concat(
        branches.map((b) => `<option value="${b.branch_id}" ${String(b.branch_id) === selBranch ? 'selected' : ''}>${escapeHtml(b.branch_name)}</option>`)
      ).join('');

      container.innerHTML = `
        <section class="sovereign-kpi" aria-label="لوحة المؤشرات التنفيذية">
        <div class="panel section-card sovereign-kpi-hero" style="margin-bottom:16px;">
          <div class="section-head sovereign-kpi-heading"><div><span class="sovereign-kpi-eyebrow">الإدارة المالية والتحليل التنفيذي</span><h3>المؤشرات التنفيذية</h3><p class="section-sub">نطاق مالي واضح · بيانات من المصدر المحاسبي الحالي</p></div></div>
          <p id="kpiRefreshStatus" class="section-sub" role="status" aria-live="polite">آخر جلب ناجح: ${escapeHtml(new Date().toLocaleString('ar'))} (وقت الجلب، لا تاريخ إقفال)</p>
          <div class="toolbar">
            <div class="toolbar-group" style="flex-wrap:wrap;">
              <label class="sovereign-kpi-filter" for="kpiYearInp">السنة المالية<input id="kpiYearInp" type="number" min="2020" max="2099" class="input mono" value="${requestYear}"></label>
              <label class="sovereign-kpi-filter" for="kpiBrSel">فرع النشاط<select id="kpiBrSel" class="select">${brOpts}</select></label>
              <button type="button" id="kpiRunBtn" class="btn btn-primary">🔄 تحديث المؤشرات</button>
            </div>
            <div class="toolbar-group">
              ${item.can_print ? '<button type="button" id="kpiExpBtn" class="btn">📊 تصدير تقرير مجلس الإدارة (Excel)</button>' : ''}
            </div>
          </div>

          ${scope ? `<div id="kpiScope" class="section-sub" style="margin-top:10px;line-height:1.7;">
            نتائج الدخل والنشاط: الفترة ${escapeHtml(scope.date_from)} إلى ${escapeHtml(scope.date_to)}، ${scope.branch_id == null ? 'كل الفروع' : 'الفرع المحدد'}.
            السيولة والمخزون والذمم والشيكات: جميع الفروع، الوضع الحالي بتاريخ ${escapeHtml(scope.position_as_of)}، وليست أرصدة تاريخية للفرع.
          </div>` : ''}
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;">
            <span class="pill ${r.trial_balance_balanced===true ? 'pill-ok' : r.trial_balance_balanced===false ? 'pill-out' : ''}">${r.trial_balance_balanced===true ? '⚖️ ميزان المراجعة متوازن' : r.trial_balance_balanced===false ? '⚠️ مراجعة التوازن مطلوبة' : 'حالة ميزان المراجعة غير متاحة'}</span>
            <span class="pill ${severity(r.overdue_ar_over_30d,'pill-out')}">ذمم عملاء متأخرة (+30 يوم): ${fmtNum(r.overdue_ar_over_30d)}</span>
            <span class="pill ${severity(r.overdue_ap_over_30d,'pill-transfer')}">ذمم موردين متأخرة (+30 يوم): ${fmtNum(r.overdue_ap_over_30d)}</span>
            <span class="pill ${severity(r.due_soon_cheques,'pill-transfer')}">شيكات مستحقة قريباً: ${fmtNum(r.due_soon_cheques,0)}</span>
          </div>
        </div>

        <h4 class="sovereign-kpi-group-title">نتائج الفترة والفرع المختار</h4>
        <div class="kpi-grid sovereign-kpi-cards" style="margin-bottom:16px;">
          <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">الإيرادات المحاسبية</div><div class="kpi-value mono">${fmtNum(k.total_revenue)}</div><div class="kpi-sub">${k.sales_invoices_count} فاتورة مبيعات مرحلة</div>${drill('income','تفاصيل قائمة الدخل','FinancialStatements')}</div>
          <div class="panel kpi-card" style="--kpi-accent:var(--emerald);"><div class="kpi-label">مجمل الربح (Gross Profit)</div><div class="kpi-value mono">${fmtNum(k.gross_profit)}</div><div class="kpi-sub">هامش الربح الإجمالي: ${marginText(k.gross_margin_pct)}</div>${drill('income','تفاصيل مجمل الربح','FinancialStatements')}</div>
          <div class="panel kpi-card" style="--kpi-accent:${k.net_income >= 0 ? 'var(--emerald)' : 'var(--rose)'};"><div class="kpi-label">صافي الربح / (الخسارة)</div><div class="kpi-value mono">${fmtNum(k.net_income)}</div><div class="kpi-sub">هامش صافي الربح: ${marginText(k.net_margin_pct)}</div>${drill('income','تفاصيل صافي الربح','FinancialStatements')}</div>
          <div class="panel kpi-card" style="--kpi-accent:var(--amber);"><div class="kpi-label">تكلفة البضاعة المباعة (COGS)</div><div class="kpi-value mono">${fmtNum(k.total_cogs)}</div><div class="kpi-sub">مخصومة آلياً من المخزون</div>${drill('income','تفاصيل تكلفة المبيعات','FinancialStatements')}</div>
        </div>
        <h4 class="sovereign-kpi-group-title">الوضع الحالي — جميع الفروع</h4>
        <div class="kpi-grid sovereign-kpi-cards" style="margin-bottom:16px;">
          <div class="panel kpi-card" style="--kpi-accent:var(--violet);"><div class="kpi-label">السيولة النقدية والبنكية</div><div class="kpi-value mono">${fmtNum(k.total_liquidity_base)}</div><div class="kpi-sub">نقدي: ${fmtNum(k.total_cash_base)} · بنكي: ${fmtNum(k.total_bank_base)}</div></div>
          <div class="panel kpi-card" style="--kpi-accent:var(--amber);"><div class="kpi-label">تقييم المخزون (WAC)</div><div class="kpi-value mono">${fmtNum(k.inventory_valuation_base)}</div><div class="kpi-sub">وفق متوسط التكلفة المرجح الحي</div></div>
          <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">ذمم العملاء (AR)</div><div class="kpi-value mono">${fmtNum(k.total_ar_base)}</div><div class="kpi-sub">رصيد الفواتير الآجلة غير المحصّلة</div>${drill('customers','تفاصيل أعمار العملاء','AgingReports')}</div>
          <div class="panel kpi-card" style="--kpi-accent:var(--rose);"><div class="kpi-label">ذمم الموردين (AP)</div><div class="kpi-value mono">${fmtNum(k.total_ap_base)}</div><div class="kpi-sub">التزامات المشتريات الآجلة</div>${drill('suppliers','تفاصيل أعمار الموردين','AgingReports')}</div>

        </div>

        <div class="panel section-card" style="margin-bottom:16px;">
          <div class="section-head">
            <div>
              <h3>نشاط الفواتير الشهري (${dash.year})</h3>
              <div class="section-sub">نشاط الفواتير المرحلة للفترة والفرع المختار، بالعملة الأساسية؛ لا يمثل صافي الإيراد المحاسبي بعد جميع القيود والمرتجعات.</div>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:12px;font-size:12.5px;">
              <span style="color:#2DD4BF;font-weight:700;">● المبيعات</span>
              <span style="color:#10B981;font-weight:700;">● مجمل الربح</span>
              <span style="color:#F59E0B;font-weight:700;">● المشتريات</span>
            </div>
          </div>
          ${buildMonthlySvg(dash.monthly_trend || [])}
        </div>

        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:16px;margin-bottom:16px;">
          <div class="panel section-card">
            <h3 style="margin-top:0;">🏆 أعلى 5 عملاء مبيعاً</h3>
            <div class="table-wrap">
              <table>
                <thead><tr><th>العميل</th><th>الفواتير</th><th>المبيعات</th><th>مجمل الربح</th></tr></thead>
                <tbody>
                  ${(dash.top_customers || []).map((c) => `
                    <tr>
                      <td style="font-weight:600;">${escapeHtml(c.customer_name)}</td>
                      <td class="mono">${c.invoices_count}</td>
                      <td class="mono">${fmtNum(c.sales_base)}</td>
                      <td class="mono" style="color:var(--emerald);">${fmtNum(c.gross_profit_base)}</td>
                    </tr>`).join('') || '<tr><td colspan="4" style="text-align:center;color:var(--muted);">لا توجد مبيعات مسجلة</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>

          <div class="panel section-card">
            <h3 style="margin-top:0;">📦 أعلى 5 أصناف إيراداً وربحية</h3>
            <div class="table-wrap">
              <table>
                <thead><tr><th>الصنف</th><th>الكمية</th><th>المبيعات</th><th>مجمل الربح</th></tr></thead>
                <tbody>
                  ${(dash.top_products || []).map((p) => `
                    <tr>
                      <td style="font-weight:600;">${escapeHtml(p.item_name)}</td>
                      <td class="mono">${fmtNum(p.qty_sold)}</td>
                      <td class="mono">${fmtNum(p.sales_base)}</td>
                      <td class="mono" style="color:var(--emerald);">${fmtNum(p.gross_profit_base)}</td>
                    </tr>`).join('') || '<tr><td colspan="4" style="text-align:center;color:var(--muted);">لا توجد بيانات أصناف مباعة</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div class="panel section-card" style="margin-bottom:16px;">
          <h3>تحليل الصنف والمخزون — قراءة فقط</h3>
          <p class="section-sub">اختيار صنف ومخزن وفترة محددة، ومقارنة الرصيد بحد طلب اختياري. لا يُنشئ التحليل أمر شراء.</p>
          <button type="button" id="kpiInsightOpen" class="btn">فتح تحليل المخزون</button>
          <div id="kpiInsightBody"></div>
        </div>
        <div class="panel section-card">
          <h3 style="margin-top:0;">🏢 ربحية الفروع (جميع الفروع)</h3>
          <div class="table-wrap">
            <table>
              <thead><tr><th>الكود</th><th>الفرع</th><th>الإيرادات</th><th>التكاليف والمصروفات</th><th>صافي الربح / (الخسارة)</th></tr></thead>
              <tbody>
                ${(dash.branch_profitability || []).map((b) => `
                  <tr>
                    <td class="mono">${escapeHtml(b.branch_code)}</td>
                    <td style="font-weight:700;">${escapeHtml(b.branch_name)}</td>
                    <td class="mono">${fmtNum(b.revenue_base)}</td>
                    <td class="mono">${fmtNum(b.expense_base)}</td>
                    <td class="mono" style="font-weight:800;color:${b.net_income_base >= 0 ? 'var(--emerald)' : 'var(--rose)'};">${fmtNum(b.net_income_base)}</td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </div></section>`;

      container.querySelectorAll('[data-kpi-drill]').forEach(button=>button.onclick=()=>{
        if(!isActive()||version!==loadVersion||captureInFlight||pendingValuation)return;
        if(button.dataset.kpiDrill==='income'){
          if(canDrill('FinancialStatements')&&scope?.date_from&&scope?.date_to)
            ctx.openFinancialReport('FinancialStatements',{tab:'income_statement',dateFrom:scope.date_from,dateTo:scope.date_to,branchId:scope.branch_id==null?'':String(scope.branch_id)});
        }else if(canDrill('AgingReports')&&scope?.position_as_of){
          ctx.openFinancialReport('AgingReports',{partyType:button.dataset.kpiDrill==='customers'?'CUSTOMERS':'SUPPLIERS',asOf:scope.position_as_of});
        }
      });
      const insightOpen=container.querySelector('#kpiInsightOpen');
      const insightBody=container.querySelector('#kpiInsightBody');
      insightOpen.onclick=async()=>{
        insightOpen.disabled=true;
        try{
          const stores=await apiFetch('/api/kpi/inventory-insight/stores');
          if(!isActive()||version!==loadVersion)return;
          const today=new Date(), stamp=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
          insightBody.innerHTML=`<form id="kpiInsightForm" class="form-grid-2">
            <label>كود الصنف <input name="item_code" class="input" required maxlength="80"></label>
            <label>المخزن <select name="store_id" class="select" required><option value="">اختر المخزن</option>${(stores.items||[]).map(s=>`<option value="${Number(s.store_id)}">${escapeHtml(s.store_name)}</option>`).join('')}</select></label>
            <label>من تاريخ <input name="date_from" type="date" class="input" required value="${stamp(new Date(today.getFullYear(),today.getMonth(),1))}"></label>
            <label>إلى تاريخ <input name="date_to" type="date" class="input" required value="${stamp(today)}"></label>
            <label>حد الطلب (اختياري) <input name="minimum" class="input mono" inputmode="decimal" maxlength="20"></label>
            <label>الكمية المستهدفة (اختياري) <input name="target" class="input mono" inputmode="decimal" maxlength="20"></label>
            <button class="btn btn-primary" type="submit">تحليل الصنف</button>
            <button class="btn" type="button" id="kpiReorderAlerts">تنبيهات حدود الطلب للمخزن</button>
            <button class="btn" type="button" id="kpiExpiryAlerts">تنبيهات صلاحية التشغيلات الحية</button>
            <label>تحليل الأصناف <select id="kpiPortfolioMode" class="select"><option value="profit">ترتيب مجمل الربح</option><option value="fast">الأكثر نشاطاً (سطور البيع)</option><option value="idle">رصيد موجب بلا بيع مرصود</option></select></label>
            <button class="btn" type="button" id="kpiPortfolio">عرض تحليل الأصناف</button>
            <button class="btn" type="button" id="kpiLedgerTurnover">دوران المخزون المالي — المنشأة ككل</button>
            <button class="btn" type="button" id="kpiValuationHistory">سجل تقييم المخزن المرصود</button>
            ${stores.can_capture_valuation?'<button class="btn" type="button" id="kpiValuationCapture">توثيق تقييم المخزون الآن</button>':''}
          </form><div id="kpiInsightResult" role="status" aria-live="polite"></div><div id="kpiReorderResult"></div>`;
          const form=insightBody.querySelector('form'), result=insightBody.querySelector('#kpiInsightResult');
          let insightVersion=0, alertVersion=0;
          const alertBox=insightBody.querySelector('#kpiReorderResult');
          const show=v=>escapeHtml(v==null?'غير متاح':String(v));
          const labels={NOT_RECORDED:'رصيد غير مسجل',NEGATIVE_REVIEW:'رصيد سالب يحتاج مراجعة',ZERO:'رصيد صفر',BELOW_MINIMUM:'أقل من حد الطلب',OBSERVED:'رصيد مرصود'};
          async function loadAlerts(after=0){
            const storeId=form.elements.store_id.value, seq=++alertVersion;
            if(!storeId){alertBox.textContent='اختر المخزن أولاً.';return;}
            alertBox.textContent='جاري قراءة التنبيهات...';
            try{
              const d=await apiFetch('/api/kpi/inventory-insight/alerts?'+new URLSearchParams({store_id:storeId,after_item_id:after,limit:50}));
              if(!isActive()||version!==loadVersion||seq!==alertVersion||form.elements.store_id.value!==storeId)return;
              alertBox.innerHTML=`<h4>تنبيهات الأصناف ذات حدود الطلب المفعّلة</h4><p>هذه الصفحة لا تشمل الأصناف التي لم تضبط لها حدود الطلب.</p><div class="table-wrap"><table><thead><tr><th>الصنف</th><th>الرصيد</th><th>الحد</th><th>الهدف</th><th>الحالة</th><th>مقترح التوريد</th><th>التفاصيل</th></tr></thead><tbody>${d.items.map((r,i)=>`<tr><td>${show(r.item_name)}</td><td>${show(r.stock_quantity)}</td><td>${show(r.minimum)}</td><td>${show(r.target)}</td><td>${show(labels[r.stock_status])}</td><td>${show(r.suggested_order_quantity)}</td><td><button type="button" class="btn btn-sm kpiAlertDetail" data-idx="${i}">تحليل</button></td></tr>`).join('')||'<tr><td colspan="7">لا توجد تنبيهات في هذه الصفحة.</td></tr>'}</tbody></table></div>
                ${after?'<button type="button" class="btn" id="kpiAlertFirst">أول صفحة</button>':''}${d.next_after_item_id!=null?'<button type="button" class="btn" id="kpiAlertNext">التالي</button>':''}`;
              alertBox.querySelectorAll('.kpiAlertDetail').forEach(b=>b.onclick=()=>{
                form.elements.item_code.value=d.items[Number(b.dataset.idx)].item_code;
                form.elements.minimum.value='';form.elements.target.value='';form.requestSubmit();
              });
              alertBox.querySelector('#kpiAlertFirst')?.addEventListener('click',()=>loadAlerts());
              alertBox.querySelector('#kpiAlertNext')?.addEventListener('click',()=>loadAlerts(d.next_after_item_id));
            }catch(err){if(isActive()&&version===loadVersion&&seq===alertVersion)alertBox.textContent=arErr(err,'تعذر تحميل التنبيهات.');}
          }
          async function loadExpiry(after=0){
            const sid=form.elements.store_id.value,seq=++alertVersion;
            if(!sid){alertBox.textContent='اختر المخزن أولاً.';return;}
            alertBox.textContent='جاري التحقق من صلاحية التشغيلات...';
            try{
              const l=await apiFetch('/api/kpi/inventory-insight/lots/expiry-alerts?'+new URLSearchParams({store_id:sid,after_lot_id:after,near_days:30,limit:50}));
              if(!isActive()||version!==loadVersion||seq!==alertVersion||form.elements.store_id.value!==sid)return;
              const statuses={UNKNOWN:'غير معروف',EXPIRED_OR_DUE_TODAY:'منتهي أو ينتهي اليوم',NEAR_EXPIRY:'قرب الانتهاء'};
              alertBox.innerHTML=`<h4>تنبيهات الصلاحية خلال 30 يوماً</h4><p>التشغيلات الحية المفعلة فقط؛ لا يُعد غياب التنبيه شهادة صلاحية للأصناف الأخرى.</p>
              <div class="table-wrap"><table><thead><tr><th>الصنف</th><th>التشغيل</th><th>الصلاحية</th><th>الكمية</th><th>الحالة</th><th>التفاصيل</th></tr></thead><tbody>
              ${l.items.map((r,i)=>`<tr><td>${show(r.item_name)}</td><td>${show(r.batch_code)}</td><td>${show(r.expiry_date)}</td><td>${show(r.quantity)}</td><td>${show(statuses[r.status])}</td><td><button type="button" class="btn btn-sm kpiExpiryDetail" data-idx="${i}">تحليل</button></td></tr>`).join('')||'<tr><td colspan="6">لا توجد تنبيهات في هذه الصفحة.</td></tr>'}</tbody></table></div>
              ${after?'<button type="button" class="btn" id="kpiExpiryFirst">أول صفحة</button>':''}${l.next_after_lot_id!=null?'<button type="button" class="btn" id="kpiExpiryNext">التالي</button>':''}`;
              alertBox.querySelectorAll('.kpiExpiryDetail').forEach(b=>b.onclick=()=>{
                form.elements.item_code.value=l.items[Number(b.dataset.idx)].item_code;
                form.elements.minimum.value='';form.elements.target.value='';form.requestSubmit();
              });
              alertBox.querySelector('#kpiExpiryFirst')?.addEventListener('click',()=>loadExpiry());
              alertBox.querySelector('#kpiExpiryNext')?.addEventListener('click',()=>loadExpiry(l.next_after_lot_id));
            }catch(err){if(isActive()&&version===loadVersion&&seq===alertVersion)alertBox.textContent=arErr(err,'تعذر قراءة تنبيهات الصلاحية.');}
          }
          async function loadValuation(){
            const seq=++alertVersion,sid=form.elements.store_id.value,from=form.elements.date_from.value,to=form.elements.date_to.value;
            if(!sid||!from||!to){alertBox.textContent='حدد المخزن والفترة.';return;}
            alertBox.textContent='جاري قراءة أدلة التقييم المرصودة...';
            try{
              const d=await apiFetch('/api/kpi/inventory-insight/valuation/history?'+new URLSearchParams({store_id:sid,date_from:from,date_to:to}));
              if(!isActive()||version!==loadVersion||seq!==alertVersion||form.elements.store_id.value!==sid||form.elements.date_from.value!==from||form.elements.date_to.value!==to)return;
              alertBox.innerHTML=`<h4>سجل تقييم المخزن المرصود</h4><p>تخصيص القيمة الدفترية للمنشأة بحسب كمية الصنف بكل مخزن في لحظة الالتقاط، وليس تكلفة مستقلة أو رصيد إقفال تاريخي. لا إعادة بناء لفترة لم توثق.</p><div class="table-wrap"><table><thead><tr><th>التاريخ</th><th>وقت الالتقاط UTC</th><th>قيمة المخزن</th><th>قيمة المنشأة</th><th>المرجع</th></tr></thead><tbody>${d.items.map(r=>`<tr><td>${show(r.business_date)}</td><td>${show(r.captured_at_utc)}</td><td class="mono">${show(r.store_value)}</td><td class="mono">${show(r.company_value)}</td><td>${show(r.evidence_ref)}</td></tr>`).join('')||'<tr><td colspan="5">لا توجد أدلة محفوظة لهذه الفترة.</td></tr>'}</tbody></table></div>${d.truncated?'<p>عرض أول 50 لقطة.</p>':''}`;
            }catch(err){if(isActive()&&version===loadVersion&&seq===alertVersion)alertBox.textContent=arErr(err,'تعذر قراءة سجل التقييم.');}
          }
          insightBody.querySelector('#kpiValuationHistory').onclick=loadValuation;
          const captureBtn=insightBody.querySelector('#kpiValuationCapture');
          if(captureBtn)captureBtn.onclick=async()=>{
            if(captureBtn.disabled||captureInFlight||!isActive()||version!==loadVersion)return;
            captureInFlight=true;
            captureBtn.disabled=true;
            try{
              if(!pendingValuation){
                if(typeof window.openGlassPromptModal!=='function'){
                  alertBox.textContent='نافذة تأكيد التوثيق غير متاحة؛ لم يُرسل أي طلب.';return;
                }
                const evidence=await window.openGlassPromptModal({title:'توثيق تقييم المخزون الآن',label:'مرجع التقييم المرصود (دون إنشاء قيد مالي)',placeholder:'مرجع الدليل الفعلي',confirmText:'توثيق الآن'});
                if(typeof evidence!=='string'||!evidence.trim()||!isActive()||version!==loadVersion)return;
                if(evidence.trim().length>200){alertBox.textContent='مرجع الدليل لا يتجاوز 200 حرف.';return;}
                if(!window.crypto?.getRandomValues){alertBox.textContent='لا يدعم المتصفح إنشاء معرف آمن؛ لم يُرسل طلب.';return;}
                const bytes=crypto.getRandomValues(new Uint8Array(16));bytes[6]=(bytes[6]&15)|64;bytes[8]=(bytes[8]&63)|128;
                const h=Array.from(bytes,v=>v.toString(16).padStart(2,'0')).join('');
                pendingValuation={request_id:[h.slice(0,8),h.slice(8,12),h.slice(12,16),h.slice(16,20),h.slice(20)].join('-'),evidence_ref:evidence.trim()};
              }
              if(!isActive()||version!==loadVersion)return;
              await apiFetch('/api/kpi/inventory-insight/valuation/capture',{method:'POST',body:JSON.stringify(pendingValuation)});
              pendingValuation=null;
              if(isActive()&&version===loadVersion)await loadValuation();
            }catch(err){
              if([400,403,409,422].includes(err.httpStatus))pendingValuation=null;
              if(isActive()&&version===loadVersion)alertBox.textContent=arErr(err,'تعذر تأكيد الالتقاط.')+(pendingValuation?' — أعد الضغط لاستعادة نفس الطلب.':'');
            }finally{captureInFlight=false;captureBtn.disabled=false;}
          };
          insightBody.querySelector('#kpiLedgerTurnover').onclick=async()=>{
            const seq=++alertVersion,from=form.elements.date_from.value,to=form.elements.date_to.value;
            if(!from||!to){alertBox.textContent='حدد الفترة أولاً.';return;}
            alertBox.textContent='جاري قراءة دفتر الأستاذ...';
            try{
              const d=await apiFetch('/api/kpi/inventory-insight/ledger-turnover?'+new URLSearchParams({date_from:from,date_to:to}));
              if(!isActive()||version!==loadVersion||seq!==alertVersion||form.elements.date_from.value!==from||form.elements.date_to.value!==to)return;
              const statuses={INSUFFICIENT_RECORDED_HISTORY:'بيانات تاريخية غير كافية',REVIEW_NEGATIVE_BALANCE_OR_COST:'رصيد أو تكلفة سالبة تتطلب مراجعة',ZERO_AVERAGE:'متوسط المخزون صفري؛ لا نسبة',RECORDED_LEDGER_ONLY:'نسبة محسوبة من دفتر الأستاذ المسجل'};
              const rows=[['قيمة المخزون قبل الفترة',d.opening_inventory_base],['قيمة المخزون بنهاية الفترة',d.closing_inventory_base],['متوسط القيمتين',d.average_inventory_base],['تكلفة المبيعات في الفترة',d.period_cogs_base],['معدل الدوران (مرة)',d.turnover_times],['الحالة',statuses[d.status]]];
              alertBox.innerHTML=`<h4>دوران المخزون المالي — المنشأة ككل</h4><p>ليس خاصاً بالمخزن المحدد؛ يعتمد على الحسابات الحالية المسجلة في دفتر الأستاذ، بما فيها القيود العكسية، مع استبعاد الإقفال السنوي وعكسه من التكلفة. لا يُفترض رصيد افتتاحي مفقود. لا يشهد على اكتمال التاريخ المستورد أو ثبات إعداد الحسابات.</p><div class="table-wrap"><table><tbody>${rows.map(([k,v])=>`<tr><th>${show(k)}</th><td class="mono">${show(v)}</td></tr>`).join('')}</tbody></table></div>`;
            }catch(err){if(isActive()&&version===loadVersion&&seq===alertVersion)alertBox.textContent=arErr(err,'تعذر قراءة دوران المخزون.');}
          };
          insightBody.querySelector('#kpiPortfolio').onclick=async()=>{
            const seq=++alertVersion,sid=form.elements.store_id.value,from=form.elements.date_from.value,to=form.elements.date_to.value;
            if(!sid||!from||!to){alertBox.textContent='حدد المخزن والفترة أولاً.';return;}
            const mode=insightBody.querySelector('#kpiPortfolioMode').value;
            alertBox.textContent='جاري تحليل الأصناف...';
            try{
              const d=await apiFetch('/api/kpi/inventory-insight/portfolio?'+new URLSearchParams({store_id:sid,date_from:from,date_to:to,mode,limit:50}));
              if(!isActive()||version!==loadVersion||seq!==alertVersion||form.elements.store_id.value!==sid||form.elements.date_from.value!==from||form.elements.date_to.value!==to)return;
              const title={profit:'ترتيب مجمل الربح من المستندات الموثقة',fast:'الأكثر نشاطاً بحسب عدد سطور البيع',idle:'رصيد موجب بلا بيع مرصود في الفترة'}[mode];
              alertBox.innerHTML=`<h4>${show(title)}</h4><p>الرصيد حالي؛ النشاط من المستندات المرحلة حالياً. لا يمثل دوراناً تاريخياً أو إثبات ركود. ترتيب الربح يستبعد أدلة التكلفة والضريبة الناقصة.</p>
                ${d.truncated?'<p>عرض أول 50 نتيجة؛ ضيق نطاق الفترة عند الحاجة.</p>':''}
                <div class="table-wrap"><table><thead><tr><th>الصنف</th><th>الرصيد</th><th>الوحدة</th><th>سطور البيع</th><th>صافي الكمية</th><th>صافي المبيعات</th><th>مجمل الربح</th><th></th></tr></thead><tbody>
                ${d.items.map((r,i)=>`<tr><td>${show(r.item_name)}</td><td>${show(r.stock_quantity)}</td><td>${show(r.unit_name)}</td><td>${show(r.sale_lines)}</td><td>${show(r.net_sold_quantity)}</td><td>${show(r.net_sales_excluding_tax)}</td><td>${show(r.gross_profit)}</td><td><button type="button" class="btn btn-sm kpiPortfolioDetail" data-idx="${i}">تحليل</button></td></tr>`).join('')||'<tr><td colspan="8">لا توجد نتائج مطابقة.</td></tr>'}</tbody></table></div>`;
              alertBox.querySelectorAll('.kpiPortfolioDetail').forEach(b=>b.onclick=()=>{
                form.elements.item_code.value=d.items[Number(b.dataset.idx)].item_code;
                form.elements.minimum.value='';form.elements.target.value='';form.requestSubmit();
              });
            }catch(err){if(isActive()&&version===loadVersion&&seq===alertVersion)alertBox.textContent=arErr(err,'تعذر تحليل الأصناف.');}
          };
          insightBody.querySelector('#kpiExpiryAlerts').onclick=()=>loadExpiry();
          insightBody.querySelector('#kpiReorderAlerts').onclick=()=>loadAlerts();
          form.elements.store_id.onchange=()=>{++alertVersion;alertBox.textContent='';};
          form.addEventListener('input',()=>{++insightVersion;result.textContent='';});
          form.onsubmit=async e=>{
            e.preventDefault();
            const seq=++insightVersion, params=new URLSearchParams(new FormData(form));
            for(const k of ['minimum','target'])if(!params.get(k))params.delete(k);
            result.textContent='جاري قراءة البيانات...';
            try{
              const d=await apiFetch('/api/kpi/inventory-insight?'+params.toString());
              if(!isActive()||version!==loadVersion||seq!==insightVersion)return;
              const status=labels[d.stock_status]||'غير متاح';
              const rows=[['الصنف',d.item_name],['المخزن',d.store_name],['الوحدة الأساسية',d.unit_name],
                ['الرصيد الحالي',d.stock_quantity],['حالة الرصيد',status],['كمية التوريد المقترحة',d.suggested_order_quantity],
                ['صافي الكمية المباعة في الفترة',d.net_sold_quantity],['آخر بيع مرصود في الفترة',d.last_sale_in_period],
                ['متوسط المبيعات اليومي المرصود',d.observed_daily_sales],['أيام تغطية الرصيد التقديرية',d.indicative_stock_cover_days],
                ['مصدر الحد',({SAVED:'محفوظ',REQUEST:'مؤقت',NOT_CONFIGURED:'غير مضبوط'})[d.threshold_source]],
                ['صافي المبيعات دون ضريبة',d.net_sales_excluding_tax],['صافي التكلفة التاريخية',d.net_cogs],
                ['مجمل الربح من المستندات',d.gross_profit],['الصلاحية','جرد تشغيلات اختياري؛ ليس تتبعاً حياً'],
                ['حالة الربحية',d.profit_status==='REVIEW_REQUIRED'?'تحتاج مراجعة التكلفة أو الضريبة':d.profit_status==='NO_ACTIVITY'?'لا نشاط مسجل':'مستندات مرحلة حالياً فقط']];
              result.innerHTML=`<div class="table-wrap"><table><tbody>${rows.map(([k,v])=>`<tr><th>${show(k)}</th><td class="mono">${show(v)}</td></tr>`).join('')}</tbody></table></div>
                <p>${d.sale_lines?'يوجد بيع مرصود في الفترة.':'لا بيع مرصود في الفترة؛ لا يثبت الركود التاريخي.'} | الرصيد الحالي وليس رصيد نهاية الفترة.</p>
                <p>اقتراح التوريد = الهدف − الرصيد عند النزول عن حد الطلب؛ لا يتضمن حجوزات أو توريدات قادمة. الربحية ليست مطابقة تاريخية مع الأستاذ العام.</p><p>وقت القراءة: ${show(d.generated_at)}</p>
                <label>كمية معاينة FEFO <input id="kpiFefoQty" class="input mono" inputmode="decimal" maxlength="20"></label>
                <button type="button" class="btn" id="kpiLotsPreview">معاينة الصلاحية وترتيب الصرف</button>
                <button type="button" class="btn" id="kpiLiveLots">عرض الأرصدة الحية</button><div id="kpiLotsResult" role="status"></div>
                ${stores.can_count_lots?`<div><h4>توثيق جرد التشغيلات (دون تسوية)</h4><label>مرجع الجرد الفعلي <input id="kpiLotEvidence" class="input" maxlength="200"></label>
                <div class="table-wrap"><table><thead><tr><th>رمز التشغيل (فارغ للمجهول)</th><th>الصلاحية</th><th>الكمية الأساسية</th><th></th></tr></thead><tbody id="kpiCountRows"></tbody></table></div>
                <button type="button" class="btn" id="kpiCountAdd">إضافة تشغيل</button><button type="button" class="btn" id="kpiCountSave">حفظ الجرد الموثق</button>
                <div id="kpiCountStatus" role="status"></div></div>`:''}
                ${stores.can_edit_rules?`<div><label>حد الطلب للحفظ <input id="kpiRuleMin" class="input mono" inputmode="decimal" value="${show(d.minimum??'')}"></label>
                <label>الهدف <input id="kpiRuleTarget" class="input mono" inputmode="decimal" value="${show(d.target??'')}"></label>
                <label><input id="kpiRuleEnabled" type="checkbox" ${d.saved_rule?.enabled===false?'':'checked'}> تفعيل التنبيه</label>
                <button type="button" class="btn" id="kpiRuleSave">حفظ إعداد الصنف والمخزن</button></div>`:''}`;
              const lots=result.querySelector('#kpiLotsPreview'), lotBox=result.querySelector('#kpiLotsResult');
              lots.onclick=async()=>{
                if(!isActive()||version!==loadVersion||seq!==insightVersion)return;
                lots.disabled=true;lotBox.textContent='جاري التحقق من أدلة الجرد...';
                const p=new URLSearchParams({item_code:d.item_code,store_id:d.store_id});
                const qty=result.querySelector('#kpiFefoQty').value.trim();if(qty)p.set('requested',qty);
                try{
                  const l=await apiFetch('/api/kpi/inventory-insight/lots?'+p);
                  if(!isActive()||version!==loadVersion||seq!==insightVersion)return;
                  const state={NOT_COUNTED:'لا يوجد جرد تشغيلات موثق',STALE_RECOUNT_REQUIRED:'تغير الرصيد أو الحركات؛ يلزم إعادة الجرد',OBSERVATION_MATCHES:'الجرد الموثق يطابق الرصيد وسجل الحركات المرصود'}[l.status];
                  const expiry={UNKNOWN:'غير معروف',EXPIRED_OR_DUE_TODAY:'منتهي أو ينتهي اليوم',NEAR_EXPIRY:'قرب الانتهاء',VALID:'صالح وفق المعاينة'};
                  lotBox.innerHTML=`<p>${show(state)}. هذه معاينة فقط، ليست رصيد تشغيلات حياً ولا إذن صرف.</p>
                    <p>مرجع الجرد: ${show(l.evidence_ref)} | الكمية المؤهلة وفق المعاينة: ${show(l.eligible_quantity)}</p>
                    <div class="table-wrap"><table><thead><tr><th>التشغيل</th><th>الصلاحية</th><th>الكمية عند الجرد</th><th>الحالة</th></tr></thead><tbody>
                    ${l.rows.map(r=>`<tr><td>${show(r.batch_code)}</td><td>${show(r.expiry_date)}</td><td>${show(r.quantity)}</td><td>${show(expiry[r.expiry_status])}</td></tr>`).join('')}</tbody></table></div>
                    <p>ترتيب FEFO المقترح (لا حجز): ${l.fefo_plan.map(r=>show(r.batch_code)+' — '+show(r.quantity)).join('، ')||'غير متاح أو لم تطلب كمية'}</p>
                    ${l.plan_status==='INSUFFICIENT_ELIGIBLE'?'<p>الكمية المؤهلة غير كافية؛ لم يُنشأ اقتراح جزئي.</p>':''}
                    <p>يُستبعد مجهول الصلاحية والمنتهي أو الذي ينتهي اليوم في هذه المعاينة. طريقة WAC دون تغيير.</p>`;
                }catch(err){if(isActive()&&version===loadVersion&&seq===insightVersion)lotBox.textContent=arErr(err,'تعذرت معاينة التشغيلات.');}
                finally{lots.disabled=false;}
              };
              result.querySelector('#kpiLiveLots').onclick=async()=>{
                const btn=result.querySelector('#kpiLiveLots');btn.disabled=true;lotBox.textContent='جاري قراءة الأرصدة الحية...';
                try{
                  const l=await apiFetch('/api/kpi/inventory-insight/lots/live?'+new URLSearchParams({item_code:d.item_code,store_id:d.store_id}));
                  if(!isActive()||version!==loadVersion||seq!==insightVersion)return;
                  lotBox.innerHTML=l.active?`<p>مسار تشغيلات حي تجريبي؛ الرصيد العام: ${show(l.stock_quantity)}. WAC دون تغيير.</p><div class="table-wrap"><table><thead><tr><th>التشغيل</th><th>الصلاحية</th><th>الرصيد</th></tr></thead><tbody>${l.items.map(r=>`<tr><td>${show(r.batch_code)}</td><td>${show(r.expiry_date)}</td><td>${show(r.quantity)}</td></tr>`).join('')}</tbody></table></div>`:'لم يفعّل التتبع الحي لهذا الصنف والمخزن.';
                }catch(err){if(isActive()&&version===loadVersion&&seq===insightVersion)lotBox.textContent=arErr(err,'تعذر قراءة الأرصدة الحية.');}
                finally{btn.disabled=false;}
              };
              const countRows=result.querySelector('#kpiCountRows');
              if(countRows){
                let pending=null;
                const add=result.querySelector('#kpiCountAdd'), saveCount=result.querySelector('#kpiCountSave'), countStatus=result.querySelector('#kpiCountStatus');
                function appendRow(){
                  if(countRows.children.length>=200)return;
                  const row=document.createElement('tr');
                  row.innerHTML='<td><input class="input" maxlength="100" aria-label="التشغيل"></td><td><input type="date" class="input" aria-label="الصلاحية"></td><td><input class="input mono" inputmode="decimal" maxlength="20" aria-label="الكمية الأساسية"></td><td><button type="button" class="btn">حذف</button></td>';
                  row.querySelector('button').onclick=()=>row.remove();countRows.appendChild(row);
                }
                add.onclick=appendRow;appendRow();
                saveCount.onclick=async()=>{
                  if(!isActive()||version!==loadVersion||seq!==insightVersion)return;
                  if(!pending){
                    const evidence=result.querySelector('#kpiLotEvidence').value.trim();
                    if(!evidence){countStatus.textContent='أدخل مرجع الجرد الفعلي.';return;}
                    const lines=Array.from(countRows.children).map(row=>{
                      const [code,expiry,quantity]=row.querySelectorAll('input');
                      return {batch_code:code.value.trim()||null,expiry_date:expiry.value||null,quantity:quantity.value.trim()};
                    });
                    if(lines.some(r=>!/^\d{1,14}(\.\d{1,3})?$/.test(r.quantity)||!/[1-9]/.test(r.quantity)||(!r.batch_code&&r.expiry_date))){countStatus.textContent='تحقق من التشغيلات والكميات الدقيقة؛ لا صلاحية لتشغيل مجهول.';return;}
                    if(!window.crypto?.getRandomValues){countStatus.textContent='المتصفح لا يدعم إنشاء معرف آمن.';return;}
                    const a=crypto.getRandomValues(new Uint8Array(16));a[6]=(a[6]&15)|64;a[8]=(a[8]&63)|128;
                    const hex=Array.from(a,v=>v.toString(16).padStart(2,'0')).join('');
                    const id=[hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-');
                    pending={request_id:id,item_code:d.item_code,store_id:d.store_id,evidence_ref:evidence,lines};
                  }
                  saveCount.disabled=true;add.disabled=true;
                  result.querySelector('#kpiLotEvidence').disabled=true;
                  countRows.querySelectorAll('input,button').forEach(el=>el.disabled=true);
                  try{
                    const saved=await apiFetch('/api/kpi/inventory-insight/lots/count',{method:'POST',body:JSON.stringify(pending)});
                    if(!isActive()||version!==loadVersion||seq!==insightVersion)return;
                    countStatus.textContent='تم توثيق الجرد رقم '+saved.count_id+' دون تعديل الأرصدة.';
                    pending=null;void lots.onclick();
                  }catch(err){
                    if(isActive()&&version===loadVersion&&seq===insightVersion){
                      if(err.httpStatus===400||err.httpStatus===403||err.httpStatus===404||err.httpStatus===409||err.httpStatus===422)pending=null;
                      countStatus.textContent=arErr(err,'تعذر تأكيد الحفظ.')+(pending?' — أعد الضغط بنفس بيانات الطلب للتحقق دون تكرار.':'');
                    }
                  }finally{
                    saveCount.disabled=false;
                    if(!pending){add.disabled=false;result.querySelector('#kpiLotEvidence').disabled=false;countRows.querySelectorAll('input,button').forEach(el=>el.disabled=false);}
                  }
                };
              }
              const save=result.querySelector('#kpiRuleSave');
              if(save)save.onclick=async()=>{
                if(!isActive()||version!==loadVersion||seq!==insightVersion)return;
                const body={item_code:d.item_code,store_id:d.store_id,minimum:result.querySelector('#kpiRuleMin').value.trim(),
                  target:result.querySelector('#kpiRuleTarget').value.trim(),enabled:result.querySelector('#kpiRuleEnabled').checked,revision:d.saved_rule?.revision||0};
                if(!body.minimum||!body.target){toast('حدد الحد والهدف أولاً.','error');return;}
                save.disabled=true;
                try{
                  await apiFetch('/api/kpi/inventory-insight/rule',{method:'PUT',body:JSON.stringify(body)});
                  if(!isActive()||version!==loadVersion||seq!==insightVersion)return;
                  form.elements.minimum.value='';form.elements.target.value='';form.requestSubmit();
                  toast('تم حفظ إعداد الطلب دون ترحيل.','success');
                  if(alertBox.textContent)void loadAlerts();
                }catch(err){if(isActive()&&version===loadVersion&&seq===insightVersion){toast(arErr(err,'تعذر حفظ الإعداد؛ أعد التحليل.'),'error');}}
                finally{save.disabled=false;}
              };
            }catch(err){if(isActive()&&version===loadVersion&&seq===insightVersion)result.textContent=arErr(err,'تعذر تحليل الصنف.');}
          };
        }catch(err){if(isActive()&&version===loadVersion)insightBody.textContent=arErr(err,'تعذر تحميل المخازن.');}
        finally{insightOpen.disabled=false;}
      };
      if (window.ErpFxPro) window.ErpFxPro.enhanceCards(container);
      container.querySelector('#kpiRunBtn').addEventListener('click', () => {
        const yearInput=container.querySelector('#kpiYearInp');
        const value=Number(yearInput.value);
        if(!yearInput.value||!Number.isInteger(value)||value<2020||value>2099){yearInput.reportValidity();toast('حدد سنة مالية صحيحة.','error');return;}
        selYear=value;
        selBranch=container.querySelector('#kpiBrSel').value;
        void load();
      });
      const expBtn = container.querySelector('#kpiExpBtn');
      if (expBtn) {
        expBtn.addEventListener('click', async () => {
          if(expBtn.disabled)return;
          expBtn.disabled=true;
          const exportRequest=requestVersion;
          const current=()=>isActive()&&version===loadVersion&&exportRequest===requestVersion;
          try {
            const exQs = new URLSearchParams({ year: String(requestYear) });
            if (requestBranch) exQs.set('branch_id', requestBranch);
            const started=await downloadExcel(`/api/kpi/export-excel?${exQs.toString()}`, `Executive_KPIs_${requestYear}.xlsx`, current);
            if(started&&current())toast('تم تجهيز ملف Excel للتنزيل.', 'success');
          } catch (err) {
            if(current())toast(arErr(err, 'تعذّر التصدير.'), 'error');
          }finally{if(current())expBtn.disabled=false;}
        });
      }
    }

    await load();
  }

  window.ExecutiveKPIUI = {
    canHandle(screenName) {
      return screenName === 'ExecutiveKPIs';
    },
    async render(item, container, ctx) {
      if (item.screen_name === 'ExecutiveKPIs') await renderExecutiveKPIs(item, container, ctx);
    },
  };
})();
