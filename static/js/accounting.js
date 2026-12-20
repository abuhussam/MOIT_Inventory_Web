/**
 * ERP Phase 1 — Sovereign Luminous Glass Accounting UI (v13.0)
 * Screens: ChartOfAccounts, CostCenters, Currencies, FiscalPeriods, Branches
 * Zero native dialogs, full RTL, RBAC-gated, TreePro + BulkImportPro integrated.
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

  function openModal(title, bodyHtml, onSubmit, widthPx = 640) {
    return window.GlassModalPro.open({ title, bodyHtml, onSubmit, widthPx, errorFallback: 'تعذّر حفظ البيانات.' });
  }

  // ==========================================================
  // 1. CHART OF ACCOUNTS (شجرة الحسابات القياسية)
  // ==========================================================
  async function renderChartOfAccounts(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeSubTab = 'coa';
    let search = '';
    let rootFilter = '';
    let viewMode = 'tree';
    let acctGroups = [];

    const GRP_TYPE_AR = {
      REPORTING: 'تقارير مالية تحليلية',
      CASHFLOW: 'قائمة التدفقات النقدية',
      TREASURY_SCOPE: 'تقييد حسابات الخزينة',
      EXPENSE_CONTROL: 'رقابة المصروفات',
    };

    async function openResolverPreviewModal() {
      const [sgRes, cgRes, stRes, catRes] = await Promise.all([
        apiFetch('/api/groups/suppliers').catch(() => ({ items: [] })),
        apiFetch('/api/groups/customers').catch(() => ({ items: [] })),
        apiFetch('/api/master/stores').catch(() => ({ items: [] })),
        apiFetch('/api/master/categories').catch(() => ({ items: [] })),
      ]);
      const sgs = sgRes.items || [];
      const cgs = cgRes.items || [];
      const sts = stRes.items || [];
      const cats = catRes.items || [];

      const { bd } = openModal('🧭 معاينة محرك الترحيل الهرمي الحي (Posting Resolver)', `
        <div class="form-grid-2" style="margin-bottom:12px;">
          <div class="field"><label>مجموعة الموردين</label><select id="rpSupGrp" class="select"><option value="">— افتراضي النظام (2101) —</option>${sgs.map((g) => `<option value="${g.group_id}">${escapeHtml(g.group_code)} — ${escapeHtml(g.group_name)}</option>`).join('')}</select></div>
          <div class="field"><label>مجموعة العملاء</label><select id="rpCusGrp" class="select"><option value="">— افتراضي النظام (1104) —</option>${cgs.map((g) => `<option value="${g.group_id}">${escapeHtml(g.group_code)} — ${escapeHtml(g.group_name)}</option>`).join('')}</select></div>
          <div class="field"><label>المخزن</label><select id="rpStore" class="select"><option value="">— بدون مخزن محدد —</option>${sts.map((s) => `<option value="${s.store_id}">${escapeHtml(s.store_code)} — ${escapeHtml(s.store_name)}</option>`).join('')}</select></div>
          <div class="field"><label>تصنيف الصنف</label><select id="rpCat" class="select"><option value="">— بدون تصنيف محدد —</option>${cats.map((c) => `<option value="${c.category_id}">${escapeHtml(c.category_code)} — ${escapeHtml(c.category_name)}</option>`).join('')}</select></div>
        </div>
        <div id="rpResultBox" style="padding:12px;border-radius:12px;border:1px solid var(--border);background:rgba(56,189,248,0.06);">جاري التحميل...</div>
        <div style="display:flex;justify-content:flex-end;margin-top:14px;"><button type="button" class="btn acct-m-close">إغلاق</button></div>
      `, null, 760);

      const refreshPreview = async () => {
        const qs = new URLSearchParams();
        const vSg = bd.querySelector('#rpSupGrp').value;
        const vCg = bd.querySelector('#rpCusGrp').value;
        const vSt = bd.querySelector('#rpStore').value;
        const vCt = bd.querySelector('#rpCat').value;
        if (vSg) qs.set('supplier_group_id', vSg);
        if (vCg) qs.set('customer_group_id', vCg);
        if (vSt) qs.set('store_id', vSt);
        if (vCt) qs.set('category_id', vCt);
        const res = await apiFetch(`/api/groups/resolve-preview?${qs.toString()}`).catch(() => null);
        const box = bd.querySelector('#rpResultBox');
        if (!res) { box.innerHTML = '<span style="color:var(--muted);">تعذّر استدعاء المعاينة.</span>'; return; }
        const ic = res.inventory_and_cogs || {};
        const fmtR = (obj) => obj ? `<span class="mono" style="font-weight:700;">${escapeHtml(obj.account_code || '—')}</span> ${escapeHtml(obj.account_name || '')} <span class="pill pill-transfer" style="font-size:10px;">${escapeHtml(obj.source_tier || '')}</span>` : '—';
        box.innerHTML = `
          <div class="table-wrap"><table>
            <thead><tr><th>وظيفة التوجيه المحاسبي</th><th>الحساب المُحتسب تلقائياً ومستوى الأولوية</th></tr></thead>
            <tbody>
              <tr><td>ذمم الموردين (AP)</td><td>${fmtR(res.supplier_control)}</td></tr>
              <tr><td>ذمم العملاء (AR)</td><td>${fmtR(res.customer_control)}</td></tr>
              <tr><td>أصل المخزون (Inventory)</td><td>${fmtR(ic.inventory)}</td></tr>
              <tr><td>إيراد المبيعات (Revenue)</td><td>${fmtR(ic.revenue)}</td></tr>
              <tr><td>تكلفة المبيعات (COGS)</td><td>${fmtR(ic.cogs)}</td></tr>
              <tr><td>مصروف الصرف الداخلي</td><td>${fmtR(ic.internal_issue_expense)} ${ic.auto_post_internal_issue ? '<span class="pill pill-ok">ترحيل آلي مفعّل ✓</span>' : '<span class="pill pill-phase">يدوي</span>'}</td></tr>
              <tr><td>حساب فروقات الجرد السنوي</td><td>${fmtR(ic.variance)}</td></tr>
            </tbody>
          </table></div>`;
      };
      ['#rpSupGrp', '#rpCusGrp', '#rpStore', '#rpCat'].forEach((sel) => bd.querySelector(sel).addEventListener('change', refreshPreview));
      await refreshPreview();
    }

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'coaSearch');
      const [data, gRes] = await Promise.all([
        apiFetch(`/api/accounting/accounts?search=${encodeURIComponent(search)}&root_type=${encodeURIComponent(rootFilter)}`),
        apiFetch('/api/groups/accounts').catch(() => ({ items: [] })),
      ]);
      const rows = data.items || [];
      acctGroups = gRes.items || [];
      if (currentSearch && !currentSearch()) return;
      const _snap = window.captureInputFocus ? window.captureInputFocus() : null;

      const subTabsHtml = `
        <div class="erp-subtabs" role="tablist">
          <button type="button" class="erp-subtab ${activeSubTab === 'coa' ? 'active' : ''}" data-subtab="coa">🌳 شجرة الحسابات (${rows.length})</button>
          <button type="button" class="erp-subtab ${activeSubTab === 'groups' ? 'active' : ''}" data-subtab="groups">🗂️ مجموعات الحسابات التحليلية (${acctGroups.length})</button>
        </div>`;

      if (activeSubTab === 'groups') {
        const accMap = new Map(rows.map((a) => [Number(a.account_id), a]));
        container.innerHTML = `
          ${subTabsHtml}
          <div class="panel section-card">
            <div class="toolbar">
              <div class="toolbar-group">
                <span style="font-weight:700;color:var(--text);">مجموعات الحسابات التحليلية والرقابية (التدفقات النقدية · تقييد الخزينة · الرقابة)</span>
              </div>
              <div class="toolbar-group" style="display:flex;gap:8px;flex-wrap:wrap;">
                <button id="openResolverPreviewBtn" type="button" class="btn">🧭 معاينة الترحيل الهرمي</button>
                ${item.can_add ? '<button id="addAcctGroupBtn" type="button" class="btn btn-primary">+ مجموعة حسابات جديدة</button>' : ''}
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>الكود</th><th>اسم المجموعة</th><th>التصنيف الوظيفي</th><th>الوصف</th><th>الحسابات المرتبطة</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${acctGroups.map((g) => {
                    const ids = g.account_ids || [];
                    const preview = ids.slice(0, 3).map((aid) => { const a = accMap.get(Number(aid)); return a ? a.account_code : `#${aid}`; }).join('، ');
                    return `
                      <tr>
                        <td class="mono" style="font-weight:700;">${escapeHtml(g.group_code)}</td>
                        <td style="font-weight:700;">${escapeHtml(g.group_name)}</td>
                        <td><span class="pill pill-transfer">${escapeHtml(GRP_TYPE_AR[g.group_type] || g.group_type)}</span></td>
                        <td>${escapeHtml(g.description || '—')}</td>
                        <td><span class="pill pill-ok">${ids.length} حساب</span> ${preview ? `<small class="mono" style="color:var(--muted);">(${escapeHtml(preview)}${ids.length > 3 ? '...' : ''})</small>` : ''}</td>
                        <td style="display:flex;gap:6px;flex-wrap:wrap;">${item.can_edit ? `<button type="button" class="btn btn-sm edit-ag-btn" data-id="${g.account_group_id}">✏️ تعديل</button><button type="button" class="btn btn-sm assign-ag-btn" data-id="${g.account_group_id}">🔗 تعيين الحسابات</button>` : '—'}</td>
                      </tr>`;
                  }).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:20px;">لا توجد مجموعات حسابات مسجلة.</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>`;

        container.querySelectorAll('.erp-subtab').forEach((b) => b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); }));
        const prevBtn = document.getElementById('openResolverPreviewBtn');
        if (prevBtn) prevBtn.addEventListener('click', openResolverPreviewModal);

        container.querySelectorAll('.edit-ag-btn').forEach((btn) => {
          btn.addEventListener('click', () => {
            const g = acctGroups.find((x) => Number(x.account_group_id) === Number(btn.dataset.id));
            if (!g) return;
            openModal(`تعديل مجموعة الحسابات — ${g.group_code}`, `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>كود المجموعة</label><input name="group_code" class="input mono" required value="${escapeHtml(g.group_code)}"></div>
                  <div class="field"><label>اسم المجموعة</label><input name="group_name" class="input" required value="${escapeHtml(g.group_name)}"></div>
                  <div class="field"><label>التصنيف الوظيفي</label><select name="group_type" class="input">
                    <option value="REPORTING" ${g.group_type === 'REPORTING' ? 'selected' : ''}>تقارير مالية تحليلية</option>
                    <option value="CASHFLOW" ${g.group_type === 'CASHFLOW' ? 'selected' : ''}>قائمة التدفقات النقدية</option>
                    <option value="TREASURY_SCOPE" ${g.group_type === 'TREASURY_SCOPE' ? 'selected' : ''}>تقييد حسابات الخزينة</option>
                    <option value="EXPENSE_CONTROL" ${g.group_type === 'EXPENSE_CONTROL' ? 'selected' : ''}>رقابة المصروفات</option>
                  </select></div>
                  <div class="field"><label>الحالة</label><select name="is_active" class="input"><option value="1" ${g.is_active !== false ? 'selected' : ''}>نشطة</option><option value="0" ${g.is_active === false ? 'selected' : ''}>موقوفة</option></select></div>
                  <div class="field" style="grid-column:1/-1;"><label>الوصف</label><input name="description" class="input" value="${escapeHtml(g.description || '')}"></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn acct-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ التعديلات</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              await apiFetch(`/api/groups/accounts/${g.account_group_id}`, {
                method: 'PUT',
                body: JSON.stringify({
                  group_code: fd.get('group_code'),
                  group_name: fd.get('group_name'),
                  group_type: fd.get('group_type') || 'REPORTING',
                  description: fd.get('description') || '',
                  is_active: fd.get('is_active') === '1',
                }),
              });
              close();
              if (window.showToast) window.showToast('تم تحديث مجموعة الحسابات بنجاح', 'success');
              await load();
            });
          });
        });

        const addAgBtn = document.getElementById('addAcctGroupBtn');
        if (addAgBtn) {
          addAgBtn.addEventListener('click', () => openModal('إضافة مجموعة حسابات تحليلية جديدة', `
            <form>
              <div class="form-grid-2">
                <div class="field"><label>كود المجموعة (مثل AG-OPEX)</label><input name="group_code" class="input mono" required placeholder="AG-OPEX"></div>
                <div class="field"><label>اسم المجموعة</label><input name="group_name" class="input" required placeholder="المصروفات التشغيلية الخاضعة للرقابة"></div>
                <div class="field"><label>التصنيف الوظيفي</label>
                  <select name="group_type" class="select">
                    <option value="REPORTING">تقارير مالية تحليلية (REPORTING)</option>
                    <option value="CASHFLOW">قائمة التدفقات النقدية (CASHFLOW)</option>
                    <option value="TREASURY_SCOPE">تقييد حسابات الخزينة (TREASURY_SCOPE)</option>
                    <option value="EXPENSE_CONTROL">رقابة المصروفات (EXPENSE_CONTROL)</option>
                  </select>
                </div>
                <div class="field"><label>الوصف</label><input name="description" class="input" placeholder="وصف مختصر لغرض المجموعة"></div>
              </div>
              <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;">
                <button type="button" class="btn acct-m-close">إلغاء</button>
                <button type="submit" class="btn btn-primary">حفظ المجموعة</button>
              </div>
            </form>`, async (form, close) => {
            const fd = new FormData(form);
            await apiFetch('/api/groups/accounts', {
              method: 'POST',
              body: JSON.stringify({
                group_code: String(fd.get('group_code') || '').trim().toUpperCase(),
                group_name: String(fd.get('group_name') || '').trim(),
                group_type: String(fd.get('group_type') || 'REPORTING'),
                description: String(fd.get('description') || '').trim(),
              }),
            });
            toast('تمت إضافة مجموعة الحسابات بنجاح.', 'success');
            if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم حفظ مجموعة الحسابات ✓');
            close();
            load();
          }, 680));
        }

        container.querySelectorAll('.assign-ag-btn').forEach((btn) => {
          btn.addEventListener('click', () => {
            const grp = acctGroups.find((g) => Number(g.account_group_id) === Number(btn.dataset.id));
            if (!grp) return;
            const selectedSet = new Set((grp.account_ids || []).map(Number));
            const postingRows = rows.filter((a) => a.is_posting !== false);
            openModal(`تعيين الحسابات — ${escapeHtml(grp.group_name)}`, `
              <form>
                <div style="max-height:280px;overflow-y:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:6px;padding:10px;border:1px solid var(--border);border-radius:10px;">
                  ${postingRows.map((a) => `<label style="font-size:12.5px;"><input type="checkbox" name="acc_id" value="${a.account_id}" ${selectedSet.has(Number(a.account_id)) ? 'checked' : ''}> <span class="mono">${escapeHtml(a.account_code)}</span> — ${escapeHtml(a.account_name)}</label>`).join('')}
                </div>
                <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;">
                  <button type="button" class="btn acct-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ التعيين</button>
                </div>
              </form>`, async (form, close) => {
              const aids = [...form.querySelectorAll('input[name="acc_id"]:checked')].map((el) => Number(el.value));
              await apiFetch('/api/groups/accounts/assign', {
                method: 'POST',
                body: JSON.stringify({ account_group_id: Number(grp.account_group_id), account_ids: aids }),
              });
              toast('تم تحديث حسابات المجموعة بنجاح.', 'success');
              close();
              load();
            }, 720);
          });
        });
        return;
      }

      container.innerHTML = `
        ${subTabsHtml}
        <div class="panel section-card">
          <div class="toolbar">
            <div class="toolbar-group">
              <input id="coaSearch" class="input" style="width:240px;" placeholder="بحث بالكود أو اسم الحساب..." value="${escapeHtml(search)}">
              <select id="coaRootFlt" class="select" style="width:185px;">
                <option value="">كل الأصول الخمسة (${rows.length})</option>
                <option value="ASSET" ${rootFilter === 'ASSET' ? 'selected' : ''}>1 — الأصول</option>
                <option value="LIABILITY" ${rootFilter === 'LIABILITY' ? 'selected' : ''}>2 — الخصوم والالتزامات</option>
                <option value="EQUITY" ${rootFilter === 'EQUITY' ? 'selected' : ''}>3 — حقوق الملكية</option>
                <option value="REVENUE" ${rootFilter === 'REVENUE' ? 'selected' : ''}>4 — الإيرادات</option>
                <option value="EXPENSE" ${rootFilter === 'EXPENSE' ? 'selected' : ''}>5 — المصروفات والتكاليف</option>
              </select>
            </div>
            <div class="toolbar-group">
              <button id="toggleCoaViewBtn" type="button" class="btn">${viewMode === 'tree' ? '📋 عرض جدول' : '🌳 عرض شجري'}</button>
              ${item.can_add ? '<button id="impCoaBtn" type="button" class="btn">📤 استيراد Excel</button><button id="addCoaBtn" type="button" class="btn btn-primary">+ حساب جديد</button>' : ''}
            </div>
          </div>
          <div id="coaTreeMount" style="display:${viewMode === 'tree' ? 'block' : 'none'};"></div>
          <div class="table-wrap" style="display:${viewMode === 'table' ? 'block' : 'none'};">
            <table>
              <thead><tr><th>الكود</th><th>المسار الشجري للحساب</th><th>المجموعة</th><th>الطبيعة</th><th>الترحيل</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((r) => `
                  <tr>
                    <td class="mono">${escapeHtml(r.account_code)}</td>
                    <td>${escapeHtml(r.account_path)} ${r.is_system ? '<span class="pill pill-phase" style="font-size:10px;">نظامي</span>' : ''}</td>
                    <td>${escapeHtml(r.root_type_ar)}</td>
                    <td><span class="pill ${r.account_nature === 'DEBIT' ? 'pill-in' : 'pill-transfer'}">${r.account_nature === 'DEBIT' ? 'مدين' : 'دائن'}</span></td>
                    <td><span class="pill ${r.is_posting ? 'pill-ok' : 'pill-phase'}">${r.is_posting ? 'طرفي (ترحيل)' : 'تجميعي (أب)'}</span></td>
                    <td><span class="pill ${r.is_active ? 'pill-ok' : 'pill-out'}">${r.is_active ? 'نشط' : 'موقوف'}</span></td>
                    <td class="action-btns">
                      ${item.can_edit ? `<button class="btn btn-sm edit-coa" data-id="${r.account_id}">تعديل</button>` : ''}
                      ${(item.can_delete && !r.is_system && r.is_leaf) ? `<button class="btn btn-sm btn-danger del-coa" data-id="${r.account_id}">حذف</button>` : ''}
                    </td>
                  </tr>`).join('') || '<tr><td colspan="7" style="text-align:center;color:var(--muted);">لا توجد حسابات مطابقة</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>`;

      container.querySelectorAll('.erp-subtab').forEach((b) => b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); }));
      const sEl = document.getElementById('coaSearch');
      const runS = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; load(); }, 280) : ((v) => { search = v; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(sEl, runS) : sEl.addEventListener('input', (e) => runS(e.target.value));
      document.getElementById('coaRootFlt').addEventListener('change', (e) => { rootFilter = e.target.value; load(); });
      document.getElementById('toggleCoaViewBtn').addEventListener('click', () => { viewMode = viewMode === 'tree' ? 'table' : 'tree'; load(); });
      if (_snap && window.restoreInputFocus) window.restoreInputFocus(_snap);

      const showForm = (existing = null, defaultParentId = null) => {
        const parentOpts = ['<option value="">— حساب جذري —</option>'].concat(
          rows.filter((x) => !existing || x.account_id !== existing.account_id).map((x) =>
            `<option value="${x.account_id}" ${((existing && existing.parent_account_id === x.account_id) || (!existing && defaultParentId === x.account_id)) ? 'selected' : ''}>${escapeHtml(x.account_code)} — ${escapeHtml(x.account_path)}</option>`
          )
        ).join('');
        openModal(existing ? 'تعديل حساب' : 'إضافة حساب جديد', `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>كود الحساب (يُقترح تلقائياً إذا تُرك فارغاً)</label><input name="account_code" class="input mono" value="${escapeHtml(existing ? existing.account_code : '')}" ${existing ? 'disabled' : ''}></div>
              <div class="field"><label>اسم الحساب</label><input name="account_name" class="input" value="${escapeHtml(existing ? existing.account_name : '')}" required></div>
              <div class="field"><label>الحساب الأب</label><select name="parent_account_id" class="select">${parentOpts}</select></div>
              <div class="field"><label>المجموعة الرئيسية</label>
                <select name="root_type" class="select" ${existing ? 'disabled' : ''}>
                  <option value="">تلقائي من الحساب الأب</option>
                  <option value="ASSET" ${existing && existing.root_type === 'ASSET' ? 'selected' : ''}>الأصول</option>
                  <option value="LIABILITY" ${existing && existing.root_type === 'LIABILITY' ? 'selected' : ''}>الخصوم والالتزامات</option>
                  <option value="EQUITY" ${existing && existing.root_type === 'EQUITY' ? 'selected' : ''}>حقوق الملكية</option>
                  <option value="REVENUE" ${existing && existing.root_type === 'REVENUE' ? 'selected' : ''}>الإيرادات</option>
                  <option value="EXPENSE" ${existing && existing.root_type === 'EXPENSE' ? 'selected' : ''}>المصروفات والتكاليف</option>
                </select>
              </div>
            </div>
            <div style="display:flex;gap:16px;flex-wrap:wrap;margin-top:8px;">
              <label><input type="checkbox" name="is_posting" class="perm-check" ${(!existing || existing.is_posting) ? 'checked' : ''}> قابل للترحيل المباشر (طرفي)</label>
              <label><input type="checkbox" name="is_monetary" class="perm-check" ${existing?.is_monetary ? 'checked' : ''}> بند نقدي لإعادة التقييم</label>
              <label><input type="checkbox" name="require_cost_center" class="perm-check" ${(existing && existing.require_cost_center) ? 'checked' : ''}> يتطلب مركز تكلفة</label>
              ${existing ? `<label><input type="checkbox" name="is_active" class="perm-check" ${existing.is_active ? 'checked' : ''}> نشط</label>` : ''}
            </div>
            <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:16px;">
              <button type="button" class="btn acct-m-close">إلغاء</button>
              <button type="submit" class="btn btn-primary">حفظ الحساب</button>
            </div>
          </form>`, async (form, close) => {
          const fd = new FormData(form);
          const payload = {
            account_code: existing ? existing.account_code : (fd.get('account_code') || ''),
            account_name: fd.get('account_name'),
            parent_account_id: fd.get('parent_account_id') ? Number(fd.get('parent_account_id')) : null,
            root_type: existing ? existing.root_type : (fd.get('root_type') || ''),
            is_posting: form.querySelector('[name="is_posting"]').checked,
            is_monetary: form.querySelector('[name="is_monetary"]').checked,
            require_cost_center: form.querySelector('[name="require_cost_center"]').checked,
            is_active: existing ? form.querySelector('[name="is_active"]').checked : true,
          };
          await apiFetch(existing ? `/api/accounting/accounts/${existing.account_id}` : '/api/accounting/accounts', {
            method: existing ? 'PUT' : 'POST',
            body: JSON.stringify(payload),
          });
          toast(existing ? 'تم تعديل الحساب بنجاح' : 'تمت إضافة الحساب بنجاح');
          close();
          load();
        });
      };

      const addBtn = document.getElementById('addCoaBtn');
      if (addBtn) addBtn.addEventListener('click', () => showForm(null));
      const impBtn = document.getElementById('impCoaBtn');
      if (impBtn && window.BulkImportPro) impBtn.addEventListener('click', () => window.BulkImportPro.open({ entity: 'coa', canEdit: !!item.can_edit, onCommitted: () => load() }));
      container.querySelectorAll('.edit-coa').forEach((b) => b.addEventListener('click', () => {
        const rec = rows.find((x) => x.account_id === Number(b.dataset.id));
        if (rec) showForm(rec);
      }));
      container.querySelectorAll('.del-coa').forEach((b) => b.addEventListener('click', async () => {
        const ok = window.openGlassConfirmModal ? await window.openGlassConfirmModal({ title: 'حذف حساب', message: 'هل أنت متأكد من حذف هذا الحساب؟' }) : true;
        if (!ok) return;
        await apiFetch(`/api/accounting/accounts/${b.dataset.id}`, { method: 'DELETE' });
        toast('تم حذف الحساب بنجاح');
        load();
      }));

      if (viewMode === 'tree' && window.TreePro) {
        window.TreePro.render(document.getElementById('coaTreeMount'), {
          items: rows,
          idKey: 'account_id',
          parentKey: 'parent_account_id',
          labelKey: 'account_name',
          codeKey: 'account_code',
          storageKey: 'erp_tree_coa',
          iconFn: (n, hasKids) => {
            if (n.root_type === 'ASSET') return hasKids ? '🏛️' : '💰';
            if (n.root_type === 'LIABILITY') return hasKids ? '📑' : '🧾';
            if (n.root_type === 'EQUITY') return hasKids ? '⚖️' : '🏦';
            if (n.root_type === 'REVENUE') return hasKids ? '📈' : '💵';
            return hasKids ? '📊' : '📉';
          },
          badgeFn: (n) => n.is_posting ? (n.account_nature === 'DEBIT' ? 'طرفي · مدين' : 'طرفي · دائن') : 'حساب أب تجميعي',
          actionsFn: (n) => {
            const acts = [];
            if (n.is_posting && window.ErpDrawer360) {
              acts.push({ label: '🔍 360°', title: 'عرض ملف الحساب والرصيد الحي 360°', onClick: () => window.ErpDrawer360.openAccount(n.account_id, ctx) });
            }
            if (item.can_add) acts.push({ label: '+ فرعي', title: 'إضافة حساب فرعي', onClick: () => showForm(null, n.account_id) });
            if (item.can_edit) acts.push({ label: 'تعديل', onClick: () => showForm(n) });
            if (item.can_delete && !n.is_system && n.is_leaf) {
              acts.push({
                label: 'حذف',
                cls: 'act-danger',
                onClick: async () => {
                  if (window.openGlassConfirmModal && !(await window.openGlassConfirmModal(`هل تريد حذف الحساب (${n.account_code} — ${n.account_name})؟`))) return;
                  try {
                    await apiFetch(`/api/accounting/accounts/${n.account_id}`, { method: 'DELETE' });
                    toast('تم حذف الحساب بنجاح', 'success');
                    load();
                  } catch (err) {
                    toast(arErr(err, 'تعذّر حذف الحساب.'), 'error');
                  }
                },
              });
            }
            return acts;
          },
        });
      }
    }
    load();
  }

  // ==========================================================
  // 2. COST CENTERS (مراكز التكلفة)
  // ==========================================================
  async function renderCostCenters(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let search = '';
    let ccView = 'tree';
    async function load() {
      const [ccRes, brRes] = await Promise.all([
        apiFetch(`/api/accounting/cost-centers?search=${encodeURIComponent(search)}`),
        apiFetch('/api/accounting/branches').catch(() => ({ items: [] })),
      ]);
      const rows = ccRes.items || [];
      const branches = brRes.items || [];
      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar">
            <div class="toolbar-group">
              <input id="ccSearch" class="input" style="width:250px;" placeholder="بحث في مراكز التكلفة..." value="${escapeHtml(search)}">
              <span class="pill pill-transfer">المراكز: ${rows.length}</span>
            </div>
            <div class="toolbar-group">
              <button id="toggleCcViewBtn" type="button" class="btn">${ccView === 'tree' ? '📋 عرض جدول' : '🌳 عرض شجري'}</button>
              ${item.can_add ? '<button id="impCcBtn" type="button" class="btn">📤 استيراد Excel</button><button id="addCcBtn" type="button" class="btn btn-primary">+ مركز تكلفة جديد</button>' : ''}
            </div>
          </div>
          <div id="ccTreeMount" style="display:${ccView === 'tree' ? 'block' : 'none'};"></div>
          <div class="table-wrap" style="display:${ccView === 'table' ? 'block' : 'none'};">
            <table>
              <thead><tr><th>الكود</th><th>المسار الشجري للمركز</th><th>الفرع</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((r) => `
                  <tr>
                    <td class="mono">${escapeHtml(r.center_code)}</td>
                    <td>${escapeHtml(r.center_path)}</td>
                    <td>${escapeHtml(r.branch_name || 'عام')}</td>
                    <td><span class="pill ${r.is_active ? 'pill-ok' : 'pill-out'}">${r.is_active ? 'نشط' : 'موقوف'}</span></td>
                    <td class="action-btns">
                      ${item.can_edit ? `<button class="btn btn-sm edit-cc" data-id="${r.cost_center_id}">تعديل</button>` : ''}
                      ${(item.can_delete && r.is_leaf) ? `<button class="btn btn-sm btn-danger del-cc" data-id="${r.cost_center_id}">حذف</button>` : ''}
                    </td>
                  </tr>`).join('') || '<tr><td colspan="5" style="text-align:center;color:var(--muted);">لا توجد مراكز تكلفة</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>`;

      const showForm = (existing = null) => {
        const pOpts = ['<option value="">— مركز رئيسي —</option>'].concat(
          rows.filter((x) => !existing || x.cost_center_id !== existing.cost_center_id).map((x) =>
            `<option value="${x.cost_center_id}" ${existing && existing.parent_center_id === x.cost_center_id ? 'selected' : ''}>${escapeHtml(x.center_code)} — ${escapeHtml(x.center_path)}</option>`
          )
        ).join('');
        const bOpts = ['<option value="">— عام (كل الفروع) —</option>'].concat(
          branches.map((b) => `<option value="${b.branch_id}" ${existing && existing.branch_id === b.branch_id ? 'selected' : ''}>${escapeHtml(b.branch_name)}</option>`)
        ).join('');
        openModal(existing ? 'تعديل مركز تكلفة' : 'إضافة مركز تكلفة جديد', `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>الكود (اختياري)</label><input name="center_code" class="input mono" value="${escapeHtml(existing ? existing.center_code : '')}"></div>
              <div class="field"><label>اسم المركز</label><input name="center_name" class="input" value="${escapeHtml(existing ? existing.center_name : '')}" required></div>
              <div class="field"><label>المركز الأب</label><select name="parent_center_id" class="select">${pOpts}</select></div>
              <div class="field"><label>الفرع المرتبط</label><select name="branch_id" class="select">${bOpts}</select></div>
            </div>
            ${existing ? `<div class="field"><label><input type="checkbox" name="is_active" class="perm-check" ${existing.is_active ? 'checked' : ''}> نشط</label></div>` : ''}
            <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;">
              <button type="button" class="btn acct-m-close">إلغاء</button>
              <button type="submit" class="btn btn-primary">حفظ</button>
            </div>
          </form>`, async (form, close) => {
          const fd = new FormData(form);
          await apiFetch(existing ? `/api/accounting/cost-centers/${existing.cost_center_id}` : '/api/accounting/cost-centers', {
            method: existing ? 'PUT' : 'POST',
            body: JSON.stringify({
              center_code: fd.get('center_code') || '',
              center_name: fd.get('center_name'),
              parent_center_id: fd.get('parent_center_id') ? Number(fd.get('parent_center_id')) : null,
              branch_id: fd.get('branch_id') ? Number(fd.get('branch_id')) : null,
              is_active: existing ? form.querySelector('[name="is_active"]').checked : true,
            }),
          });
          toast('تم حفظ مركز التكلفة بنجاح');
          close();
          load();
        });
      };

      const addBtn = document.getElementById('addCcBtn');
      if (addBtn) addBtn.addEventListener('click', () => showForm(null));
      const impBtn = document.getElementById('impCcBtn');
      if (impBtn && window.BulkImportPro) impBtn.addEventListener('click', () => window.BulkImportPro.open({ entity: 'cost_centers', canEdit: !!item.can_edit, onCommitted: () => load() }));
      container.querySelectorAll('.edit-cc').forEach((b) => b.addEventListener('click', () => showForm(rows.find((x) => x.cost_center_id === Number(b.dataset.id)))));
      container.querySelectorAll('.del-cc').forEach((b) => b.addEventListener('click', async () => {
        await apiFetch(`/api/accounting/cost-centers/${b.dataset.id}`, { method: 'DELETE' });
        toast('تم حذف مركز التكلفة بنجاح');
        load();
      }));
      const tCcBtn = document.getElementById('toggleCcViewBtn');
      if (tCcBtn) tCcBtn.addEventListener('click', () => { ccView = ccView === 'tree' ? 'table' : 'tree'; load(); });
      if (ccView === 'tree' && window.TreePro) {
        window.TreePro.render(document.getElementById('ccTreeMount'), {
          items: rows,
          idKey: 'cost_center_id',
          parentKey: 'parent_center_id',
          labelKey: 'center_name',
          codeKey: 'center_code',
          storageKey: 'erp_tree_cost_centers',
          iconFn: (n, hasKids) => hasKids ? '🏢' : '🎯',
          badgeFn: (n) => n.is_active ? (n.branch_name || 'عام') : 'موقوف',
          actionsFn: (n) => {
            const acts = [];
            if (item.can_edit) acts.push({ label: 'تعديل', onClick: () => showForm(n) });
            if (item.can_delete && n.is_leaf) {
              acts.push({
                label: 'حذف',
                cls: 'act-danger',
                onClick: async () => {
                  if (window.openGlassConfirmModal && !(await window.openGlassConfirmModal(`هل تريد حذف مركز التكلفة (${n.center_name})؟`))) return;
                  try {
                    await apiFetch(`/api/accounting/cost-centers/${n.cost_center_id}`, { method: 'DELETE' });
                    toast('تم حذف مركز التكلفة بنجاح', 'success');
                    load();
                  } catch (err) {
                    toast(arErr(err, 'تعذّر حذف مركز التكلفة.'), 'error');
                  }
                },
              });
            }
            return acts;
          },
        });
      }
    }
    load();
  }

  // ==========================================================
  // 3. CURRENCIES & EXCHANGE RATES (العملات وأسعار الصرف)
  // ==========================================================
  function _fxSourceLabel(src) {
    const s = String(src || 'MANUAL').toUpperCase();
    if (s === 'QUICK_TICKER') return 'تيكر لحظي';
    if (s === 'INVOICE_INLINE') return 'تحديث من فاتورة';
    if (s === 'OVERRIDE') return 'تجاوز موثق';
    return 'إدخال يدوي';
  }

  async function renderCurrencies(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let tab = 'currencies';
    let disposed = false;

    function openCurrencyModal(existing) {
      const isEdit = Boolean(existing);
      openModal(isEdit ? `تعديل عملة — ${existing.currency_code}` : 'إضافة عملة جديدة', `
        <form>
          <div class="form-grid-2">
            <div class="field"><label>رمز العملة (مثل EUR / AED)</label><input name="currency_code" class="input mono" value="${escapeHtml(existing?.currency_code || '')}" required></div>
            <div class="field"><label>اسم العملة</label><input name="currency_name" class="input" value="${escapeHtml(existing?.currency_name || '')}" required></div>
            <div class="field"><label>الرمز المختصر</label><input name="symbol" class="input" value="${escapeHtml(existing?.symbol || '')}"></div>
            <div class="field"><label>الخانات العشرية</label><input name="decimal_places" type="number" min="0" max="4" value="${existing?.decimal_places ?? 2}" class="input mono"></div>
            <div class="field"><label>الحد الأدنى لسعر الصرف (اختياري)</label><input name="min_rate" type="number" step="0.0001" min="0.0001" class="input mono" value="${existing?.min_rate ?? ''}" placeholder="حارس أمان أدنى"></div>
            <div class="field"><label>الحد الأعلى لسعر الصرف (اختياري)</label><input name="max_rate" type="number" step="0.0001" min="0.0001" class="input mono" value="${existing?.max_rate ?? ''}" placeholder="حارس أمان أعلى"></div>
            <div class="field"><label>أقصى نسبة تغير مسموحة % (اختياري)</label><input name="max_deviation_pct" type="number" step="0.1" min="0.1" max="100" class="input mono" value="${existing?.max_deviation_pct ?? ''}" placeholder="مثلاً 15"></div>
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;">
            <button type="button" class="btn acct-m-close">إلغاء</button>
            <button type="submit" class="btn btn-primary">${isEdit ? 'حفظ التعديلات' : 'حفظ'}</button>
          </div>
        </form>`, async (form, close) => {
        const fd = new FormData(form);
        const payload = {
          currency_code: fd.get('currency_code'),
          currency_name: fd.get('currency_name'),
          symbol: fd.get('symbol') || '',
          decimal_places: Number(fd.get('decimal_places') || 2),
          is_active: existing ? Boolean(existing.is_active) : true,
          min_rate: fd.get('min_rate') ? Number(fd.get('min_rate')) : null,
          max_rate: fd.get('max_rate') ? Number(fd.get('max_rate')) : null,
          max_deviation_pct: fd.get('max_deviation_pct') ? Number(fd.get('max_deviation_pct')) : null,
        };
        if (isEdit) {
          await apiFetch(`/api/accounting/currencies/${existing.currency_id}`, {
            method: 'PUT',
            body: JSON.stringify(payload),
          });
          toast('تم تحديث بيانات العملة وحدود الأمان بنجاح');
        } else {
          await apiFetch('/api/accounting/currencies', {
            method: 'POST',
            body: JSON.stringify(payload),
          });
          toast('تمت إضافة العملة بنجاح');
        }
        close();
        if (window.ERP_FX_TICKER) window.ERP_FX_TICKER.refresh();
        load();
      });
    }

    async function load() {
      if (disposed || !document.body.contains(container)) return;
      const [cRes, rRes] = await Promise.all([
        apiFetch('/api/accounting/currencies'),
        apiFetch('/api/accounting/exchange-rates'),
      ]);
      const curs = cRes.items || [];
      const rates = rRes.items || [];
      const foreignCurs = curs.filter((c) => !c.is_base && c.is_active);

      container.innerHTML = `
        <div class="panel section-card">
          <div class="erp-subtabs" style="margin-bottom:14px;">
            <button type="button" class="erp-subtab tab-btn ${tab === 'currencies' ? 'active' : ''}" data-t="currencies">💱 دليل العملات (${curs.length})</button>
            <button type="button" class="erp-subtab tab-btn ${tab === 'rates' ? 'active' : ''}" data-t="rates">📈 سجل أسعار الصرف اللحظية (${rates.length})</button>
          </div>
          ${tab === 'currencies' ? `
            <div class="toolbar">
              <span class="pill pill-ok">العملة الأساسية الحالية: ${escapeHtml((curs.find((c) => c.is_base) || {}).currency_name || '—')}</span>
              <span class="pill pill-transfer">اختصار التحديث اللحظي: Alt+R</span>
              ${item.can_add ? '<button id="addCurBtn" type="button" class="btn btn-primary">+ إضافة عملة</button>' : ''}
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>الرمز</th><th>اسم العملة</th><th>آخر سعر صرف (وسط / شراء / بيع)</th><th>حدود الأمان (أدنى / أعلى / ±%)</th><th>النوع</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${curs.map((c) => {
                    const boundsTxt = c.is_base
                      ? 'ثابت = 1'
                      : [
                          c.min_rate != null ? `أدنى ${c.min_rate}` : null,
                          c.max_rate != null ? `أعلى ${c.max_rate}` : null,
                          c.max_deviation_pct != null ? `±${c.max_deviation_pct}%` : null,
                        ].filter(Boolean).join(' · ') || 'غير محددة';
                    const rateTxt = c.is_base
                      ? '1 (أساسية)'
                      : `${c.latest_rate ?? 1} <span style="font-size:11.5px;color:var(--muted);">(ش ${c.latest_buy_rate ?? c.latest_rate ?? 1} / ب ${c.latest_sell_rate ?? c.latest_rate ?? 1})</span>`;
                    return `
                    <tr>
                      <td class="mono">${escapeHtml(c.currency_code)} ${escapeHtml(c.symbol || '')}</td>
                      <td>${escapeHtml(c.currency_name)}</td>
                      <td class="mono">${rateTxt}${c.latest_effective_at ? `<div style="font-size:11px;color:var(--muted);">${escapeHtml(c.latest_effective_at)}</div>` : ''}</td>
                      <td class="mono" style="font-size:12px;">${escapeHtml(boundsTxt)}</td>
                      <td><span class="pill ${c.is_base ? 'pill-ok' : 'pill-transfer'}">${c.is_base ? 'العملة الأساسية' : 'عملة أجنبية'}</span></td>
                      <td class="action-btns">
                        ${(!c.is_base && item.can_edit) ? `<button class="btn btn-sm set-base-cur" data-id="${c.currency_id}">تعيين كأساسية</button>` : ''}
                        ${item.can_edit ? `<button class="btn btn-sm edit-cur" data-id="${c.currency_id}">تعديل</button>` : ''}
                      </td>
                    </tr>`;
                  }).join('')}
                </tbody>
              </table>
            </div>` : `
            <div class="toolbar">
              <span class="pill pill-transfer">إجمالي التسعيرات المسجلة (Append-Only): ${rates.length}</span>
              ${item.can_add ? '<button id="addRateBtn" type="button" class="btn btn-primary">+ تسجيل سعر صرف لحظي</button>' : ''}
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>التوقيت الدقيق</th><th>العملة</th><th>سعر الوسط</th><th>شراء / بيع</th><th>المصدر</th><th>ملاحظات</th></tr></thead>
                <tbody>
                  ${rates.map((r) => `
                    <tr>
                      <td class="mono">${escapeHtml(r.effective_at || r.rate_date)}</td>
                      <td>${escapeHtml(r.currency_code)} — ${escapeHtml(r.currency_name)}</td>
                      <td class="mono"><strong>${r.exchange_rate}</strong></td>
                      <td class="mono">${r.buy_rate ?? r.exchange_rate} / ${r.sell_rate ?? r.exchange_rate}</td>
                      <td><span class="pill pill-transfer">${escapeHtml(_fxSourceLabel(r.rate_source))}</span></td>
                      <td>${escapeHtml(r.notes || '—')}</td>
                    </tr>`).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--muted);">لا توجد أسعار صرف مسجلة بعد</td></tr>'}
                </tbody>
              </table>
            </div>`}
        </div>`;

      container.querySelectorAll('.tab-btn').forEach((b) => b.addEventListener('click', () => { tab = b.dataset.t; load(); }));
      const addCur = document.getElementById('addCurBtn');
      if (addCur) addCur.addEventListener('click', () => openCurrencyModal(null));
      container.querySelectorAll('.edit-cur').forEach((b) => b.addEventListener('click', () => {
        const found = curs.find((x) => Number(x.currency_id) === Number(b.dataset.id));
        if (found) openCurrencyModal(found);
      }));
      container.querySelectorAll('.set-base-cur').forEach((b) => b.addEventListener('click', async () => {
        await apiFetch(`/api/accounting/currencies/${b.dataset.id}/set-base`, { method: 'POST' });
        toast('تم تعيين العملة الأساسية بنجاح');
        if (window.ERP_FX_TICKER) window.ERP_FX_TICKER.refresh();
        load();
      }));
      const addRate = document.getElementById('addRateBtn');
      if (addRate) {
        const today = new Date().toISOString().slice(0, 10);
        addRate.addEventListener('click', () => openModal('تسجيل سعر صرف لحظي جديد', `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>العملة</label><select name="currency_id" class="select" required>${foreignCurs.map((c) => `<option value="${c.currency_id}">${escapeHtml(c.currency_code)} — ${escapeHtml(c.currency_name)}</option>`).join('')}</select></div>
              <div class="field"><label>التاريخ</label><input name="rate_date" type="date" class="input mono" value="${today}" required></div>
              <div class="field"><label>سعر الصرف (الوسط)</label><input name="exchange_rate" type="number" step="0.0001" min="0.0001" class="input mono" required></div>
              <div class="field"><label>سعر الشراء (اختياري)</label><input name="buy_rate" type="number" step="0.0001" min="0.0001" class="input mono" placeholder="يطابق الوسط"></div>
              <div class="field"><label>سعر البيع (اختياري)</label><input name="sell_rate" type="number" step="0.0001" min="0.0001" class="input mono" placeholder="يطابق الوسط"></div>
              <div class="field"><label>ملاحظات</label><input name="notes" class="input"></div>
            </div>
            ${item.can_edit ? '<label style="display:flex;align-items:center;gap:6px;font-size:12.5px;margin-top:8px;"><input type="checkbox" name="force_override"> تجاوز حد الأمان وتوثيق التعديل (للمدير المالي)</label>' : ''}
            <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;"><button type="button" class="btn acct-m-close">إلغاء</button><button type="submit" class="btn btn-primary">حفظ السعر</button></div>
          </form>`, async (form, close) => {
          const fd = new FormData(form);
          await apiFetch('/api/accounting/exchange-rates', {
            method: 'POST',
            body: JSON.stringify({
              currency_id: Number(fd.get('currency_id')),
              rate_date: fd.get('rate_date'),
              exchange_rate: Number(fd.get('exchange_rate')),
              buy_rate: fd.get('buy_rate') ? Number(fd.get('buy_rate')) : null,
              sell_rate: fd.get('sell_rate') ? Number(fd.get('sell_rate')) : null,
              notes: fd.get('notes') || '',
              force_override: Boolean(fd.get('force_override')),
            }),
          });
          toast('تم تسجيل سعر الصرف اللحظي بنجاح');
          close();
          if (window.ERP_FX_TICKER) window.ERP_FX_TICKER.refresh();
          load();
        }));
      }
    }
    if (window._acctCurrenciesFxListener) window.removeEventListener('erp:fx-updated', window._acctCurrenciesFxListener);
    const onFxUpd = () => { if (!disposed && document.body.contains(container)) load(); };
    window._acctCurrenciesFxListener = onFxUpd;
    window.addEventListener('erp:fx-updated', onFxUpd);
    load();
  }

  // ==========================================================
  // 4. FISCAL YEARS & PERIODS (السنوات والفترات المحاسبية)
  // ==========================================================
  async function renderFiscalPeriods(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    async function load() {
      const [res, pwRes] = await Promise.all([
        apiFetch('/api/accounting/fiscal-years'),
        apiFetch('/api/accounting/posting-window').catch(() => ({ allowed_backdate_days: null, allowed_future_days: null })),
      ]);
      const years = res.items || [];
      const statusBadge = (p) => {
        const st = String(p.period_status || (p.is_closed ? 'HARD_CLOSE' : 'OPEN')).toUpperCase();
        if (st === 'HARD_CLOSE') return '<span class="pill pill-out">🔒 إغلاق نهائي (HARD)</span>';
        if (st === 'SOFT_CLOSE') return '<span class="pill pill-transfer">🟡 إغلاق مؤقت (SOFT)</span>';
        return '<span class="pill pill-ok">🔓 مفتوحة (OPEN)</span>';
      };
      const periodActions = (p) => {
        if (!item.can_edit) return '—';
        const st = String(p.period_status || (p.is_closed ? 'HARD_CLOSE' : 'OPEN')).toUpperCase();
        if (st === 'HARD_CLOSE') return '<span style="font-size:12px;color:var(--muted);">مقفل نهائياً (قراءة فقط)</span>';
        if (st === 'SOFT_CLOSE') {
          return `
            <button class="btn btn-sm set-per-st" data-id="${p.period_id}" data-st="OPEN">إعادة فتح</button>
            <button class="btn btn-sm btn-danger set-per-st" data-id="${p.period_id}" data-st="HARD_CLOSE">إغلاق نهائي</button>`;
        }
        return `
          <button class="btn btn-sm set-per-st" data-id="${p.period_id}" data-st="SOFT_CLOSE">إغلاق مؤقت</button>
          <button class="btn btn-sm btn-danger set-per-st" data-id="${p.period_id}" data-st="HARD_CLOSE">إغلاق نهائي</button>`;
      };

      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar" style="flex-wrap:wrap;gap:10px;">
            <span class="pill pill-transfer">السنوات المالية المعرّفة: ${years.length}</span>
            <div style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <span style="font-size:12.5px;color:var(--muted);">نافذة الترحيل (COSO):</span>
              <input id="pwBackInp" type="number" min="0" max="3650" class="input mono" style="width:92px;padding:4px 8px;font-size:12px;" value="${pwRes.allowed_backdate_days ?? ''}" placeholder="للخلف (يوم)">
              <input id="pwFutInp" type="number" min="0" max="3650" class="input mono" style="width:92px;padding:4px 8px;font-size:12px;" value="${pwRes.allowed_future_days ?? ''}" placeholder="للأمام (يوم)">
              ${item.can_edit ? '<button id="savePwBtn" type="button" class="btn btn-sm">حفظ النافذة</button>' : ''}
            </div>
            ${item.can_add ? '<button id="addFyBtn" type="button" class="btn btn-primary">+ سنة مالية جديدة (12 شهراً)</button>' : ''}
          </div>
          ${years.map((fy) => `
            <div style="margin-top:16px;padding-top:14px;border-top:1px solid rgba(45,212,191,0.2);">
              <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
                <strong>📅 ${escapeHtml(fy.year_name)} (${escapeHtml(fy.year_code)}) — <span class="mono">${fy.start_date} → ${fy.end_date}</span></strong>
                <span class="pill ${fy.is_closed ? 'pill-out' : 'pill-ok'}">${fy.is_closed ? 'مقفلة' : 'مفتوحة'}</span>
              </div>
              <div class="table-wrap">
                <table>
                  <thead><tr><th>#</th><th>الفترة الشهرية</th><th>من</th><th>إلى</th><th>الحالة (3 مستويات)</th><th>الملاحظة / السبب</th><th>إجراء</th></tr></thead>
                  <tbody>
                    ${(fy.periods || []).map((p) => `
                      <tr>
                        <td class="mono">${p.period_no}</td>
                        <td>${escapeHtml(p.period_name)}</td>
                        <td class="mono">${p.start_date}</td>
                        <td class="mono">${p.end_date}</td>
                        <td>${statusBadge(p)}</td>
                        <td style="font-size:12px;color:var(--muted);">${escapeHtml(p.status_reason || '—')}</td>
                        <td class="action-btns">${periodActions(p)}</td>
                      </tr>`).join('')}
                  </tbody>
                </table>
              </div>
            </div>`).join('') || '<div style="text-align:center;color:var(--muted);padding:24px;">لا توجد سنوات مالية بعد</div>'}
        </div>`;

      const savePwBtn = document.getElementById('savePwBtn');
      if (savePwBtn) {
        savePwBtn.addEventListener('click', async () => {
          const bv = document.getElementById('pwBackInp').value;
          const fv = document.getElementById('pwFutInp').value;
          await apiFetch('/api/accounting/posting-window', {
            method: 'PUT',
            body: JSON.stringify({
              allowed_backdate_days: bv === '' ? null : Number(bv),
              allowed_future_days: fv === '' ? null : Number(fv),
            }),
          });
          toast('تم تحديث نافذة سماح تاريخ الترحيل بنجاح');
          load();
        });
      }

      const addFy = document.getElementById('addFyBtn');
      if (addFy) {
        const nextY = new Date().getFullYear() + 1;
        addFy.addEventListener('click', () => openModal('إنشاء سنة مالية جديدة', `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>كود السنة</label><input name="year_code" class="input mono" value="FY-${nextY}" required></div>
              <div class="field"><label>اسم السنة</label><input name="year_name" class="input" value="السنة المالية ${nextY}" required></div>
              <div class="field"><label>تاريخ البداية</label><input name="start_date" type="date" class="input mono" value="${nextY}-01-01" required></div>
              <div class="field"><label>تاريخ النهاية</label><input name="end_date" type="date" class="input mono" value="${nextY}-12-31" required></div>
            </div>
            <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;"><button type="button" class="btn acct-m-close">إلغاء</button><button type="submit" class="btn btn-primary">توليد السنة و12 فترة</button></div>
          </form>`, async (form, close) => {
          const fd = new FormData(form);
          await apiFetch('/api/accounting/fiscal-years', {
            method: 'POST',
            body: JSON.stringify({ year_code: fd.get('year_code'), year_name: fd.get('year_name'), start_date: fd.get('start_date'), end_date: fd.get('end_date') }),
          });
          toast('تم إنشاء السنة المالية وتوليد الفترات الشهرية بنجاح');
          close();
          load();
        }));
      }

      container.querySelectorAll('.set-per-st').forEach((b) => b.addEventListener('click', async () => {
        const st = b.dataset.st;
        const pid = b.dataset.id;
        const doUpdate = async (reasonTxt) => {
          await apiFetch(`/api/accounting/fiscal-periods/${pid}`, {
            method: 'PUT',
            body: JSON.stringify({ period_status: st, reason: reasonTxt || '' }),
          });
          toast('تم تحديث حالة الفترة المحاسبية وتوثيقها في سجل التدقيق');
          load();
        };
        if (st === 'HARD_CLOSE' && window.GlassModalPro) {
          window.GlassModalPro.askConfirm({
            title: 'تأكيد الإغلاق النهائي للفترة (HARD_CLOSE)',
            messageHtml: 'الإغلاق النهائي <strong>غير قابل للتراجع</strong> ويمنع أي ترحيل مالي أو مخزني في هذه الفترة نهائياً. هل أنت متأكد؟',
            tone: 'danger',
            onConfirm: () => doUpdate('إغلاق نهائي معتمد'),
          });
        } else {
          await doUpdate(st === 'SOFT_CLOSE' ? 'إغلاق مؤقت للمراجعة' : 'إعادة فتح');
        }
      }));
    }
    load();
  }

  // ==========================================================
  // 5. BRANCHES & STORE MAPPING (الفروع والربط بالمخازن)
  // ==========================================================
  async function renderBranches(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    async function load() {
      const [bRes, sRes] = await Promise.all([
        apiFetch('/api/accounting/branches'),
        apiFetch('/api/master/stores').catch(() => ({ items: [] })),
      ]);
      const branches = bRes.items || [];
      const stores = sRes.items || [];
      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar">
            <span class="pill pill-transfer">الفروع المعرّفة: ${branches.length}</span>
            ${item.can_add ? '<button id="addBrBtn" type="button" class="btn btn-primary">+ إضافة فرع جديد</button>' : ''}
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>الكود</th><th>اسم الفرع</th><th>المخازن المرتبطة</th><th>النوع</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${branches.map((b) => `
                  <tr>
                    <td class="mono">${escapeHtml(b.branch_code)}</td>
                    <td>${escapeHtml(b.branch_name)}</td>
                    <td><span class="pill pill-phase">${b.stores_count ?? (b.store_ids ? b.store_ids.length : 0)} مخزن</span></td>
                    <td>${b.is_main ? '<span class="pill pill-ok">رئيسي</span>' : 'فرعي'}</td>
                    <td><span class="pill ${b.is_active ? 'pill-ok' : 'pill-out'}">${b.is_active ? 'نشط' : 'موقوف'}</span></td>
                    <td>${item.can_edit ? `<button class="btn btn-sm edit-br" data-id="${b.branch_id}">تعديل وربط المخازن</button>` : '—'}</td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </div>`;

      const showForm = (existing = null) => {
        const linked = new Set((existing && existing.store_ids) || []);
        openModal(existing ? 'تعديل فرع وربط المخازن' : 'إضافة فرع جديد', `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>كود الفرع</label><input name="branch_code" class="input mono" value="${escapeHtml(existing ? existing.branch_code : '')}"></div>
              <div class="field"><label>اسم الفرع</label><input name="branch_name" class="input" value="${escapeHtml(existing ? existing.branch_name : '')}" required></div>
              <div class="field"><label>العنوان</label><input name="address" class="input" value="${escapeHtml(existing ? existing.address : '')}"></div>
              <div class="field"><label>الهاتف</label><input name="phone" class="input" value="${escapeHtml(existing ? existing.phone : '')}"></div>
            </div>
            <div class="field" style="margin-top:8px;">
              <label>المخازن التابعة لهذا الفرع:</label>
              <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:6px;max-height:170px;overflow-y:auto;padding:8px;border:1px solid rgba(45,212,191,0.2);border-radius:10px;">
                ${stores.map((st) => `<label style="font-size:12px;"><input type="checkbox" name="store_id" value="${st.store_id}" ${linked.has(st.store_id) ? 'checked' : ''}> ${escapeHtml(st.store_name)}</label>`).join('')}
              </div>
            </div>
            <div style="display:flex;gap:14px;margin-top:8px;">
              <label><input type="checkbox" name="is_main" class="perm-check" ${(existing && existing.is_main) ? 'checked' : ''}> الفرع الرئيسي</label>
              ${existing ? `<label><input type="checkbox" name="is_active" class="perm-check" ${existing.is_active ? 'checked' : ''}> نشط</label>` : ''}
            </div>
            <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;"><button type="button" class="btn acct-m-close">إلغاء</button><button type="submit" class="btn btn-primary">حفظ الفرع</button></div>
          </form>`, async (form, close) => {
          const fd = new FormData(form);
          const sids = [...form.querySelectorAll('input[name="store_id"]:checked')].map((el) => Number(el.value));
          await apiFetch(existing ? `/api/accounting/branches/${existing.branch_id}` : '/api/accounting/branches', {
            method: existing ? 'PUT' : 'POST',
            body: JSON.stringify({
              branch_code: fd.get('branch_code') || '',
              branch_name: fd.get('branch_name'),
              address: fd.get('address') || '',
              phone: fd.get('phone') || '',
              is_main: form.querySelector('[name="is_main"]').checked,
              is_active: existing ? form.querySelector('[name="is_active"]').checked : true,
              store_ids: sids,
            }),
          });
          toast('تم حفظ الفرع بنجاح');
          close();
          load();
        });
      };

      const addBr = document.getElementById('addBrBtn');
      if (addBr) addBr.addEventListener('click', () => showForm(null));
      container.querySelectorAll('.edit-br').forEach((b) => b.addEventListener('click', () => showForm(branches.find((x) => x.branch_id === Number(b.dataset.id)))));
    }
    load();
  }

  const HANDLERS = {
    ChartOfAccounts: renderChartOfAccounts,
    CostCenters: renderCostCenters,
    Currencies: renderCurrencies,
    FiscalPeriods: renderFiscalPeriods,
    Branches: renderBranches,
  };

  window.AccountingUI = {
    canHandle: (screenName) => Boolean(HANDLERS[screenName]),
    render: (item, container, ctx) => {
      const fn = HANDLERS[item.screen_name];
      if (fn) return fn(item, container, ctx);
    },
  };

  // ==========================================================
  // 8. TOPBAR LIVE FX TICKER & 3-SECOND QUICK UPDATE (Alt+R)
  // ==========================================================
  (function initLiveFxTicker() {
    const btn = document.getElementById('fxLiveTickerBtn');
    const txt = document.getElementById('fxLiveTickerText');
    const pop = document.getElementById('fxQuickPop');
    if (!btn || !pop) return;

    let cachedTicker = null;
    let isOpen = false;

    function esc(s) {
      return String(s ?? '').replace(/[&<>"']/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
    }

    async function apiCall(url, opts) {
      if (typeof window.apiFetch === 'function') return window.apiFetch(url, opts);
      const res = await fetch(url, {
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', ...(opts?.headers || {}) },
        ...opts,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'تعذر تنفيذ طلب سعر الصرف.');
      return data;
    }

    function updatePillLabel(data) {
      if (!txt || !data || !Array.isArray(data.rates) || !data.rates.length) return;
      const primary = data.rates.find((r) => r.currency_code === 'USD') || data.rates[0];
      const val = Number(primary.latest_rate || 0);
      txt.textContent = `${primary.currency_code} ${val ? val.toLocaleString('en-US', { maximumFractionDigits: 2 }) : '—'}`;
    }

    function renderPop(errMsg) {
      const rates = (cachedTicker && cachedTicker.rates) || [];
      const baseName = cachedTicker?.base_currency?.currency_code || 'الأساسية';
      const opts = rates.map((c) => `<option value="${c.currency_id}">${esc(c.currency_code)} — ${esc(c.currency_name)} (${c.latest_rate})</option>`).join('');
      pop.innerHTML = `
        <div class="fx-pop-head">
          <span class="fx-pop-title">💱 تحديث سعر الصرف اللحظي</span>
          <span class="fx-pop-kbd">Alt+R</span>
        </div>
        <div class="fx-rate-strip">
          ${rates.map((c) => `
            <div class="fx-rate-row">
              <div><strong>${esc(c.currency_code)}</strong> <span style="opacity:.75;">/ ${esc(baseName)}</span></div>
              <div style="text-align:end;">
                <strong class="mono">${Number(c.latest_rate || 0).toLocaleString('en-US', { maximumFractionDigits: 4 })}</strong>
                <div class="fx-rate-ts">${esc((c.latest_effective_at || '').slice(11, 16) || '—')}</div>
              </div>
            </div>`).join('') || '<div style="font-size:12.5px;color:var(--muted);">لا توجد عملات أجنبية نشطة</div>'}
        </div>
        ${rates.length ? `
          <form id="fxQuickForm">
            <div class="field" style="margin-bottom:8px;">
              <label style="font-size:12px;">العملة</label>
              <select name="currency_id" class="select" required>${opts}</select>
            </div>
            <div class="form-grid-2" style="gap:8px;margin-bottom:8px;">
              <div class="field"><label style="font-size:12px;">السعر الجديد (وسط)</label><input name="exchange_rate" type="number" step="0.0001" min="0.0001" class="input mono" required placeholder="السعر اللحظي"></div>
              <div class="field"><label style="font-size:12px;">ملاحظة (اختياري)</label><input name="notes" class="input" placeholder="تحديث سوق"></div>
            </div>
            <div class="form-grid-2" style="gap:8px;margin-bottom:8px;">
              <div class="field"><label style="font-size:11.5px;">سعر الشراء (اختياري)</label><input name="buy_rate" type="number" step="0.0001" min="0.0001" class="input mono" placeholder="تلقائي"></div>
              <div class="field"><label style="font-size:11.5px;">سعر البيع (اختياري)</label><input name="sell_rate" type="number" step="0.0001" min="0.0001" class="input mono" placeholder="تلقائي"></div>
            </div>
            ${errMsg ? `
              <div class="fx-guard-warn">
                <div>⚠️ ${esc(errMsg)}</div>
                <label style="display:flex;align-items:center;gap:6px;margin-top:6px;font-weight:600;">
                  <input type="checkbox" name="force_override"> تجاوز حد الأمان وتوثيق التعديل (بصلاحية التعديل)
                </label>
              </div>` : ''}
            <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:10px;">
              <button type="button" id="fxQuickCloseBtn" class="btn btn-sm">إغلاق</button>
              <button type="submit" class="btn btn-sm btn-primary">تحديث السعر فوراً</button>
            </div>
          </form>` : ''}
      `;
      const closeBtn = document.getElementById('fxQuickCloseBtn');
      if (closeBtn) closeBtn.addEventListener('click', () => setOpen(false));
      const form = document.getElementById('fxQuickForm');
      if (form) {
        form.addEventListener('submit', async (ev) => {
          ev.preventDefault();
          const fd = new FormData(form);
          try {
            const res = await apiCall('/api/accounting/fx-quick-update', {
              method: 'POST',
              body: JSON.stringify({
                currency_id: Number(fd.get('currency_id')),
                exchange_rate: Number(fd.get('exchange_rate')),
                buy_rate: fd.get('buy_rate') ? Number(fd.get('buy_rate')) : null,
                sell_rate: fd.get('sell_rate') ? Number(fd.get('sell_rate')) : null,
                notes: fd.get('notes') || 'تحديث صرف لحظي',
                rate_source: 'QUICK_TICKER',
                force_override: Boolean(fd.get('force_override')),
              }),
            });
            cachedTicker = res.ticker || cachedTicker;
            updatePillLabel(cachedTicker);
            toast(`تم تحديث سعر الصرف اللحظي (${res.item?.currency_code || ''} = ${res.item?.exchange_rate || ''}) بنجاح`);
            window.dispatchEvent(new CustomEvent('erp:fx-updated', { detail: res }));
            setOpen(false);
          } catch (err) {
            renderPop(err.message || 'تعذر تحديث سعر الصرف.');
          }
        });
      }
    }

    async function refresh() {
      try {
        cachedTicker = await apiCall('/api/accounting/fx-live-ticker');
        updatePillLabel(cachedTicker);
        if (isOpen) renderPop('');
      } catch (_e) {
        // Silent if unauthenticated or no Currencies view permission
      }
    }

    function setOpen(next) {
      isOpen = Boolean(next);
      pop.classList.toggle('open', isOpen);
      if (isOpen) {
        renderPop('');
        refresh();
        setTimeout(() => {
          const inp = pop.querySelector('input[name="exchange_rate"]');
          if (inp) inp.focus();
        }, 40);
      }
    }

    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      setOpen(!isOpen);
    });
    document.addEventListener('click', (e) => {
      if (isOpen && !pop.contains(e.target) && e.target !== btn && !btn.contains(e.target)) setOpen(false);
    });
    document.addEventListener('keydown', (e) => {
      if (e.altKey && (e.key === 'r' || e.key === 'R' || e.code === 'KeyR')) {
        e.preventDefault();
        setOpen(!isOpen);
      } else if (e.key === 'Escape' && isOpen) {
        setOpen(false);
      }
    });

    window.ERP_FX_TICKER = { refresh, open: () => setOpen(true), close: () => setOpen(false), getCached: () => cachedTicker };
    setTimeout(refresh, 900);
  })();

})();
