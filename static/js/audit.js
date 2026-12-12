/* Comprehensive Audit Log & Governance Screen (Phase 3)
 * Connects to /api/audit/filters, /api/audit/logs, and /api/audit/export/excel
 */
(() => {
  'use strict';

  const CAT_META = {
    create: { label: 'إضافة / حفظ', cls: 'pill-ok' },
    update: { label: 'تعديل / تحديث', cls: 'pill-transfer' },
    delete: { label: 'حذف / إلغاء', cls: 'pill-out' },
    auth: { label: 'دخول / أمان', cls: 'pill-phase' },
  };

  function printAuditA4(rows, filtersText, escapeHtml, targetWindow) {
    const win = targetWindow || window.open('', '_blank', 'width=1000,height=740');
    if (!win) { if (window.showToast) window.showToast('يرجى السماح بالنوافذ المنبثقة للطباعة.', 'error'); return; }
    const nowStr = new Date().toISOString().slice(0, 19).replace('T', ' ');
    const qrPayload = `INV-SYS|AUDIT|ROWS:${rows.length}|AT:${nowStr}`;
    const qrHtml = window.OfflineQR
      ? window.OfflineQR.buildVerificationBadge(qrPayload, 'توثيق سجل التدقيق')
      : '';

    const trs = rows
      .map(
        (r) => `<tr>
          <td>${r.audit_id}</td>
          <td style="font-family:monospace;">${escapeHtml(r.performed_at)}</td>
          <td>${escapeHtml(r.performed_by)}</td>
          <td>${escapeHtml(r.entity_name)}</td>
          <td>${r.entity_id ?? '—'}</td>
          <td>${escapeHtml(r.action_type)}</td>
          <td>${escapeHtml(r.description)}</td>
        </tr>`
      )
      .join('');

    win.document.write(`<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><title>سجل التدقيق والرقابة الشامل</title>
      <style>
        @page { size: A4 landscape; margin: 12mm; }
        body{font-family:'Cairo','Segoe UI',Tahoma,sans-serif;color:#0F172A;direction:rtl;margin:0;padding:18px;}
        .hdr{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #0F172A;padding-bottom:10px;margin-bottom:14px;}
        table{width:100%;border-collapse:collapse;font-size:12px;margin-top:10px;}
        th,td{border:1px solid #94A3B8;padding:6px 8px;text-align:right;}
        th{background:#F1F5F9;font-weight:700;}
        thead{display:table-header-group;}
        @media print { .no-print{display:none;} }
      </style></head><body>
      <div class="no-print" style="margin-bottom:12px;"><button onclick="window.print()" style="padding:8px 18px;font-weight:bold;cursor:pointer;">طباعة سجل التدقيق (A4)</button></div>
      <div class="hdr">
        <div>
          <h2 style="margin:0;">سجل التدقيق والرقابة الشامل (Audit Log)</h2>
          <div style="font-size:12.5px;color:#334155;">إدارة المخازن والأرشفة — ${escapeHtml(filtersText || 'جميع السجلات')}</div>
        </div>
        ${qrHtml}
      </div>
      <table>
        <thead><tr><th>#</th><th>التاريخ والوقت</th><th>المستخدم</th><th>الوحدة</th><th>المعرف</th><th>العملية</th><th>الوصف</th></tr></thead>
        <tbody>${trs || '<tr><td colspan="7" style="text-align:center;">لا توجد سجلات مطابقة.</td></tr>'}</tbody>
      </table>
    </body></html>`);
    win.document.close();
  }

  async function render(container, helpers) {
    const { apiFetch, escapeHtml } = helpers || {};
    const item = (helpers && helpers.item) || null;
    const state = {
      entity_name: '',
      action_type: '',
      performed_by: '',
      date_from: '',
      date_to: '',
      search: '',
      page: 1,
      page_size: 40,
      lastRows: [],
    };

    container.innerHTML = `
      <div class="kpi-grid" id="auditKpiGrid" style="margin-bottom:18px;">
        <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">إجمالي السجلات المطابقة</div><div id="akTotal" class="kpi-value">—</div></div>
        <div class="panel kpi-card" style="--kpi-accent:var(--emerald);"><div class="kpi-label">عمليات الإضافة والحفظ</div><div id="akCreates" class="kpi-value">—</div></div>
        <div class="panel kpi-card" style="--kpi-accent:var(--rose);"><div class="kpi-label">الحذف والإلغاء</div><div id="akDeletes" class="kpi-value">—</div></div>
        <div class="panel kpi-card" style="--kpi-accent:var(--amber);"><div class="kpi-label">الدخول والأمان</div><div id="akAuth" class="kpi-value">—</div></div>
      </div>

      <div class="panel section-card" style="margin-bottom:16px;">
        <div class="section-head"><div><h3>مركز السلامة المالية</h3><p>نتائج تدقيق نسخة معزولة للقراءة فقط — ليست نتيجة لحظية لقاعدة الإنتاج.</p></div><button type="button" id="integrityLoad" class="btn">عرض آخر نتائج التدقيق</button>${item&&item.can_print!==false?'<button type="button" id="integrityExport" class="btn">تصدير أدلة JSON</button>':''}</div>
        <div id="integrityResults" role="status">لم يتم تحميل الأدلة.</div>
      </div>
      <div class="panel section-card">
        <div class="section-head" style="flex-wrap:wrap;gap:12px;">
          <div>
            <h3>سجل التدقيق والرقابة الشامل</h3>
            <div class="section-sub">استعلام مباشر من <code>dbo.vw_AuditLogDetailed</code> مع فلاتر متعددة وتصدير Excel RTL</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            ${(item && item.can_print === false) ? '' : '<button id="auditPrintBtn" type="button" class="btn">🖨️ طباعة A4 + QR</button>'}
            ${(item && item.can_print === false) ? '' : '<button id="auditExcelBtn" type="button" class="btn btn-primary">📊 تصدير Excel</button>'}
          </div>
        </div>

        <div class="filter-bar" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:14px 0 18px;">
          <select id="afEntity" class="select"><option value="">كل الوحدات / الجداول</option></select>
          <select id="afAction" class="select"><option value="">كل العمليات</option></select>
          <select id="afUser" class="select"><option value="">كل المستخدمين</option></select>
          <input id="afFrom" type="date" class="input" title="من تاريخ">
          <input id="afTo" type="date" class="input" title="إلى تاريخ">
          <input id="afSearch" type="text" class="input" placeholder="بحث في الوصف أو المعرف...">
          <div style="display:flex;gap:6px;">
            <button id="afApplyBtn" type="button" class="btn btn-primary" style="flex:1;">تصفية</button>
            <button id="afResetBtn" type="button" class="btn" title="مسح الفلاتر">مسح</button>
          </div>
        </div>

        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>التاريخ والوقت</th>
                <th>المستخدم</th>
                <th>الوحدة / الجدول</th>
                <th>المعرف</th>
                <th>نوع العملية</th>
                <th>الوصف التفصيلي</th>
              </tr>
            </thead>
            <tbody id="auditTableBody">
              <tr><td colspan="7" style="text-align:center;color:var(--muted);padding:26px;">جاري تحميل سجل التدقيق...</td></tr>
            </tbody>
          </table>
        </div>

        <div id="auditPager" style="display:flex;justify-content:space-between;align-items:center;margin-top:14px;flex-wrap:wrap;gap:10px;">
          <div id="auditPageInfo" style="font-size:13px;color:var(--muted);">—</div>
          <div style="display:flex;gap:8px;">
            <button id="auditPrevBtn" type="button" class="btn">السابق</button>
            <button id="auditNextBtn" type="button" class="btn">التالي</button>
          </div>
        </div>
      </div>
    `;

    const screenRoot = container.querySelector('#auditKpiGrid');
    const alive = () => screenRoot.isConnected && container.contains(screenRoot) && container.style.display !== 'none';
    let loadVersion = 0;
    const integrityBtn=container.querySelector('#integrityLoad');
    const integrityExport=container.querySelector('#integrityExport');
    if(integrityExport)integrityExport.onclick=async()=>{
      integrityExport.disabled=true;
      try{
        const r=await apiFetch('/api/audit/financial-integrity/export');
        if(r.format!=='MOIT_FINANCIAL_INTEGRITY_V1'||r.report?.status!=='AVAILABLE')throw Error('لا تتوفر أدلة قابلة للتصدير.');
        const url=URL.createObjectURL(new Blob([JSON.stringify(r,null,2)],{type:'application/json;charset=utf-8'}));
        const link=document.createElement('a');link.href=url;link.download='MOIT_Financial_Integrity.json';document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
      }catch(err){window.showToast?.(err.message||'تعذر تصدير نتائج التدقيق.','error');}
      finally{integrityExport.disabled=false;}
    };
    integrityBtn.onclick=async()=>{
      integrityBtn.disabled=true;
      const target=container.querySelector('#integrityResults');
      target.textContent='جاري قراءة سجل التدقيق المحفوظ...';
      try{
        const r=await apiFetch('/api/audit/financial-integrity');
        if(!alive()||!target.isConnected)return;
        if(r.status!=='AVAILABLE'){target.textContent=r.status==='NOT_CONFIGURED'?'لم يحدد المسؤول سجل نسخة التدقيق المعزولة.':'أدلة التدقيق غير متوفرة أو غير صالحة.';return;}
        const labels={DONE:'مكتملة',FAILED:'فشلت',QUEUED:'في الانتظار',RUNNING:'قيد التنفيذ',CHECKS_PASSED:'اجتازت الفحوص المسجلة',DIFFERENCES:'فروق تحتاج تدقيقاً',REVIEW_REQUIRED:'تحتاج مراجعة',EVIDENCE_UNAVAILABLE:'الأدلة غير متوفرة',PASS:'ناجح',DIFFERENCE:'فرق'};
        target.innerHTML=`<p>النسخة: ${escapeHtml(r.target)} | المحرك: ${escapeHtml(r.engine)} | ليس اعتمادًا لقاعدة الإنتاج.</p>`+
          (r.jobs||[]).map((j,i)=>`<details ${i===0?'open':''}><summary>${escapeHtml(labels[j.state]||'غير معروف')} — ${escapeHtml(labels[j.outcome]||'لا توجد نتيجة')} — ${escapeHtml(new Date(j.created*1000).toLocaleString('ar'))}</summary>
            <p>تغطية الفحوص الحالية: ${j.coverage==='ALL_CURRENT_CHECK_NAMES_PRESENT'?'جميع الأسماء موجودة؛ إصدار الاستعلامات غير متحقق':j.coverage==='MISSING_CURRENT_CHECK_NAMES'?'فحوص غير موجودة في الدليل: '+j.missing_current_checks.length:'غير متحققة'}.</p>
            <p>المحاولات: ${escapeHtml(String(j.attempts))} | الفروق: ${j.checks.filter(x=>x.status==='DIFFERENCE').length} | المراجعة: ${j.checks.filter(x=>x.status==='REVIEW_REQUIRED').length}</p>
            <div class="table-wrap"><table><thead><tr><th>الفحص</th><th>الحالة</th><th>عدد السجلات</th></tr></thead><tbody>${j.checks.map(x=>`<tr><td>${escapeHtml(x.name)}</td><td>${escapeHtml(labels[x.status]||'غير معروف')}</td><td>${escapeHtml(String(x.count))}</td></tr>`).join('')}</tbody></table></div></details>`).join('')+
          (!(r.jobs||[]).length?'<p>لا توجد مهام تدقيق محفوظة.</p>':'');
      }catch(_){if(alive()&&target.isConnected)target.textContent='تعذر قراءة نتائج التدقيق؛ لا توجد نتيجة معتمدة.';}
      finally{integrityBtn.disabled=false;}
    };

    function buildQueryParams() {
      const p = new URLSearchParams();
      if (state.entity_name) p.set('entity_name', state.entity_name);
      if (state.action_type) p.set('action_type', state.action_type);
      if (state.performed_by) p.set('performed_by', state.performed_by);
      if (state.date_from) p.set('date_from', state.date_from);
      if (state.date_to) p.set('date_to', state.date_to);
      if (state.search) p.set('search', state.search);
      p.set('page', String(state.page));
      p.set('page_size', String(state.page_size));
      return p.toString();
    }

    async function loadFilters() {
      try {
        const f = await apiFetch('/api/audit/filters');
        if (!alive()) return;
        const fill = (id, list, allLabel) => {
          const sel = container.querySelector(id);
          if (!sel) return;
          sel.innerHTML = `<option value="">${allLabel}</option>` +
            (list || []).map((v) => `<option value="${escapeHtml(v)}">${escapeHtml(v)}</option>`).join('');
        };
        fill('#afEntity', f.entities, 'كل الوحدات / الجداول');
        fill('#afAction', f.actions, 'كل العمليات');
        fill('#afUser', f.users, 'كل المستخدمين');
      } catch (_) {}
    }

    async function loadLogs() {
      if (!alive()) return;
      const version = ++loadVersion;
      const tbody = container.querySelector('#auditTableBody');
      const isCurrent = () => alive() && version === loadVersion && container.contains(tbody);
      tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;color:var(--muted);padding:24px;">جاري الاستعلام...</td></tr>';
      try {
        const _df = document.getElementById('afFrom')?.value || '', _dt = document.getElementById('afTo')?.value || '';
      if (window.validateDateRangeUI && !window.validateDateRangeUI(_df, _dt)) return;
      const res = await apiFetch(`/api/audit/logs?${buildQueryParams()}`);
        if (!isCurrent()) return;
        state.lastRows = res.rows || [];
        const k = res.kpis || {};
        container.querySelector('#akTotal').textContent = (k.total ?? 0).toLocaleString('ar-EG');
        container.querySelector('#akCreates').textContent = (k.creates ?? 0).toLocaleString('ar-EG');
        container.querySelector('#akDeletes').textContent = (k.deletes ?? 0).toLocaleString('ar-EG');
        container.querySelector('#akAuth').textContent = (k.auth ?? 0).toLocaleString('ar-EG');

        if (!state.lastRows.length) {
          tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;color:var(--muted);padding:28px;">لا توجد سجلات تدقيق مطابقة للفلاتر المحددة.</td></tr>';
        } else {
          tbody.innerHTML = state.lastRows
            .map((r) => {
              const cm = CAT_META[r.action_category] || CAT_META.update;
              return `<tr>
                <td class="mono">${r.audit_id}</td>
                <td class="mono" style="white-space:nowrap;">${escapeHtml(r.performed_at)}</td>
                <td><strong>${escapeHtml(r.performed_by)}</strong></td>
                <td class="mono">${escapeHtml(r.entity_name)}</td>
                <td class="mono">${r.entity_id ?? '—'}</td>
                <td><span class="pill ${cm.cls}" title="${cm.label}">${escapeHtml(r.action_type)}</span></td>
                <td>${escapeHtml(r.description)}</td>
              </tr>`;
            })
            .join('');
        }

        if (window.PagerPro) {
          window.PagerPro.render(container.querySelector('#auditPager'), {
            page: res.page, pageSize: state.page_size,
            totalCount: res.total_count, totalPages: res.total_pages,
            storageKey: 'moit_ps_audit',
            onChange: (p, ps) => { state.page = p; state.page_size = ps; loadLogs(); },
          });
        } else {
          container.querySelector('#auditPageInfo').textContent =
            `صفحة ${res.page} من ${res.total_pages} — إجمالي السجلات: ${res.total_count}`;
        }
      } catch (err) {
        if (!isCurrent()) return;
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--rose);padding:24px;">${escapeHtml(err.message)}</td></tr>`;
      }
    }

    function readInputs() {
      state.entity_name = container.querySelector('#afEntity').value;
      state.action_type = container.querySelector('#afAction').value;
      state.performed_by = container.querySelector('#afUser').value;
      state.date_from = container.querySelector('#afFrom').value;
      state.date_to = container.querySelector('#afTo').value;
      state.search = container.querySelector('#afSearch').value.trim();
    }

    container.querySelector('#afApplyBtn').addEventListener('click', () => {
      readInputs();
      state.page = 1;
      loadLogs();
    });

    container.querySelector('#afResetBtn').addEventListener('click', () => {
      ['#afEntity', '#afAction', '#afUser', '#afFrom', '#afTo', '#afSearch'].forEach((id) => {
        container.querySelector(id).value = '';
      });
      readInputs();
      state.page = 1;
      loadLogs();
    });

    container.querySelector('#afSearch').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { readInputs(); state.page = 1; loadLogs(); }
    });

    container.querySelector('#auditPrevBtn').addEventListener('click', () => {
      if (state.page > 1) { state.page--; loadLogs(); }
    });
    container.querySelector('#auditNextBtn').addEventListener('click', () => {
      state.page++;
      loadLogs();
    });

    const auditExcelEl = container.querySelector('#auditExcelBtn');
      if (auditExcelEl) auditExcelEl.addEventListener('click', () => {
      readInputs();
      const qs = buildQueryParams();
      window.location.href = `/api/audit/export/excel?${qs}`;
      if (window.showToast) window.showToast('جاري تنزيل سجل التدقيق بصيغة Excel...');
    });

    const printBtn = container.querySelector('#auditPrintBtn');
    if (printBtn) printBtn.addEventListener('click', async () => {
      if (!alive() || printBtn.disabled) return;
      readInputs();
      if (window.validateDateRangeUI && !window.validateDateRangeUI(state.date_from, state.date_to)) return;
      const fDesc = [state.entity_name, state.action_type, state.performed_by, state.date_from, state.date_to, state.search]
        .filter(Boolean).join(' | ');
      const qs = new URLSearchParams(buildQueryParams());
      qs.set('complete','true');
      const win = window.open('', '_blank', 'width=1000,height=740');
      if (!win) { if (window.showToast) window.showToast('يرجى السماح بالنوافذ المنبثقة للطباعة.', 'error'); return; }
      printBtn.disabled = true;
      const oldText = printBtn.textContent;
      printBtn.textContent = 'جاري إعداد سجل التدقيق...';
      win.document.write('<html lang="ar" dir="rtl"><body>جاري إعداد سجل التدقيق الكامل...</body></html>');
      win.document.close();
      try {
        const result = await apiFetch('/api/audit/logs?' + qs.toString());
        if (!Array.isArray(result.rows) || result.total_count !== result.rows.length) throw new Error('لم تكتمل سجلات التدقيق. لم تتم الطباعة.');
        if (!win.closed) {
          win.document.open();
          printAuditA4(result.rows, fDesc, escapeHtml, win);
        }
      } catch (err) {
        if (!win.closed) win.close();
        if (window.showToast) window.showToast(err.message || 'تعذر إعداد سجل التدقيق.', 'error');
      } finally {
        printBtn.disabled = false;
        printBtn.textContent = oldText;
      }
    });

    await loadFilters();
    await loadLogs();
  }

  window.AuditUI = { render };
})();
