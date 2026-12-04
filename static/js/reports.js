(() => {
  'use strict';

  const TABS = [
    { key: 'StockBalances', title: 'أرصدة المخازن' },
    { key: 'TransactionsSummary', title: 'ملخص الحركات' },
    { key: 'ItemMovement', title: 'حركة الصنف' },
    { key: 'VehicleOilDue', title: 'استحقاق تغيير الزيوت' },
    { key: 'PrintSettings', title: 'الترويسة والتواقيع والأعمدة' },
  ];

  const STUDIO_PREFS_KEY = 'moit_report_studio_v8';
  function getStudioPrefs() {
    const def = {
      fontSize: 13,
      printFontSize: 12,
      orientation: 'landscape',
      density: 'comfortable',
      headerStyle: 'executive',
      zebra: true,
      showRowNum: true,
    };
    try {
      const saved = JSON.parse(localStorage.getItem(STUDIO_PREFS_KEY) || '{}');
      return { ...def, ...saved };
    } catch {
      return def;
    }
  }
  function saveStudioPrefs(patch) {
    const next = { ...getStudioPrefs(), ...patch };
    try { localStorage.setItem(STUDIO_PREFS_KEY, JSON.stringify(next)); } catch {}
    return next;
  }

  function printOfficialReportA4(title, cols, rows, settings, summaryLine, escapeHtml, targetWindow = null) {
    const win = targetWindow || window.open('', '_blank', 'width=1060,height=780');
    if (!win) { if (window.showToast) window.showToast('يرجى السماح بالنوافذ المنبثقة للطباعة.', 'error'); return; }
    const prefs = getStudioPrefs();
    const h = settings.header || {};
    const sigs = settings.signatories || [];
    const orient = prefs.orientation === 'portrait' ? 'portrait' : 'landscape';
    const fontPx = Math.max(9, Math.min(20, Number(prefs.printFontSize || prefs.fontSize || 12)));
    const padCell = prefs.density === 'compact' ? '4px 6px' : '7px 10px';
    const ths = (prefs.showRowNum ? '<th style="width:36px;text-align:center;">#</th>' : '')
      + cols.map((c) => `<th>${escapeHtml(c.label)}</th>`).join('');
    const trs = rows.map((r, idx) => `<tr>${prefs.showRowNum ? `<td style="text-align:center;color:#475569;font-weight:600;">${idx + 1}</td>` : ''}${cols.map((c) => `<td>${escapeHtml(r[c.key] ?? '')}</td>`).join('')}</tr>`).join('');
    const activeSigs = sigs.filter((s) => (s.title || s.person_name));
    const sigHtml = activeSigs.map((s) => `<div><div class="sig-line"><strong>${escapeHtml(s.title)}</strong><br>${escapeHtml(s.person_name || '')}</div></div>`).join('');
    const totalCols = cols.length + (prefs.showRowNum ? 1 : 0);

    const hdrBg = prefs.headerStyle === 'executive'
      ? 'background:linear-gradient(135deg,#0F172A 0%,#1E293B 100%);color:#F8FAFC;padding:14px 18px;border-radius:10px;border-bottom:3px solid #0EA5E9;'
      : prefs.headerStyle === 'compact'
        ? 'border-bottom:1.5px solid #334155;padding-bottom:6px;'
        : 'border-bottom:2.5px solid #0F172A;padding-bottom:10px;';
    const subCol = prefs.headerStyle === 'executive' ? '#CBD5E1' : '#334155';

    win.document.write(`<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><title>${escapeHtml(title)}</title>
      <style>
        @page { size: A4 ${orient}; margin: 12mm; }
        body{font-family:'Cairo','Segoe UI',Tahoma,sans-serif;color:#0F172A;direction:rtl;margin:0;padding:16px;font-size:${fontPx}px;}
        .hdr{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;${hdrBg}}
        .hdr h2{margin:0 0 3px;font-size:${Math.round(fontPx * 1.45)}px;}
        .sub{font-size:${Math.max(10, fontPx - 1)}px;color:${subCol};}
        .meta-strip{display:flex;justify-content:space-between;align-items:center;gap:12px;background:#F8FAFC;border:1px solid #CBD5E1;border-radius:8px;padding:7px 12px;margin-bottom:10px;font-size:${Math.max(10, fontPx - 1)}px;}
        table{width:100%;border-collapse:collapse;font-size:${fontPx}px;margin-top:6px;}
        thead{display:table-header-group;}
        th,td{border:1px solid #94A3B8;padding:${padCell};text-align:right;word-break:break-word;}
        th{background:#E2E8F0;color:#0F172A;font-weight:700;}
        ${prefs.zebra ? 'tbody tr:nth-child(even){background:#F8FAFC;}' : ''}
        .sigs{display:grid;grid-template-columns:repeat(${Math.max(activeSigs.length, 1)}, 1fr);gap:18px;margin-top:32px;text-align:center;font-size:${fontPx}px;page-break-inside:avoid;}
        .sig-line{border-top:1px solid #334155;margin-top:28px;padding-top:6px;}
        .toolbar-print{display:flex;gap:10px;align-items:center;margin-bottom:12px;padding:8px 12px;background:#0F172A;color:#F8FAFC;border-radius:8px;}
        .toolbar-print button{padding:7px 16px;font-weight:700;border-radius:6px;border:0;background:#0EA5E9;color:#FFF;cursor:pointer;font-family:inherit;}
        @media print { .no-print{display:none !important;} body{padding:0;} }
      </style></head><body>
      <div class="no-print toolbar-print">
        <button onclick="window.print()">🖨️ طباعة التقرير الرسمي (A4 ${orient === 'landscape' ? 'أفقي' : 'عمودي'})</button>
        <span style="font-size:12px;color:#CBD5E1;">حجم الخط: ${fontPx}px · الأعمدة: ${cols.length} · السجلات: ${rows.length}</span>
      </div>
      <div class="hdr">
        <div style="display:flex;align-items:center;gap:12px;">
          ${h.logo_data_url ? `<img src="${h.logo_data_url}" style="height:54px;max-width:110px;object-fit:contain;background:#FFF;padding:3px;border-radius:6px;" alt="Logo">` : ''}
          <div>
            <h2>${escapeHtml(h.company_name || 'إدارة المخازن والأرشفة')}</h2>
            <div class="sub">${escapeHtml(h.system_name || '')}${h.address_line ? ' — ' + escapeHtml(h.address_line) : ''}</div>
          </div>
        </div>
        <div style="text-align:left;">
          <strong style="font-size:${Math.round(fontPx * 1.25)}px;">${escapeHtml(title)}</strong>
          <div class="sub">تاريخ الطباعة: ${new Date().toISOString().slice(0, 10)}</div>
        </div>
      </div>
      <div class="meta-strip">
        <div><strong>ملخص التقرير:</strong> ${escapeHtml(summaryLine || 'تقرير رسمي معتمد')}</div>
        <div><strong>إجمالي السجلات:</strong> ${rows.length} &nbsp;|&nbsp; <strong>الأعمدة المعروضة:</strong> ${cols.length}</div>
      </div>
      <table><thead><tr>${ths}</tr></thead><tbody>${trs || '<tr><td colspan="' + totalCols + '" style="text-align:center;">لا توجد بيانات</td></tr>'}</tbody></table>
      ${sigHtml ? `<div class="sigs">${sigHtml}</div>` : ''}
      <div style="display:flex;justify-content:space-between;align-items:center;gap:16px;margin-top:18px;border-top:1px dashed #CBD5E1;padding-top:10px;page-break-inside:avoid;">
        <div style="font-size:${Math.max(9.5, fontPx - 1.5)}px;color:#64748B;">${escapeHtml(h.footer_text || 'وثيقة صادرة آلياً من نظام إدارة المخازن والأرشفة الإلكتروني')}</div>
        ${window.OfflineQR ? window.OfflineQR.buildVerificationBadge(`INV-SYS|RPT:${title}|ROWS:${rows.length}|AT:${new Date().toISOString().slice(0,16)}`, 'توثيق التقرير') : ''}
      </div>
    </body></html>`);
    win.document.close();
  }

  async function renderReports(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    const TAB_ALIAS = { balances: 'StockBalances', oil: 'VehicleOilDue', summary: 'TransactionsSummary', movement: 'ItemMovement' };
    let activeTab = (window.__moitPendingReportTab && (TAB_ALIAS[window.__moitPendingReportTab] || window.__moitPendingReportTab)) || 'StockBalances';
    window.__moitPendingReportTab = null;
    const today = new Date().toISOString().slice(0, 10);
    const firstDay = today.slice(0, 8) + '01';
    const lookups = await apiFetch('/api/ops/lookups');
    let printSettings = await apiFetch('/api/reports/print-settings');

    // Open synchronously with the click (avoids popup blockers); print only a
    // complete verified response, never substitute stale visible page rows.
    async function printComplete(button, url, title, reportName, summary) {
      if (button.disabled) return;
      const win = window.open('', '_blank', 'width=1060,height=780');
      if (!win) { if (window.showToast) window.showToast('يرجى السماح بالنوافذ المنبثقة للطباعة.', 'error'); return; }
      button.disabled = true;
      const originalText = button.textContent;
      button.textContent = 'جاري إعداد التقرير...';
      win.document.write('<html lang="ar" dir="rtl"><body>جاري إعداد التقرير الكامل...</body></html>');
      win.document.close();
      try {
        const res = await apiFetch(url);
        if (!Array.isArray(res.rows) || res.total_count !== res.rows.length) {
          throw new Error('لم تكتمل جميع سجلات التقرير. لم تتم الطباعة.');
        }
        if (win.closed) return;
        win.document.open();
        printOfficialReportA4(title, getVisibleCols(reportName), res.rows, printSettings, summary(res), escapeHtml, win);
      } catch (err) {
        if (!win.closed) win.close();
        if (window.showToast) window.showToast(err.message || 'تعذّر إعداد التقرير.', 'error');
      } finally {
        button.disabled = false;
        button.textContent = originalText;
      }
    }

    function getVisibleCols(reportName) {
      const defs = (printSettings.column_definitions || {})[reportName] || [];
      const prefs = (printSettings.user_columns || {})[reportName] || {};
      const vis = defs.filter((c) => prefs[c.key] !== false);
      return vis.length ? vis : defs;
    }

    function applyTableFontTo(tableWrapEl) {
      if (!tableWrapEl) return;
      const p = getStudioPrefs();
      tableWrapEl.style.setProperty('--rep-font-size', `${p.fontSize}px`);
      tableWrapEl.classList.add('rep-studio-table');
      tableWrapEl.classList.toggle('rep-compact', p.density === 'compact');
      tableWrapEl.classList.toggle('rep-zebra', Boolean(p.zebra));
    }

    function mountReportStudioBar(hostEl, reportName, tableContainerId, onColumnsChanged) {
      if (!hostEl) return;
      const prefs = getStudioPrefs();
      const defs = (printSettings.column_definitions || {})[reportName] || [];
      const uCols = (printSettings.user_columns || {})[reportName] || {};
      hostEl.innerHTML = `
        <div class="rep-studio-bar">
          <div class="rep-studio-row">
            <button type="button" class="btn btn-sm rep-toggle-cols">⚙️ الأعمدة (${getVisibleCols(reportName).length}/${defs.length})</button>
            <div class="rep-studio-ctrl">
              <span>حجم الخط:</span>
              <input type="range" class="rep-font-range" min="11" max="18" step="1" value="${prefs.fontSize}" style="width:92px;accent-color:var(--primary);">
              <strong class="mono rep-font-val">${prefs.fontSize}px</strong>
            </div>
            <div class="rep-studio-ctrl">
              <span>الطباعة A4:</span>
              <select class="select rep-orient-sel" style="width:auto;padding:4px 8px;font-size:12px;">
                <option value="landscape" ${prefs.orientation === 'landscape' ? 'selected' : ''}>أفقي Landscape</option>
                <option value="portrait" ${prefs.orientation === 'portrait' ? 'selected' : ''}>عمودي Portrait</option>
              </select>
            </div>
            <div class="rep-studio-ctrl">
              <span>الكثافة:</span>
              <select class="select rep-dens-sel" style="width:auto;padding:4px 8px;font-size:12px;">
                <option value="comfortable" ${prefs.density === 'comfortable' ? 'selected' : ''}>مريح</option>
                <option value="compact" ${prefs.density === 'compact' ? 'selected' : ''}>مضغوط</option>
              </select>
            </div>
            <div class="rep-studio-ctrl">
              <span>الترويسة:</span>
              <select class="select rep-hdr-sel" style="width:auto;padding:4px 8px;font-size:12px;">
                <option value="executive" ${prefs.headerStyle === 'executive' ? 'selected' : ''}>تنفيذي حديث</option>
                <option value="classic" ${prefs.headerStyle === 'classic' ? 'selected' : ''}>رسمي كلاسيكي</option>
                <option value="compact" ${prefs.headerStyle === 'compact' ? 'selected' : ''}>مضغوط</option>
              </select>
            </div>
            <label class="rep-studio-ctrl" style="cursor:pointer;"><input type="checkbox" class="perm-check rep-rownum-chk" ${prefs.showRowNum ? 'checked' : ''}><span>ترقيم #</span></label>
            <label class="rep-studio-ctrl" style="cursor:pointer;"><input type="checkbox" class="perm-check rep-zebra-chk" ${prefs.zebra ? 'checked' : ''}><span>تظليل صفوف</span></label>
            <button type="button" class="btn btn-sm btn-ghost rep-goto-hdr">🎨 ضبط الترويسة والشعار</button>
          </div>
          <div class="rep-cols-drawer" style="display:none;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:8px;">
              <strong style="font-size:12.5px;color:var(--primary);">اختر الأعمدة الظاهرة في الجدول وطباعة A4 وتصدير Excel:</strong>
              <div style="display:flex;gap:6px;">
                <button type="button" class="btn btn-sm rep-cols-all">تحديد الكل</button>
                <button type="button" class="btn btn-sm btn-primary rep-cols-save">حفظ وتطبيق</button>
              </div>
            </div>
            <div class="rep-cols-grid">
              ${defs.map((c) => `
                <label class="rep-col-chip">
                  <input type="checkbox" class="perm-check rep-col-chk" data-key="${c.key}" ${uCols[c.key] === false ? '' : 'checked'}>
                  <span>${escapeHtml(c.label)}</span>
                </label>`).join('')}
            </div>
          </div>
        </div>`;

      const drawer = hostEl.querySelector('.rep-cols-drawer');
      const toggleBtn = hostEl.querySelector('.rep-toggle-cols');
      const rangeEl = hostEl.querySelector('.rep-font-range');
      const fontVal = hostEl.querySelector('.rep-font-val');
      const tblEl = () => document.getElementById(tableContainerId);
      applyTableFontTo(tblEl());

      toggleBtn.addEventListener('click', () => {
        drawer.style.display = drawer.style.display === 'none' ? 'block' : 'none';
      });
      rangeEl.addEventListener('input', () => {
        const sz = Number(rangeEl.value);
        fontVal.textContent = `${sz}px`;
        saveStudioPrefs({ fontSize: sz, printFontSize: Math.max(10, sz - 1) });
        applyTableFontTo(tblEl());
      });
      hostEl.querySelector('.rep-orient-sel').addEventListener('change', (e) => {
        saveStudioPrefs({ orientation: e.target.value });
        if (window.showToast) window.showToast(`تم ضبط اتجاه الطباعة A4 إلى ${e.target.value === 'landscape' ? 'أفقي' : 'عمودي'}.`);
      });
      hostEl.querySelector('.rep-dens-sel').addEventListener('change', (e) => {
        saveStudioPrefs({ density: e.target.value });
        applyTableFontTo(tblEl());
      });
      hostEl.querySelector('.rep-hdr-sel').addEventListener('change', (e) => {
        saveStudioPrefs({ headerStyle: e.target.value });
      });
      hostEl.querySelector('.rep-rownum-chk').addEventListener('change', (e) => {
        saveStudioPrefs({ showRowNum: e.target.checked });
      });
      hostEl.querySelector('.rep-zebra-chk').addEventListener('change', (e) => {
        saveStudioPrefs({ zebra: e.target.checked });
        applyTableFontTo(tblEl());
      });
      hostEl.querySelector('.rep-goto-hdr').addEventListener('click', () => {
        activeTab = 'PrintSettings';
        renderTab();
      });
      hostEl.querySelector('.rep-cols-all').addEventListener('click', () => {
        hostEl.querySelectorAll('.rep-col-chk').forEach((chk) => { chk.checked = true; });
      });
      hostEl.querySelector('.rep-cols-save').addEventListener('click', async (ev) => {
        const chks = Array.from(hostEl.querySelectorAll('.rep-col-chk'));
        const checkedCount = chks.filter((c) => c.checked).length;
        if (checkedCount === 0) {
          if (window.showToast) window.showToast('يجب إبقاء عمود واحد على الأقل ظاهراً.', 'error');
          return;
        }
        const colsMap = {};
        chks.forEach((c) => { colsMap[c.dataset.key] = c.checked; });
        await (window.withSubmitLock ? window.withSubmitLock(ev.currentTarget, async () => {
          await apiFetch('/api/reports/column-settings', { method: 'PUT', body: JSON.stringify({ report_name: reportName, columns: colsMap }) });
          printSettings.user_columns = printSettings.user_columns || {};
          printSettings.user_columns[reportName] = colsMap;
          toggleBtn.textContent = `⚙️ الأعمدة (${checkedCount}/${defs.length})`;
          drawer.style.display = 'none';
          if (window.showToast) window.showToast('تم حفظ وتطبيق الأعمدة على الجدول والطباعة والـ Excel.');
          await onColumnsChanged();
        }, 'جاري الحفظ...') : Promise.resolve());
      });
    }

    async function renderTab() {
      const storeOpts = ['<option value="">كل المخازن</option>']
        .concat((lookups.operational_stores || []).map((s) => `<option value="${s.store_id}">${escapeHtml(s.store_path)}</option>`)).join('');
      const itemOpts = (lookups.items || []).map((i) => `<option value="${i.item_id}">${escapeHtml(i.item_code)} — ${escapeHtml(i.item_name)}</option>`).join('');

      container.innerHTML = `
        <div class="panel section-card">
          <div class="tabs-bar">
            ${TABS.map((t) => `<button type="button" class="tab-btn ${t.key === activeTab ? 'active' : ''}" data-tab="${t.key}">${t.title}</button>`).join('')}
          </div>
          <div id="repBody"></div>
        </div>`;

      container.querySelectorAll('.tab-btn').forEach((b) => b.addEventListener('click', () => {
        activeTab = b.dataset.tab;
        renderTab();
      }));

      const body = document.getElementById('repBody');

      if (activeTab === 'StockBalances') {
        body.innerHTML = `
          <div class="toolbar">
            <div class="toolbar-group">
              <select id="rfStore" class="select" style="width:220px;">${storeOpts}</select>
              <select id="rfBal" class="select" style="width:160px;">
                <option value="ALL">كل الأرصدة</option><option value="POSITIVE">أرصدة موجبة</option>
                <option value="ZERO">أرصدة صفرية</option><option value="NEGATIVE">أرصدة سالبة</option>
              </select>
              <input id="rfSearch" class="input" style="width:200px;" placeholder="بحث بالصنف...">
              <button id="rfRun" class="btn btn-primary">عرض</button>
            </div>
            <div class="toolbar-group">
              ${item.can_print ? '<button id="rfPrint" class="btn">طباعة A4</button><button id="rfXlsx" class="btn">تصدير Excel</button>' : ''}
            </div>
          </div>
          <div id="rfStudio"></div><div id="rfSummary" style="margin-bottom:12px;"></div>
          <div id="rfChartBox" style="margin-bottom:18px;"></div>
          <div class="table-wrap" id="rfTable"></div><div id="rfPager"></div>`;

        if (window.__moitPendingBalanceFilter) {
          const bfEl = document.getElementById('rfBal');
          if (bfEl) bfEl.value = window.__moitPendingBalanceFilter;
          window.__moitPendingBalanceFilter = null;
        }
        let lastRows = [];
        const run = async () => {
          const sid = document.getElementById('rfStore').value;
          const bf = document.getElementById('rfBal').value;
          const q = document.getElementById('rfSearch').value;
          const url = `/api/reports/stock-balances?balance_filter=${bf}&search=${encodeURIComponent(q)}${sid ? '&store_id=' + sid : ''}`;
          const res = await apiFetch(url);
          lastRows = res.rows || [];
          const cols = getVisibleCols('StockBalances');
          document.getElementById('rfSummary').innerHTML = `<span class="pill pill-transfer">عدد السجلات: ${res.total_count}</span> <span class="pill pill-ok">إجمالي الكميات: ${res.total_quantity}</span>`;
          if (window.ChartsPro) {
            const topBars = lastRows.slice(0, 6).map((r) => ({ label: `${r.item_name} (${r.store_path})`, count: r.quantity }));
            window.ChartsPro.renderHorizontalBars(document.getElementById('rfChartBox'), topBars, '#0EA5E9');
          }
          let rfPage = 1;
          let rfSize = window.PagerPro ? window.PagerPro.getSavedSize('moit_ps_rep_bal', 25) : 25;
          const drawRfPage = () => {
            const total = lastRows.length;
            const totalPages = Math.max(1, Math.ceil(total / rfSize));
            if (rfPage > totalPages) rfPage = totalPages;
            const slice = lastRows.slice((rfPage - 1) * rfSize, rfPage * rfSize);
            document.getElementById('rfTable').innerHTML = `<table><thead><tr>${cols.map((c) => `<th>${c.label}</th>`).join('')}</tr></thead><tbody>${slice.map((r) => `<tr>${cols.map((c) => `<td>${escapeHtml(r[c.key] ?? '')}</td>`).join('')}</tr>`).join('') || '<tr><td colspan="5" style="text-align:center;color:var(--muted);">لا توجد بيانات</td></tr>'}</tbody></table>`;
            if (window.PagerPro) {
              window.PagerPro.render(document.getElementById('rfPager'), {
                page: rfPage, pageSize: rfSize, totalCount: total, totalPages,
                storageKey: 'moit_ps_rep_bal',
                onChange: (p, ps) => { rfPage = p; rfSize = ps; drawRfPage(); },
              });
            }
          };
          drawRfPage();
        };
        mountReportStudioBar(document.getElementById('rfStudio'), 'StockBalances', 'rfTable', () => run());
        document.getElementById('rfRun').addEventListener('click', run);
        if (document.getElementById('rfPrint')) {
          document.getElementById('rfPrint').addEventListener('click', async () => {
            const sid = document.getElementById('rfStore').value;
            const bf = document.getElementById('rfBal').value;
            const q = document.getElementById('rfSearch').value;
            await printComplete(document.getElementById('rfPrint'), `/api/reports/stock-balances?balance_filter=${bf}&search=${encodeURIComponent(q)}${sid ? '&store_id=' + sid : ''}&page=1&page_size=10000`,
              'تقرير أرصدة المخازن', 'StockBalances', res => `إجمالي السجلات: ${res.total_count}`);
          });
          document.getElementById('rfXlsx').addEventListener('click', () => {
            const sid = document.getElementById('rfStore').value;
            const bf = document.getElementById('rfBal').value;
            const q = document.getElementById('rfSearch').value; window.location.href = `/api/reports/export-excel/StockBalances?balance_filter=${bf}&search=${encodeURIComponent(q)}${sid ? '&store_id=' + sid : ''}`;
          });
        }
        await run();
      } else if (activeTab === 'TransactionsSummary') {
        body.innerHTML = `
          <div class="toolbar">
            <div class="toolbar-group">
              <input id="tsFrom" type="date" class="input mono" style="width:155px;" value="${firstDay}">
              <input id="tsTo" type="date" class="input mono" style="width:155px;" value="${today}">
              <select id="tsType" class="select" style="width:130px;"><option value="ALL">الكل</option><option value="IN">قبض</option><option value="OUT">صرف</option><option value="TRANSFER">تحويل</option></select>
              <select id="tsStore" class="select" style="width:185px;">${storeOpts}</select>
              <select id="tsVeh" class="select" style="width:155px;"><option value="">كل المركبات</option>${(lookups.vehicles || []).map((v) => `<option value="${v.vehicle_id}">${escapeHtml(v.unique_no)}</option>`).join('')}</select>
              <select id="tsDrv" class="select" style="width:150px;"><option value="">كل السائقين</option>${(lookups.drivers || []).map((d) => `<option value="${d.id}">${escapeHtml(d.name)}</option>`).join('')}</select>
              <label style="display:inline-flex;align-items:center;gap:6px;font-size:13px;"><input id="tsOil" type="checkbox" class="perm-check"> زيوت فقط</label>
              <button id="tsRun" class="btn btn-primary">عرض</button>
            </div>
            <div class="toolbar-group">
              ${item.can_print ? '<button id="tsPrint" class="btn">طباعة A4</button><button id="tsXlsx" class="btn">تصدير Excel</button>' : ''}
            </div>
          </div>
          <div id="tsStudio"></div><div id="tsSummary" style="margin-bottom:10px;"></div>
          <div class="table-wrap" id="tsTable"></div><div id="tsPager"></div>`;

        let lastRows = [];
        let tsPage = 1;
        let tsSize = window.PagerPro ? window.PagerPro.getSavedSize('moit_ps_rep_ts', 25) : 25;
        const run = async (resetPage = false) => {
          if (resetPage) tsPage = 1;
          const df = document.getElementById('tsFrom').value, dt = document.getElementById('tsTo').value;
          const tt = document.getElementById('tsType').value, sid = document.getElementById('tsStore').value;
          const vid = document.getElementById('tsVeh').value, did = document.getElementById('tsDrv').value;
          const oil = document.getElementById('tsOil').checked;
          if (window.validateDateRangeUI && !window.validateDateRangeUI(df, dt)) return;
          const qs = `date_from=${df}&date_to=${dt}&trans_type=${tt}${sid ? '&store_id=' + sid : ''}${vid ? '&vehicle_id=' + vid : ''}${did ? '&driver_id=' + did : ''}${oil ? '&oil_only=true' : ''}&page=${tsPage}&page_size=${tsSize}`;
          const res = await apiFetch(`/api/reports/transactions-summary?${qs}`);
          lastRows = res.rows || [];
          const cols = getVisibleCols('TransactionsSummary');
          document.getElementById('tsSummary').innerHTML = `<span class="pill pill-transfer">إجمالي السندات: ${res.total_count}</span> <span class="pill pill-ok">إجمالي سطور الأصناف: ${res.total_lines ?? lastRows.reduce((a, b) => a + (b.lines_count || 0), 0)}</span>`;
          document.getElementById('tsTable').innerHTML = `<table><thead><tr>${cols.map((c) => `<th>${c.label}</th>`).join('')}</tr></thead><tbody>${lastRows.map((r) => `<tr>${cols.map((c) => `<td>${escapeHtml(r[c.key] ?? '')}</td>`).join('')}</tr>`).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted);">لا توجد حركات</td></tr>'}</tbody></table>`;
          if (window.PagerPro) {
            const total = res.total_count ?? lastRows.length;
            window.PagerPro.render(document.getElementById('tsPager'), {
              page: res.page || tsPage, pageSize: tsSize, totalCount: total,
              totalPages: Math.max(1, Math.ceil(total / tsSize)),
              storageKey: 'moit_ps_rep_ts',
              onChange: (p, ps) => { tsPage = p; tsSize = ps; run(false); },
            });
          }
        };
        mountReportStudioBar(document.getElementById('tsStudio'), 'TransactionsSummary', 'tsTable', () => run(false));
        document.getElementById('tsRun').addEventListener('click', () => run(true));
        if (document.getElementById('tsPrint')) {
          document.getElementById('tsPrint').addEventListener('click', async () => {
            const df = document.getElementById('tsFrom').value, dt = document.getElementById('tsTo').value;
            if (window.validateDateRangeUI && !window.validateDateRangeUI(df, dt)) return;
            const tt = document.getElementById('tsType').value, sid = document.getElementById('tsStore').value, vid = document.getElementById('tsVeh').value, did = document.getElementById('tsDrv').value, oil = document.getElementById('tsOil').checked;
            await printComplete(document.getElementById('tsPrint'), `/api/reports/transactions-summary?date_from=${df}&date_to=${dt}&trans_type=${tt}${sid ? '&store_id=' + sid : ''}${vid ? '&vehicle_id=' + vid : ''}${did ? '&driver_id=' + did : ''}${oil ? '&oil_only=true' : ''}&complete=true`,
              'تقرير ملخص الحركات المخزنية', 'TransactionsSummary', () => `الفترة: ${df} إلى ${dt}`);
          });
          document.getElementById('tsXlsx').addEventListener('click', () => {
            const sid = document.getElementById('tsStore').value, vid = document.getElementById('tsVeh').value, did = document.getElementById('tsDrv').value, oil = document.getElementById('tsOil').checked; window.location.href = `/api/reports/export-excel/TransactionsSummary?date_from=${document.getElementById('tsFrom').value}&date_to=${document.getElementById('tsTo').value}&trans_type=${document.getElementById('tsType').value}${sid ? '&store_id=' + sid : ''}${vid ? '&vehicle_id=' + vid : ''}${did ? '&driver_id=' + did : ''}${oil ? '&oil_only=true' : ''}`;
          });
        }
        await run();
      } else if (activeTab === 'ItemMovement') {
        body.innerHTML = `
          <div class="toolbar">
            <div class="toolbar-group">
              <select id="imItem" class="select" style="width:240px;">${itemOpts}</select>
              <select id="imStore" class="select" style="width:190px;">${storeOpts}</select>
              <input id="imFrom" type="date" class="input mono" style="width:150px;" value="${firstDay}">
              <input id="imTo" type="date" class="input mono" style="width:150px;" value="${today}">
              <button id="imRun" class="btn btn-primary">عرض الحركة</button>
            </div>
            <div class="toolbar-group">
              ${item.can_print ? '<button id="imPrint" class="btn">طباعة A4</button><button id="imXlsx" class="btn">تصدير Excel</button>' : ''}
            </div>
          </div>
          <div id="imStudio"></div><div id="imSummary" style="margin-bottom:12px;"></div>
          <div class="table-wrap" id="imTable"></div><div id="imPager"></div>`;

        let lastRows = [];
        let imPage = 1;
        let imSize = window.PagerPro ? window.PagerPro.getSavedSize('moit_ps_rep_im', 25) : 25;
        const run = async (resetPage = false) => {
          if (resetPage) imPage = 1;
          const iid = document.getElementById('imItem').value;
          const sid = document.getElementById('imStore').value;
          const df = document.getElementById('imFrom').value, dt = document.getElementById('imTo').value;
          if (window.validateDateRangeUI && !window.validateDateRangeUI(df, dt)) return;
          const res = await apiFetch(`/api/reports/item-movement?item_id=${iid}&date_from=${df}&date_to=${dt}${sid ? '&store_id=' + sid : ''}&page=${imPage}&page_size=${imSize}`);
          lastRows = res.rows || [];
          const cols = getVisibleCols('ItemMovement');
          document.getElementById('imSummary').innerHTML = `<span class="pill pill-transfer">الرصيد الافتتاحي: ${res.opening_balance}${res.opening_breakdown ? ' (' + escapeHtml(res.opening_breakdown) + ')' : ''}</span> <span class="pill pill-ok">الرصيد الختامي: ${res.closing_balance}${res.closing_breakdown ? ' (' + escapeHtml(res.closing_breakdown) + ')' : ''}</span>`;
          document.getElementById('imTable').innerHTML = `<table><thead><tr>${cols.map((c) => `<th>${c.label}</th>`).join('')}</tr></thead><tbody>${lastRows.map((r) => `<tr>${cols.map((c) => `<td>${escapeHtml(r[c.key] ?? '')}</td>`).join('')}</tr>`).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted);">لا توجد حركة خلال الفترة</td></tr>'}</tbody></table>`;
          if (window.PagerPro) {
            const total = res.total_count ?? lastRows.length;
            window.PagerPro.render(document.getElementById('imPager'), {
              page: res.page || imPage, pageSize: imSize, totalCount: total,
              totalPages: Math.max(1, Math.ceil(total / imSize)),
              storageKey: 'moit_ps_rep_im',
              onChange: (p, ps) => { imPage = p; imSize = ps; run(false); },
            });
          }
        };
        mountReportStudioBar(document.getElementById('imStudio'), 'ItemMovement', 'imTable', () => run(false));
        document.getElementById('imRun').addEventListener('click', () => run(true));
        if (document.getElementById('imPrint')) {
          document.getElementById('imPrint').addEventListener('click', async () => {
            const iid = document.getElementById('imItem').value, sid = document.getElementById('imStore').value, df = document.getElementById('imFrom').value, dt = document.getElementById('imTo').value;
            if (window.validateDateRangeUI && !window.validateDateRangeUI(df, dt)) return;
            await printComplete(document.getElementById('imPrint'), `/api/reports/item-movement?item_id=${iid}&date_from=${df}&date_to=${dt}${sid ? '&store_id=' + sid : ''}&complete=true`,
              'تقرير حركة الصنف', 'ItemMovement', res => `الفترة: ${df} إلى ${dt} | افتتاحي: ${res.opening_balance} | ختامي: ${res.closing_balance}`);
          });
          document.getElementById('imXlsx').addEventListener('click', () => {
            const sid = document.getElementById('imStore').value; window.location.href = `/api/reports/export-excel/ItemMovement?item_id=${document.getElementById('imItem').value}&date_from=${document.getElementById('imFrom').value}&date_to=${document.getElementById('imTo').value}${sid ? '&store_id=' + sid : ''}`;
          });
        }
        await run();
      } else if (activeTab === 'VehicleOilDue') {
        body.innerHTML = `
          <div class="toolbar">
            <div class="toolbar-group">
              <select id="oilStatus" class="select" style="width:180px;"><option value="ALL">كل الحالات</option><option value="OVERDUE">متأخر فوراً</option><option value="SOON">قريب الاستحقاق</option><option value="OK">سليم</option></select>
              <input id="oilThresh" type="number" min="0" max="50000" class="input mono" style="width:130px;" value="500" title="حد التنبيه (كم)">
              <button id="oilRun" class="btn btn-primary">تحديث التقرير</button>
            </div>
            <div class="toolbar-group">
              ${item.can_print ? '<button id="oilPrint" class="btn">طباعة A4</button><button id="oilXlsx" class="btn">تصدير Excel</button>' : ''}
            </div>
          </div>
          <div id="oilChartBox" style="margin-bottom:18px;"></div>
          <div id="oilStudio"></div><div class="table-wrap" id="oilTable"></div><div id="oilPager"></div>`;

        let lastRows = [];
        const run = async () => {
          const st = document.getElementById('oilStatus').value;
          const th = document.getElementById('oilThresh').value || 500;
          const res = await apiFetch(`/api/reports/vehicle-oil-due?status_filter=${st}&threshold_km=${th}`);
          lastRows = res.rows || [];
          const cols = getVisibleCols('VehicleOilDue');
          if (window.ChartsPro) {
            const counts = { OK: 0, SOON: 0, OVERDUE: 0 };
            lastRows.forEach((r) => { if (r.status in counts) counts[r.status]++; });
            window.ChartsPro.renderDonutChart(document.getElementById('oilChartBox'), [
              { label: 'سليم', value: counts.OK, color: '#10B981' },
              { label: 'قريب الاستحقاق', value: counts.SOON, color: '#F59E0B' },
              { label: 'متأخر — يستحق فوراً', value: counts.OVERDUE, color: '#F43F5E' },
            ], 'مركبة');
          }
          let oilPage = 1;
          let oilSize = window.PagerPro ? window.PagerPro.getSavedSize('moit_ps_rep_oil', 25) : 25;
          const drawOilPage = () => {
            const total = lastRows.length;
            const totalPages = Math.max(1, Math.ceil(total / oilSize));
            if (oilPage > totalPages) oilPage = totalPages;
            const slice = lastRows.slice((oilPage - 1) * oilSize, oilPage * oilSize);
            document.getElementById('oilTable').innerHTML = `<table><thead><tr>${cols.map((c) => `<th>${c.label}</th>`).join('')}</tr></thead><tbody>${slice.map((r) => `<tr>${cols.map((c) => {
              if (c.key === 'status_ar') {
                const cls = r.status === 'OVERDUE' ? 'pill-out' : r.status === 'SOON' ? 'pill-warn' : 'pill-ok';
                return `<td><span class="pill ${cls}">${escapeHtml(r.status_ar)}</span></td>`;
              }
              return `<td>${escapeHtml(r[c.key] ?? '')}</td>`;
            }).join('')}</tr>`).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted);">لا توجد مركبات مطابقة</td></tr>'}</tbody></table>`;
            if (window.PagerPro) {
              window.PagerPro.render(document.getElementById('oilPager'), {
                page: oilPage, pageSize: oilSize, totalCount: total, totalPages,
                storageKey: 'moit_ps_rep_oil',
                onChange: (p, ps) => { oilPage = p; oilSize = ps; drawOilPage(); },
              });
            }
          };
          drawOilPage();
        };
        mountReportStudioBar(document.getElementById('oilStudio'), 'VehicleOilDue', 'oilTable', () => run());
        document.getElementById('oilRun').addEventListener('click', run);
        if (document.getElementById('oilPrint')) {
          document.getElementById('oilPrint').addEventListener('click', () => printOfficialReportA4('تقرير استحقاق تغيير زيوت المركبات', getVisibleCols('VehicleOilDue'), lastRows, printSettings, '', escapeHtml));
          document.getElementById('oilXlsx').addEventListener('click', () => {
            const th = document.getElementById('oilThresh').value || 500; window.location.href = `/api/reports/export-excel/VehicleOilDue?status_filter=${document.getElementById('oilStatus').value}&threshold_km=${th}`;
          });
        }
        await run();
      } else if (activeTab === 'PrintSettings') {
        const h = printSettings.header || {};
        const sigs = printSettings.signatories || [];
        let pendingLogo = h.logo_data_url || '';
        const colDefs = printSettings.column_definitions || {};
        const userCols = printSettings.user_columns || {};
        const repTitles = { StockBalances: 'أرصدة المخازن', TransactionsSummary: 'ملخص الحركات', ItemMovement: 'حركة الصنف', VehicleOilDue: 'استحقاق الزيوت' };

        body.innerHTML = `
          <div class="dash-grid">
            <form id="psForm">
              <h4 style="margin-bottom:12px;">إعدادات الترويسة الرسمية وشعار المؤسسة (A4)</h4>
              <div class="form-grid-2">
                <div class="field"><label>اسم المؤسسة / الجهة</label><input id="psComp" class="input" value="${escapeHtml(h.company_name || '')}"></div>
                <div class="field"><label>اسم النظام</label><input id="psSys" class="input" value="${escapeHtml(h.system_name || '')}"></div>
                <div class="field"><label>العنوان</label><input id="psAddr" class="input" value="${escapeHtml(h.address_line || '')}"></div>
                <div class="field"><label>نص التذييل</label><input id="psFtr" class="input" value="${escapeHtml(h.footer_text || '')}"></div>
              </div>
              <div class="field">
                <label>شعار المؤسسة للطباعة الرسمية (PNG / JPG)</label>
                <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
                  <input id="psLogoFile" type="file" accept="image/*" class="input" style="max-width:280px;">
                  <img id="psLogoPrev" src="${pendingLogo}" style="height:48px;border-radius:8px;border:1px solid var(--border);display:${pendingLogo ? 'block' : 'none'};" alt="Logo">
                </div>
              </div>
              <h4 style="margin:16px 0 10px;">الموقّعون في تذييل التقارير</h4>
              <div class="form-grid-2">
                ${[0, 1, 2].map((i) => `
                  <div class="field"><label>صفة الموقّع ${i + 1}</label><input class="input sig-t" value="${escapeHtml((sigs[i] && sigs[i].title) || '')}"></div>
                  <div class="field"><label>الاسم ${i + 1}</label><input class="input sig-n" value="${escapeHtml((sigs[i] && sigs[i].person_name) || '')}"></div>`).join('')}
              </div>
              <div class="rep-hdr-live-preview" id="psLivePreview" style="margin:14px 0;"></div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button type="submit" class="btn btn-primary">حفظ الترويسة والشعار والتواقيع</button>
                <button type="button" id="psClearLogo" class="btn btn-ghost">إزالة الشعار</button>
              </div>
            </form>

            <div>
              <h4 style="margin-bottom:12px;">تخصيص الأعمدة الظاهرة في التقارير والـ Excel</h4>
              ${Object.keys(colDefs).map((rname) => `
                <div style="padding:12px;border-radius:12px;background:var(--bg-hover);border:1px solid var(--border);margin-bottom:12px;">
                  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                    <strong>${repTitles[rname] || rname}</strong>
                    <button type="button" class="btn btn-sm btn-teal save-cols-btn" data-rep="${rname}">حفظ الأعمدة</button>
                  </div>
                  <div style="display:flex;gap:12px;flex-wrap:wrap;">
                    ${colDefs[rname].map((c) => `
                      <label style="display:inline-flex;align-items:center;gap:6px;font-size:13px;">
                        <input type="checkbox" class="perm-check col-chk" data-rep="${rname}" data-key="${c.key}" ${(userCols[rname] && userCols[rname][c.key] === false) ? '' : 'checked'}>
                        ${escapeHtml(c.label)}
                      </label>`).join('')}
                  </div>
                </div>`).join('')}
            </div>
          </div>`;

        document.getElementById('psLogoFile').addEventListener('change', (e) => {
          const f = e.target.files[0];
          if (!f) return;
          const reader = new FileReader();
          reader.onload = () => {
            pendingLogo = String(reader.result);
            const img = document.getElementById('psLogoPrev');
            img.src = pendingLogo;
            img.style.display = 'block';
          };
          reader.readAsDataURL(f);
        });

        const renderHdrPreview = () => {
          const box = document.getElementById('psLivePreview');
          if (!box) return;
          const comp = document.getElementById('psComp').value || 'اسم المؤسسة / الجهة';
          const sys = document.getElementById('psSys').value || 'نظام إدارة المخازن والأرشفة';
          const addr = document.getElementById('psAddr').value || '';
          const ftr = document.getElementById('psFtr').value || '';
          box.innerHTML = `
            <div style="font-size:11.5px;color:var(--primary);margin-bottom:6px;font-weight:700;">معاينة فورية لترويسة الطباعة الرسمية A4:</div>
            <div class="rep-hdr-mock">
              <div style="display:flex;align-items:center;gap:10px;">
                ${pendingLogo ? `<img src="${pendingLogo}" style="height:40px;max-width:84px;object-fit:contain;background:#FFF;padding:2px;border-radius:6px;" alt="Logo">` : ''}
                <div>
                  <div style="font-weight:800;font-size:14px;">${escapeHtml(comp)}</div>
                  <div style="font-size:11.5px;opacity:.8;">${escapeHtml(sys)}${addr ? ' — ' + escapeHtml(addr) : ''}</div>
                </div>
              </div>
              <div style="text-align:left;font-size:11px;opacity:.85;">تقرير رسمي A4<br>${new Date().toISOString().slice(0, 10)}</div>
            </div>
            ${ftr ? `<div style="font-size:11px;color:var(--muted);margin-top:6px;text-align:center;">التذييل: ${escapeHtml(ftr)}</div>` : ''}`;
        };
        ['psComp', 'psSys', 'psAddr', 'psFtr'].forEach((id) => document.getElementById(id).addEventListener('input', renderHdrPreview));
        document.getElementById('psClearLogo').addEventListener('click', () => {
          pendingLogo = '';
          const img = document.getElementById('psLogoPrev');
          img.src = '';
          img.style.display = 'none';
          renderHdrPreview();
        });
        document.getElementById('psLogoFile').addEventListener('change', () => setTimeout(renderHdrPreview, 120));
        renderHdrPreview();

        document.getElementById('psForm').addEventListener('submit', async (e) => {
          e.preventDefault();
          const formEl = e.currentTarget;
          await (window.withSubmitLock ? window.withSubmitLock(formEl, async () => {
            const titles = Array.from(body.querySelectorAll('.sig-t')).map((el) => el.value);
            const names = Array.from(body.querySelectorAll('.sig-n')).map((el) => el.value);
            await apiFetch('/api/reports/print-settings', {
              method: 'PUT',
              body: JSON.stringify({
                header: {
                  company_name: document.getElementById('psComp').value,
                  system_name: document.getElementById('psSys').value,
                  address_line: document.getElementById('psAddr').value,
                  footer_text: document.getElementById('psFtr').value,
                  logo_data_url: pendingLogo,
                },
                signatories: titles.map((t, idx) => ({ title: t, person_name: names[idx] })),
              }),
            });
            printSettings = await apiFetch('/api/reports/print-settings');
            if (window.showToast) window.showToast('تم حفظ الترويسة والشعار والتواقيع بنجاح');
          }) : Promise.resolve());
        });

        body.querySelectorAll('.save-cols-btn').forEach((b) => b.addEventListener('click', async () => {
          const rname = b.dataset.rep;
          const colsMap = {};
          body.querySelectorAll(`.col-chk[data-rep="${rname}"]`).forEach((c) => { colsMap[c.dataset.key] = c.checked; });
          await apiFetch('/api/reports/column-settings', { method: 'PUT', body: JSON.stringify({ report_name: rname, columns: colsMap }) });
          printSettings = await apiFetch('/api/reports/print-settings');
          if (window.showToast) window.showToast('تم حفظ تفضيلات الأعمدة بنجاح');
        }));
      }
    }

    await renderTab();
  }

  window.ReportsUI = { render: renderReports };
})();
