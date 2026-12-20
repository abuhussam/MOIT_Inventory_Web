/**
 * ERP Phase 4 — Sovereign Luminous Glass Suppliers, Purchase Invoices, Landed Cost & WAC UI (v13.3)
 * Screens: Suppliers, PurchaseInvoices
 * Zero native dialogs, full RTL, RBAC-gated, live Landed Cost & WAC preview.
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

  function openModal(title, bodyHtml, onSubmit, widthPx = 780) {
    return window.GlassModalPro.open({ title, bodyHtml, onSubmit, widthPx, errorFallback: 'تعذّر حفظ البيانات.' });
  }

  // ==========================================================
  // 1. SUPPLIERS DIRECTORY & SUPPLIER GROUPS (دليل ومجموعات الموردين — v17.1)
  // ==========================================================
  async function renderSuppliers(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeSubTab = 'list';
    let search = '';
    let groupFilter = '';
    let listPage = 1;
    let listSize = window.PagerPro?.getSavedSize('erp_pager_suppliers', 20) || 20;
    let listRevision = 0;
    let cachedGroups = [];
    let cachedAccounts = [];

    async function fetchGroupsAndAccounts() {
      const [gRes, aRes] = await Promise.all([
        apiFetch('/api/groups/suppliers').catch(() => ({ items: [] })),
        apiFetch('/api/accounting/accounts?include_inactive=false').catch(() => ({ items: [] })),
      ]);
      cachedGroups = gRes.items || [];
      cachedAccounts = (aRes.items || aRes || []).filter((a) => a.allow_posting !== false);
    }

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'supSearch');
      const revision = ++listRevision;
      await fetchGroupsAndAccounts();
      if (revision !== listRevision) return;
      const accMap = new Map(cachedAccounts.map((a) => [Number(a.account_id), a]));
      if (currentSearch && !currentSearch()) return;
      const _snap = window.captureInputFocus ? window.captureInputFocus() : null;

      const subTabsHtml = `
        <div class="erp-subtabs" role="tablist">
          <button type="button" class="erp-subtab ${activeSubTab === 'list' ? 'active' : ''}" data-subtab="list">🚚 دليل الموردين</button>
          <button type="button" class="erp-subtab ${activeSubTab === 'groups' ? 'active' : ''}" data-subtab="groups">🗂️ مجموعات الموردين (${cachedGroups.length})</button>
        </div>`;

      if (activeSubTab === 'groups') {
        container.innerHTML = `
          ${subTabsHtml}
          <div class="panel section-card">
            <div class="toolbar">
              <div class="toolbar-group">
                <span style="font-weight:700;color:var(--text);">مجموعات الموردين وقواعد الترحيل المحاسبي الافتراضية</span>
              </div>
              <div class="toolbar-group">
                ${item.can_add ? '<button id="addSupGroupBtn" type="button" class="btn btn-primary">+ مجموعة موردين جديدة</button>' : ''}
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>الكود</th><th>اسم المجموعة</th><th>حساب الذمم الافتراضي (AP)</th><th>شروط السداد (يوم)</th><th>الحالة</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${cachedGroups.map((g) => {
                    const acc = accMap.get(Number(g.parent_payable_account_id));
                    const accLabel = acc ? `${acc.account_code} — ${acc.account_name}` : (g.parent_payable_account_id ? `#${g.parent_payable_account_id}` : '2101 (افتراضي النظام)');
                    return `
                      <tr>
                        <td class="mono" style="font-weight:700;">${escapeHtml(g.group_code)}</td>
                        <td style="font-weight:700;">${escapeHtml(g.group_name)}</td>
                        <td class="mono">${escapeHtml(accLabel)}</td>
                        <td class="mono">${Number(g.payment_terms_days ?? 30)} يوم</td>
                        <td><span class="pill ${g.is_active !== false ? 'pill-ok' : 'pill-out'}">${g.is_active !== false ? 'نشطة' : 'موقوفة'}</span></td>
                        <td>${item.can_edit ? `<button type="button" class="btn btn-sm edit-sup-grp-btn" data-id="${g.group_id}">✏️ تعديل</button>` : '—'}</td>
                      </tr>`;
                  }).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:20px;">لا توجد مجموعات موردين مسجلة.</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>`;

        container.querySelectorAll('.erp-subtab').forEach((b) => {
          b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); });
        });

        container.querySelectorAll('.edit-sup-grp-btn').forEach((btn) => {
          btn.addEventListener('click', () => {
            const g = cachedGroups.find((x) => Number(x.group_id) === Number(btn.dataset.id));
            if (!g) return;
            const accOpts = cachedAccounts.map((a) => `<option value="${a.account_id}" ${Number(a.account_id) === Number(g.parent_payable_account_id) ? 'selected' : ''}>${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`).join('');
            openModal(`تعديل مجموعة الموردين — ${g.group_code}`, `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>كود المجموعة</label><input name="group_code" class="input mono" required value="${escapeHtml(g.group_code)}"></div>
                  <div class="field"><label>اسم المجموعة</label><input name="group_name" class="input" required value="${escapeHtml(g.group_name)}"></div>
                  <div class="field"><label>حساب الذمم الافتراضي (AP)</label><select name="parent_payable_account_id" class="input"><option value="">— حساب ذمم الموردين الافتراضي (2101) —</option>${accOpts}</select></div>
                  <div class="field"><label>شروط السداد (بالأيام)</label><input name="payment_terms_days" type="number" min="0" max="3650" class="input mono" value="${Number(g.payment_terms_days ?? 30)}"></div>
                  <div class="field"><label>الحالة</label><select name="is_active" class="input"><option value="1" ${g.is_active !== false ? 'selected' : ''}>نشطة</option><option value="0" ${g.is_active === false ? 'selected' : ''}>موقوفة</option></select></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn pur-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ التعديلات</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              await apiFetch(`/api/groups/suppliers/${g.group_id}`, {
                method: 'PUT',
                body: JSON.stringify({
                  group_code: fd.get('group_code'),
                  group_name: fd.get('group_name'),
                  parent_payable_account_id: fd.get('parent_payable_account_id') ? Number(fd.get('parent_payable_account_id')) : null,
                  payment_terms_days: (fd.get('payment_terms_days') !== '' && fd.get('payment_terms_days') !== null ? Number(fd.get('payment_terms_days')) : 30),
                  is_active: fd.get('is_active') === '1',
                }),
              });
              close();
              if (window.showToast) window.showToast('تم تحديث مجموعة الموردين بنجاح', 'success');
              await load();
            });
          });
        });

        const addGrpBtn = document.getElementById('addSupGroupBtn');
        if (addGrpBtn) {
          addGrpBtn.addEventListener('click', () => {
            const accOpts = cachedAccounts.map((a) => `<option value="${a.account_id}" ${a.account_code === '2101' ? 'selected' : ''}>${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`).join('');
            openModal('إضافة مجموعة موردين جديدة', `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>كود المجموعة (مثل SUP-VIP)</label><input name="group_code" class="input mono" required placeholder="SUP-VIP"></div>
                  <div class="field"><label>اسم المجموعة</label><input name="group_name" class="input" required placeholder="موردون استراتيجيون"></div>
                  <div class="field"><label>حساب الذمم الافتراضي (يورث تلقائياً للموردين)</label><select name="parent_payable_account_id" class="input"><option value="">— حساب ذمم الموردين الافتراضي (2101) —</option>${accOpts}</select></div>
                  <div class="field"><label>شروط السداد الافتراضية (بالأيام)</label><input name="payment_terms_days" type="number" min="0" max="365" class="input mono" value="30"></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn pur-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ المجموعة</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              const payload = {
                group_code: String(fd.get('group_code') || '').trim().toUpperCase(),
                group_name: String(fd.get('group_name') || '').trim(),
                parent_payable_account_id: fd.get('parent_payable_account_id') ? Number(fd.get('parent_payable_account_id')) : null,
                payment_terms_days: (fd.get('payment_terms_days') !== '' && fd.get('payment_terms_days') !== null ? Number(fd.get('payment_terms_days')) : 30),
              };
              await apiFetch('/api/groups/suppliers', { method: 'POST', body: JSON.stringify(payload) });
              toast('تمت إضافة مجموعة الموردين بنجاح.', 'success');
              if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم حفظ مجموعة الموردين ✓');
              close();
              load();
            }, 640);
          });
        }
        return;
      }

      const qs = new URLSearchParams({ include_inactive: 'true', search });
      if (groupFilter) qs.set('group_id', groupFilter);
      const data = await apiFetch(`/api/purchasing/suppliers?${qs.toString()}`);
      if (revision !== listRevision) return;
      const allRows = data.items || [];
      const listPages = Math.max(1, Math.ceil(allRows.length / listSize));
      listPage = Math.min(listPage, listPages);
      const rows = window.PagerPro ? allRows.slice((listPage - 1) * listSize, listPage * listSize) : allRows;

      container.innerHTML = `
        ${subTabsHtml}
        <div class="panel section-card">
          <div class="toolbar">
            <div class="toolbar-group" style="display:flex;gap:8px;flex-wrap:wrap;">
              <input id="supSearch" class="input" style="width:220px;" placeholder="بحث بالكود أو اسم المورد أو الهاتف..." value="${escapeHtml(search)}">
              <select id="supGroupFilter" class="input" style="width:200px;">
                <option value="">جميع مجموعات الموردين</option>
                ${cachedGroups.map((g) => `<option value="${g.group_id}" ${String(groupFilter) === String(g.group_id) ? 'selected' : ''}>${escapeHtml(g.group_name)} (${escapeHtml(g.group_code)})</option>`).join('')}
              </select>
            </div>
            <div class="toolbar-group">
              ${item.can_add ? '<button id="addSupBtn" type="button" class="btn btn-primary">+ مورد جديد</button>' : ''}
            </div>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>الكود</th><th>اسم المورد</th><th>المجموعة</th><th>الهاتف</th><th>الرقم الضريبي</th><th>الحساب المحاسبي</th><th>الرصيد المستحق (أساسي)</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((s) => `
                  <tr>
                    <td class="mono">${escapeHtml(s.supplier_code)}</td>
                    <td style="font-weight:700;">${escapeHtml(s.supplier_name)}</td>
                    <td>${s.supplier_group_name ? `<span class="pill" style="background:rgba(56,189,248,0.14);color:var(--primary);">${escapeHtml(s.supplier_group_name)}</span>` : '<span style="color:var(--muted);">—</span>'}</td>
                    <td class="mono">${escapeHtml(s.phone || '—')}</td>
                    <td class="mono">${escapeHtml(s.tax_no || '—')}</td>
                    <td class="mono">${escapeHtml(s.account_code)} — ${escapeHtml(s.account_name)}</td>
                    <td class="mono" style="font-weight:700;color:var(--amber);">${fmtNum(s.payable_balance_base)}</td>
                    <td><span class="pill ${s.is_active ? 'pill-ok' : 'pill-out'}">${s.is_active ? 'نشط' : 'موقوف'}</span></td>
                    <td class="action-btns">
                      <button type="button" class="btn btn-sm sup-360-btn" data-id="${s.supplier_id}" title="ملف المورد 360°">🔍 360°</button>
                      ${item.can_edit ? `<button type="button" class="btn btn-sm edit-sup-btn" data-id="${s.supplier_id}">تعديل</button>` : ''}
                    </td>
                  </tr>`).join('') || '<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:20px;">لا يوجد موردون مسجلون.</td></tr>'}
              </tbody>
            </table>
          </div>
          <div id="supPagerMount" style="margin-top:12px;"></div>
        </div>`;

      container.querySelectorAll('.erp-subtab').forEach((b) => {
        b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); });
      });

      container.querySelectorAll('.sup-360-btn').forEach((b) => {
        b.addEventListener('click', () => {
          const sup = rows.find((x) => x.supplier_id === Number(b.dataset.id));
          if (sup && window.ErpDrawer360) window.ErpDrawer360.openSupplier(sup, ctx);
        });
      });
      if (window.PagerPro) {
        window.PagerPro.render(document.getElementById('supPagerMount'), {
          page: listPage, pageSize: listSize, totalPages: listPages, totalCount: allRows.length,
          storageKey: 'erp_pager_suppliers', onChange: (p, size) => { listPage = p; listSize = size; load(); },
        });
      }

      const sEl = document.getElementById('supSearch');
      const runS = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; listPage = 1; load(); }, 280) : ((v) => { search = v; listPage = 1; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(sEl, runS) : sEl.addEventListener('input', (e) => runS(e.target.value));
      const gEl = document.getElementById('supGroupFilter');
      if (gEl) gEl.addEventListener('change', (e) => { groupFilter = e.target.value; listPage = 1; load(); });
      if (_snap && window.restoreInputFocus) window.restoreInputFocus(_snap);

      const showForm = (existing = null) => {
        const grpOpts = cachedGroups.map((g) => `<option value="${g.group_id}" ${existing && Number(existing.supplier_group_id) === Number(g.group_id) ? 'selected' : ''}>${escapeHtml(g.group_name)} (${escapeHtml(g.group_code)}) — ${Number(g.payment_terms_days ?? 30)} يوم</option>`).join('');
        openModal(existing ? 'تعديل بيانات المورد' : 'إضافة مورد جديد', `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>كود المورد (تلقائي إذا تُرك فارغاً)</label><input name="supplier_code" class="input mono" value="${escapeHtml(existing ? existing.supplier_code : '')}" ${existing ? 'disabled' : ''}></div>
              <div class="field"><label>اسم المورد</label><input name="supplier_name" class="input" value="${escapeHtml(existing ? existing.supplier_name : '')}" required></div>
              <div class="field"><label>مجموعة الموردين (توريث حساب الذمم تلقائياً)</label><select name="supplier_group_id" class="input"><option value="">— بدون مجموعة (حساب 2101 الافتراضي) —</option>${grpOpts}</select></div>
              <div class="field"><label>رقم الهاتف</label><input name="phone" type="tel" maxlength="60" autocomplete="tel" class="input mono" value="${escapeHtml(existing ? existing.phone : '')}"></div>
              <div class="field"><label>البريد الإلكتروني</label><input name="email" type="email" maxlength="120" autocomplete="email" class="input" value="${escapeHtml(existing ? existing.email : '')}"></div>
              <div class="field"><label>الرقم الضريبي</label><input name="tax_no" class="input mono" value="${escapeHtml(existing ? existing.tax_no : '')}"></div>
              <div class="field" style="grid-column:1/-1;"><label>العنوان</label><input name="address" class="input" value="${escapeHtml(existing ? existing.address : '')}"></div>
            </div>
            ${existing ? `<div class="field" style="margin-top:8px;"><label><input type="checkbox" name="is_active" ${existing.is_active ? 'checked' : ''}> المورد نشط</label></div>` : ''}
            <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
              <button type="button" class="btn pur-m-close">إلغاء</button>
              <button type="submit" class="btn btn-primary">حفظ المورد</button>
            </div>
          </form>`, async (form, close) => {
          const fd = new FormData(form);
          const payload = {
            supplier_code: String(fd.get('supplier_code') || '').trim() || null,
            supplier_name: String(fd.get('supplier_name') || '').trim(),
            supplier_group_id: fd.get('supplier_group_id') ? Number(fd.get('supplier_group_id')) : null,
            phone: String(form.elements.namedItem('phone').value || '').trim(),
            email: String(form.elements.namedItem('email').value || '').trim(),
            tax_no: String(fd.get('tax_no') || '').trim(),
            address: String(fd.get('address') || '').trim(),
            is_active: existing ? Boolean(fd.get('is_active')) : true,
          };
          if (existing) {
            const changes = {};
            for (const [key, value] of Object.entries(payload)) {
              if (key === 'supplier_code') continue;
              const old = existing[key];
              if (key === 'supplier_group_id') {
                if (Number(old || 0) !== Number(value || 0)) changes[key] = value;
              } else if (key === 'is_active' ? Boolean(old) !== value : String(old ?? '').trim() !== value) {
                changes[key] = value;
              }
            }
            const saved = await apiFetch(`/api/purchasing/suppliers/${existing.supplier_id}`, { method: 'PUT', body: JSON.stringify(changes) });
            if (!saved.item || Number(saved.item.supplier_id) !== Number(existing.supplier_id) ||
                ['phone','email'].some(key => Object.hasOwn(changes,key) && String(saved.item[key] ?? '') !== changes[key])) {
              throw new Error('لم تتطابق بيانات المورد المحفوظة مع المدخلات؛ بقي النموذج مفتوحاً للمراجعة.');
            }
            toast('تم تحديث بيانات المورد.', 'success');
            if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم تحديث المورد ✓');
          } else {
            await apiFetch('/api/purchasing/suppliers', { method: 'POST', body: JSON.stringify(payload) });
            toast('تمت إضافة المورد بنجاح.', 'success');
          }
          close();
          load();
        }, 680);
      };

      const addBtn = document.getElementById('addSupBtn');
      if (addBtn) addBtn.addEventListener('click', () => showForm(null));
      container.querySelectorAll('.edit-sup-btn').forEach((b) => b.addEventListener('click', () => showForm(rows.find((x) => x.supplier_id === Number(b.dataset.id)))));
    }

    await load();
  }

  // ==========================================================
  // 2. PURCHASE INVOICES & WAC (فواتير المشتريات وتكاليف التوريد)
  // ==========================================================
  async function renderPurchaseInvoices(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeTab = 'invoices';
    let search = '';
    let statusFilter = '';
    let page = 1;
    let pageSize = window.PagerPro?.getSavedSize('erp_pager_pi', 20) || 20;

    async function openInvoiceDetailModal(invoiceId) {
      const inv = await apiFetch(`/api/purchasing/invoices/${invoiceId}`);
      const body = `
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:14px;padding:12px;border-radius:12px;background:rgba(45,212,191,0.06);border:1px solid rgba(45,212,191,0.2);">
          <div><small style="color:var(--muted);">رقم الفاتورة</small><div class="mono" style="font-weight:700;">${escapeHtml(inv.invoice_no)}</div></div>
          <div><small style="color:var(--muted);">رقم فاتورة المورد</small><div class="mono" id="piDetailSupplierRef">${escapeHtml(inv.supplier_invoice_no || "—")}</div></div>
          <div><small style="color:var(--muted);">المورد</small><div>${escapeHtml(inv.supplier_name)}</div></div>
          <div><small style="color:var(--muted);">التاريخ</small><div class="mono">${escapeHtml(inv.invoice_date)}</div></div>
          <div><small style="color:var(--muted);">المخزن المستلم</small><div>${escapeHtml(inv.store_name)}</div></div>
          <div><small style="color:var(--muted);">طريقة السداد</small><div>${escapeHtml(inv.payment_type_ar)}</div></div>
          <div><small style="color:var(--muted);">الحالة</small><div><span class="pill ${inv.status === 'POSTED' ? 'pill-ok' : 'pill-out'}">${escapeHtml(inv.status_ar)}</span></div></div>
        </div>
        <div class="table-wrap" style="margin-bottom:14px;">
          <table>
            <thead><tr><th>#</th><th>الصنف</th><th>الوحدة</th><th>الكمية</th><th>سعر الوحدة</th><th>الصافي (أساسي)</th><th>نصيب التوريد</th><th>التكلفة الفعلية للوحدة (WAC)</th></tr></thead>
            <tbody>
              ${(inv.lines || []).map((ln) => `
                <tr>
                  <td class="mono">${ln.line_no}</td>
                  <td>${escapeHtml(ln.item_code)} — ${escapeHtml(ln.item_name)}</td>
                  <td>${escapeHtml(ln.unit_name)}</td>
                  <td class="mono">${fmtNum(ln.quantity, 2)}</td>
                  <td class="mono">${fmtNum(ln.unit_price_foreign, 2)}</td>
                  <td class="mono">${fmtNum(ln.line_total_base, 2)}</td>
                  <td class="mono" style="color:var(--amber);">${fmtNum(ln.allocated_landed_cost_base, 2)}</td>
                  <td class="mono" style="font-weight:700;color:var(--emerald);">${fmtNum(ln.effective_unit_cost_base, 4)}</td>
                </tr>`).join('')}
            </tbody>
          </table>
        </div>
        ${(inv.landed_costs && inv.landed_costs.length) ? `
          <div style="margin-bottom:14px;padding:10px 12px;border-radius:10px;background:rgba(245,158,11,0.08);border:1px solid rgba(245,158,11,0.25);">
            <strong style="color:#FCD34D;">تكاليف التوريد الموزّعة على المخزون (${fmtNum(inv.landed_cost_base)}):</strong>
            <ul style="margin:6px 0 0 0;padding-right:18px;">
              ${inv.landed_costs.map((lc) => `<li>${escapeHtml(lc.cost_type)}: <strong class="mono">${fmtNum(lc.amount_base)}</strong> (دائن: ${escapeHtml(lc.credit_account_code)} — ${escapeHtml(lc.credit_account_name)})</li>`).join('')}
            </ul>
          </div>` : ''}
        <div id="piCancelBox" style="display:none;margin-top:12px;padding:12px;border-radius:12px;background:rgba(244,63,94,0.08);border:1px solid rgba(244,63,94,0.35);">
          <form id="piCancelForm">
            <div class="form-grid-2">
              <div class="field"><label>تاريخ الإلغاء</label><input name="cancel_date" type="date" class="input mono" value="${escapeHtml(inv.invoice_date)}" required></div>
              <div class="field"><label>سبب الإلغاء</label><input name="reason" class="input" placeholder="مثال: مرتجع كامل أو خطأ إدخال" required></div>
            </div>
            <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:10px;">
              <button type="button" id="piAbortCancel" class="btn btn-sm">تراجع</button>
              <button type="submit" class="btn btn-sm btn-danger">تأكيد إلغاء الفاتورة وعكس المخزون والقيد</button>
            </div>
          </form>
        </div>
        <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px;">
          ${item.can_print ? '<button type="button" id="piPrintBtn" class="btn btn-primary">🖨️ طباعة A4 (QR)</button>' : ''}
          ${(item.can_delete && inv.status === 'POSTED') ? '<button type="button" id="piShowCancelBtn" class="btn btn-danger">↩️ إلغاء الفاتورة</button>' : ''}
          <button type="button" class="btn pur-m-close">إغلاق</button>
        </div>`;

      const { bd, close } = openModal(`تفاصيل فاتورة المشتريات — ${escapeHtml(inv.invoice_no)}`, body, null, 960);
      const prPiBtn = bd.querySelector('#piPrintBtn');
      if (prPiBtn) prPiBtn.addEventListener('click', () => { if (window.ErpPrintPro) window.ErpPrintPro.printPurchaseInvoice(inv); });
      const showBtn = bd.querySelector('#piShowCancelBtn');
      const box = bd.querySelector('#piCancelBox');
      const abortBtn = bd.querySelector('#piAbortCancel');
      const cForm = bd.querySelector('#piCancelForm');
      if (showBtn && box) showBtn.addEventListener('click', () => { box.style.display = 'block'; showBtn.style.display = 'none'; });
      if (abortBtn && box && showBtn) abortBtn.addEventListener('click', () => { box.style.display = 'none'; showBtn.style.display = 'inline-flex'; });
      if (cForm) {
        cForm.addEventListener('submit', async (e) => {
          e.preventDefault();
          try {
            const fd = new FormData(cForm);
            await apiFetch(`/api/purchasing/invoices/${invoiceId}/cancel`, {
              method: 'POST',
              body: JSON.stringify({ cancel_date: String(fd.get('cancel_date') || ''), reason: String(fd.get('reason') || '').trim() }),
            });
            toast(`تم إلغاء الفاتورة ${inv.invoice_no} وعكس حركتها المخزنية والمحاسبية.`, 'success');
            close();
            load();
          } catch (err) {
            toast(arErr(err, 'تعذّر إلغاء الفاتورة.'), 'error');
          }
        });
      }
    }

    async function openCreateInvoiceModal() {
      const requestId = window.newPostingId();
      const [supRes, stRes, itRes, unRes, curRes, boxRes, bnkRes, accRes] = await Promise.all([
        apiFetch('/api/purchasing/suppliers'),
        apiFetch('/api/master/stores'),
        window.loadInvoiceItems(apiFetch),
        apiFetch('/api/master/units'),
        apiFetch('/api/accounting/currencies'),
        apiFetch('/api/treasury/cash-boxes'),
        apiFetch('/api/treasury/bank-accounts'),
        apiFetch('/api/accounting/accounts'),
      ]);
      const sups = supRes.items || [];
      const stores = (stRes.items || []).filter((s) => s.is_leaf && s.is_active);
      const itemsList = itRes.items || [];
      const units = unRes.items || [];
      const curs = (curRes.items || []).filter((c) => c.is_active);
      const boxes = boxRes.items || [];
      const banks = bnkRes.items || [];
      const postAccts = (accRes.items || []).filter((a) => a.is_posting && a.is_active);

      // Paged master data exposes UnitId as unit_id. Keep legacy catalog support.
      const purchaseUnit = x => x.unit_id ?? x.base_unit_id;
      const compactCatalog = window.createInvoiceCatalog(itemsList, purchaseUnit);
      const itemOpts = compactCatalog ? '<option value="">— اختر صنفاً —</option>' : ['<option value="">— اختر صنفاً —</option>'].concat(itemsList.map((x) => `<option value="${x.item_id}" data-unit="${purchaseUnit(x) || ''}">${escapeHtml(x.item_code)} — ${escapeHtml(x.item_name)}</option>`)).join('');
      const unitOpts = units.map((u) => `<option value="${u.unit_id}">${escapeHtml(u.unit_name)}</option>`).join('');
      const accOpts = postAccts.map((a) => `<option value="${a.account_id}">${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`).join('');

      const body = `
        <form id="newPiForm">
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:12px;">
            <div class="field"><label>المورد</label><select name="supplier_id" class="select" required>${sups.map((s) => `<option value="${s.supplier_id}">${escapeHtml(s.supplier_code)} — ${escapeHtml(s.supplier_name)}</option>`).join('')}</select></div>
            <div class="field"><label>المخزن المستلم</label><select name="store_id" class="select" required>${stores.map((s) => `<option value="${s.store_id}">${escapeHtml(s.store_name)}</option>`).join('')}</select></div>
            <div class="field"><label>تاريخ الفاتورة</label><input name="invoice_date" type="date" class="input mono" value="${todayIso()}" required></div>
            <div class="field"><label>تاريخ الاستحقاق</label><input name="due_date" type="date" class="input mono"></div>
            <div class="field"><label>الخصم</label><input name="discount_foreign" type="number" min="0" step="0.0001" class="input mono" value="0"></div>
            <div class="field"><label>الضريبة</label><input name="tax_foreign" type="number" min="0" step="0.0001" class="input mono" value="0"></div>

            <div class="field"><label>رقم فاتورة المورد</label><input name="supplier_invoice_no" class="input mono" placeholder="اختياري"></div>
            <div class="field"><label>طريقة السداد</label>
              <select name="payment_type" id="piPayType" class="select">
                <option value="CREDIT">آجل (ذمم موردين)</option>
                <option value="CASH">نقدي (صندوق)</option>
                <option value="BANK">تحويل بنكي</option>
              </select>
            </div>
            <div class="field" id="piBoxW" style="display:none;"><label>الصندوق</label><select name="cash_box_id" class="select">${boxes.map((b) => `<option value="${b.cash_box_id}">${escapeHtml(b.box_name)}</option>`).join('')}</select></div>
            <div class="field" id="piBnkW" style="display:none;"><label>البنك</label><select name="bank_account_id" class="select">${banks.map((b) => `<option value="${b.bank_account_id}">${escapeHtml(b.bank_name)}</option>`).join('')}</select></div>
            <div class="field"><label>العملة</label><select name="currency_id" id="piCurSel" class="select">${curs.map((c) => `<option value="${c.currency_id}" data-base="${c.is_base ? 1 : 0}" ${c.is_base ? 'selected' : ''}>${escapeHtml(c.currency_code)}</option>`).join('')}</select></div>
            <div class="field"><label>سعر الصرف</label><input name="exchange_rate" id="piRateInp" type="number" step="0.000001" min="0.000001" class="input mono" value="1"></div>
          </div>

          ${window.ErpInputPro ? window.ErpInputPro.kbdBarHtml([{ key: 'Alt+N', label: 'إضافة صنف' }, { key: 'F2', label: 'اختيار الصنف' }, { key: 'Ctrl+Enter', label: 'ترحيل الفاتورة' }]) : ''}
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
            <strong>أصناف الفاتورة (تُرحّل آلياً للمخزن وتحدّث متوسط التكلفة WAC)</strong>
            <div class="toolbar-group"><button type="button" id="piPasteLnBtn" class="btn btn-sm">لصق من Excel</button><button type="button" id="piAddLnBtn" class="btn btn-sm">+ صنف</button></div>
          </div>
          <div class="table-wrap" style="margin-bottom:12px;">
            <table>
              <thead><tr><th>الصنف</th><th>الوحدة</th><th>الكمية</th><th>سعر الوحدة</th><th>الإجمالي</th><th></th></tr></thead>
              <tbody id="piLinesBody"></tbody>
            </table>
          </div>

          <details style="margin-bottom:12px;">
            <summary>تشغيلات التوريد والصلاحية (للأصناف المفعلة فقط)</summary>
            <p>أدخل الكمية بالوحدة الأساسية لكل تشغيل فعلي. الخادم يطابق مجموعها مع الفاتورة.</p>
            <div class="table-wrap"><table><thead><tr><th>الصنف</th><th>التشغيل</th><th>الصلاحية</th><th>الكمية الأساسية</th><th></th></tr></thead><tbody id="piLotRows"></tbody></table></div>
            <button type="button" id="piLotAdd" class="btn btn-sm">إضافة تشغيل</button>
          </details>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
            <strong style="color:#FCD34D;">تكاليف التوريد الإضافية (شحن · جمارك · نقل — تُوزّع آلياً على تكلفة الأصناف)</strong>
            <button type="button" id="piAddLcBtn" class="btn btn-sm">+ تكلفة توريد</button>
          </div>
          <div class="table-wrap" style="margin-bottom:12px;">
            <table>
              <thead><tr><th>نوع التكلفة</th><th>المبلغ (أساسي)</th><th>الحساب الدائن (صندوق/بنك/مورد شحن)</th><th></th></tr></thead>
              <tbody id="piLcBody"></tbody>
            </table>
          </div>

          <div style="display:flex;flex-wrap:wrap;gap:14px;align-items:center;justify-content:space-between;padding:12px 14px;border-radius:12px;background:rgba(45,212,191,0.08);border:1px solid rgba(45,212,191,0.28);margin-bottom:14px;">
            <div>صافي الفاتورة (أساسي): <strong id="piNetBase" class="mono">0.00</strong></div>
            <div>تكاليف التوريد: <strong id="piLcTot" class="mono" style="color:var(--amber);">0.00</strong></div>
            <div>إجمالي تكلفة المخزون المرسملة: <strong id="piCapTot" class="mono" style="color:var(--emerald);">0.00</strong></div>
          </div>

          <div style="display:flex;gap:10px;justify-content:flex-end;">
            <button type="button" class="btn pur-m-close">إلغاء</button>
            <button type="submit" class="btn btn-primary">حفظ وترحيل الفاتورة والمخزون والقيد</button>
          </div>
        </form>`;

      const { bd } = openModal('إنشاء فاتورة مشتريات جديدة (تكامل مخزني + WAC + قيد محاسبي)', body, async (form, close) => {
        const fd = new FormData(form);
        const rawLineTrs = Array.from(form.querySelectorAll('#piLinesBody tr'));
        const lines = [];
        for (const tr of rawLineTrs) {
          const iid = Number(tr.querySelector('.pi-it').value || 0);
          if (!iid) continue;
          const qtyInp = tr.querySelector('.pi-qty');
          const qty = window.ErpInputPro.requireFinancialDecimal(qtyInp, 3, 0.001, 'الكمية');
          if (qty <= 0) {
            if (window.ErpInputPro) window.ErpInputPro.setFieldError(qtyInp, 'يجب إدخال كمية أكبر من صفر.');
            throw new Error('يجب إدخال كمية أكبر من صفر لكل صنف.');
          }
          lines.push({
            item_id: iid,
            unit_id: Number(tr.querySelector('.pi-un').value || 0),
            quantity: qty,
            unit_price_foreign: window.ErpInputPro.requireFinancialDecimal(tr.querySelector('.pi-pr'), 4, 0, 'سعر الشراء'),
          });
        }
        if (!lines.length) throw new Error('يجب إضافة صنف واحد على الأقل للفاتورة.');
        const lot_receipts=Array.from(form.querySelectorAll('#piLotRows tr')).map(tr=>{
          const [item,code,expiry,qty]=tr.querySelectorAll('select,input');
          const row={item_id:Number(item.value),batch_code:code.value.trim(),expiry_date:expiry.value,quantity:qty.value.trim()};
          if(!lines.some(l=>l.item_id===row.item_id)||!row.batch_code||!row.expiry_date||!/^\d{1,14}(\.\d{1,3})?$/.test(row.quantity)||!/[1-9]/.test(row.quantity))
            throw Error('تحقق من بيانات التشغيل والكمية الأساسية والصنف الموجود في الفاتورة.');
          return row;
        });
        const landed_costs = [];
        for (const tr of Array.from(form.querySelectorAll('#piLcBody tr'))) {
          const ct = tr.querySelector('.lc-type').value.trim();
          const amtInput = tr.querySelector('.lc-amt');
          const amt = amtInput.value.trim() === '' ? 0 : window.ErpInputPro.requireFinancialDecimal(amtInput, 4, 0, 'تكلفة التوريد');
          const accSel = tr.querySelector('.lc-acc');
          const accId = Number(accSel.value || 0);
          if (amt > 0 && !accId) {
            const msg = 'تكلفة التوريد تتطلب اختيار الحساب الدائن ومبلغاً أكبر من صفر.';
            if (window.ErpInputPro) window.ErpInputPro.setFieldError(accSel, msg);
            throw new Error(msg);
          }
          if (ct && amt > 0) landed_costs.push({ cost_type: ct, amount_base: amt, credit_account_id: accId });
        }
        const ptype = String(fd.get('payment_type') || 'CREDIT');
        const resp = await apiFetch('/api/purchasing/invoices', {
          method: 'POST',
          body: JSON.stringify({
            request_id: requestId,
            supplier_id: Number(fd.get('supplier_id')),
            store_id: Number(fd.get('store_id')),
            invoice_date: String(fd.get('invoice_date') || ''),
            due_date: fd.get('due_date') || null,
            discount_foreign: fd.get('discount_foreign') === '' || fd.get('discount_foreign') == null ? 0 : window.ErpInputPro.requireFinancialDecimal(form.querySelector('[name="discount_foreign"]'), 4, 0, 'الخصم'),
            tax_foreign: fd.get('tax_foreign') === '' || fd.get('tax_foreign') == null ? 0 : window.ErpInputPro.requireFinancialDecimal(form.querySelector('[name="tax_foreign"]'), 4, 0, 'الضريبة'),
            supplier_invoice_no: String(fd.get('supplier_invoice_no') || '').trim(),
            payment_type: ptype,
            cash_box_id: ptype === 'CASH' ? Number(fd.get('cash_box_id')) : null,
            bank_account_id: ptype === 'BANK' ? Number(fd.get('bank_account_id')) : null,
            currency_id: Number(fd.get('currency_id')),
            exchange_rate: fd.get('exchange_rate') ? window.ErpInputPro.requireFinancialDecimal(form.querySelector('[name="exchange_rate"]'), 6, 0.000001, 'سعر الصرف') : null,
            lines,
            landed_costs,
            ...(lot_receipts.length?{lot_receipts}:{}),
          }),
        });
        toast(`تم ترحيل فاتورة المشتريات ${resp.invoice ? resp.invoice.invoice_no : ''} وتحديث المخزون و WAC.`, 'success');
        close();
        load();
      }, 980);

      bd.querySelector('#piLotAdd').onclick=()=>{
        const tbody=bd.querySelector('#piLotRows');
        if(tbody.children.length>=200)return;
        const selected=new Map();
        bd.querySelectorAll('#piLinesBody .pi-it').forEach(el=>{if(el.value)selected.set(el.value,el.selectedOptions[0]?.textContent||el.value);});
        if(!selected.size){toast('اختر صنفاً في الفاتورة أولاً.','warning');return;}
        const row=document.createElement('tr');
        row.innerHTML='<td><select class="input" aria-label="صنف التشغيل"></select></td><td><input class="input" maxlength="100" aria-label="رمز التشغيل"></td><td><input type="date" class="input" aria-label="الصلاحية"></td><td><input class="input mono" inputmode="decimal" maxlength="20" aria-label="الكمية الأساسية"></td><td><button type="button" class="btn btn-sm">حذف</button></td>';
        for(const [id,label] of selected)row.querySelector('select').add(new Option(label,id));
        row.querySelector('button').onclick=()=>row.remove();tbody.appendChild(row);
      };
      const pSel = bd.querySelector('#piPayType');
      pSel.addEventListener('change', () => {
        bd.querySelector('#piBoxW').style.display = pSel.value === 'CASH' ? 'block' : 'none';
        bd.querySelector('#piBnkW').style.display = pSel.value === 'BANK' ? 'block' : 'none';
      });
      const curSel = bd.querySelector('#piCurSel');
      const rateInp = bd.querySelector('#piRateInp');
      const recalc = () => {
        const rate = rateInp.value ? Number(rateInp.value) : NaN;
        let subF = 0;
        bd.querySelectorAll('#piLinesBody tr').forEach((tr) => {
          const lt = Number(tr.querySelector('.pi-qty').value || 0) * Number(tr.querySelector('.pi-pr').value || 0);
          tr.querySelector('.pi-lt').textContent = fmtNum(lt);
          subF += lt;
        });
        let lcB = 0;
        bd.querySelectorAll('#piLcBody tr').forEach((tr) => { lcB += Number(tr.querySelector('.lc-amt').value || 0); });
        const netB = (subF - Number(bd.querySelector('[name=discount_foreign]').value) + Number(bd.querySelector('[name=tax_foreign]').value)) * rate;
        bd.querySelector('#piNetBase').textContent = fmtNum(netB);
        bd.querySelector('#piLcTot').textContent = fmtNum(lcB);
        bd.querySelector('#piCapTot').textContent = fmtNum(netB + lcB);
      };
      let rateVersion = 0;
      const refreshRate = async () => {
        const version = ++rateVersion;
        const day = bd.querySelector('[name=invoice_date]').value;
        rateInp.value = '';
        try {
          const data = await apiFetch(`/api/accounting/effective-rate?currency_id=${curSel.value}&on_date=${day}`);
          if (version === rateVersion) rateInp.value = data.exchange_rate;
        } catch (err) {
          if (version === rateVersion) toast(arErr(err, 'تعذّر جلب سعر الصرف.'), 'error');
        }
        recalc();
      };
      curSel.addEventListener('change', refreshRate);
      bd.querySelector('[name=invoice_date]').addEventListener('change', refreshRate);
      rateInp.addEventListener('input', recalc);
      bd.querySelectorAll('[name=discount_foreign],[name=tax_foreign]').forEach(el => el.addEventListener('input', recalc));

      const addItemRow = () => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
          <td><select class="select pi-it" style="min-width:190px;">${itemOpts}</select></td>
          <td><select class="select pi-un" style="min-width:110px;">${unitOpts}</select></td>
          <td><input type="number" step="0.001" min="0.001" class="input mono pi-qty" value="1" style="width:90px;"></td>
          <td><input type="number" step="0.0001" min="0" class="input mono pi-pr" value="" style="width:105px;"></td>
          <td class="mono pi-lt">0.00</td>
          <td><button type="button" class="btn btn-sm btn-danger pi-rm">✕</button></td>`;
        const itSel = tr.querySelector('.pi-it');
        if (compactCatalog) compactCatalog.attach(itSel);
        const unSel = tr.querySelector('.pi-un');
        itSel.addEventListener('change', () => {
          const opt = itSel.options[itSel.selectedIndex];
          const bu = opt ? opt.getAttribute('data-unit') : '';
          // Never retain the previous item's unit when the association is missing.
          unSel.value = bu || '';
        });
        tr.querySelector('.pi-qty').addEventListener('input', recalc);
        tr.querySelector('.pi-pr').addEventListener('input', recalc);
        tr.querySelector('.pi-rm').addEventListener('click', () => { tr.remove(); recalc(); });
        bd.querySelector('#piLinesBody').appendChild(tr);
        return tr;
      };
      const addLcRow = () => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
          <td><input class="input lc-type" placeholder="شحن / جمارك / نقل..." value="شحن وتوريد"></td>
          <td><input type="number" step="0.001" min="0.001" class="input mono lc-amt" value="0" style="width:120px;"></td>
          <td><select class="select lc-acc" style="min-width:210px;">${accOpts}</select></td>
          <td><button type="button" class="btn btn-sm btn-danger lc-rm">✕</button></td>`;
        tr.querySelector('.lc-amt').addEventListener('input', recalc);
        tr.querySelector('.lc-rm').addEventListener('click', () => { tr.remove(); recalc(); });
        bd.querySelector('#piLcBody').appendChild(tr);
      };

      addItemRow();
      bd.querySelector('#piAddLnBtn').addEventListener('click', addItemRow);
      window.ErpInputPro.attachInvoicePaste({
        button:bd.querySelector('#piPasteLnBtn'),root:bd,items:itemsList,units,unitOf:purchaseUnit,
        canApply:()=>Number(rateInp.value)>0,
        addRows: rows=>{
          for(const row of rows) {
            const tr=addItemRow();
            const select=tr.querySelector('.pi-it'), id=String(row.item.item_id);
            if(!Array.from(select.options).some(opt=>opt.value===id)){
              const option=new Option(String(row.item.item_code)+' — '+String(row.item.item_name),id);
              option.dataset.unit=String(row.unit.unit_id);
              select.appendChild(option);
            }
            select.value=id;
            tr.querySelector('.pi-un').value=String(row.unit.unit_id);
            tr.querySelector('.pi-qty').value=String(row.qty);
            const price=tr.querySelector('.pi-pr');
            price.value=String(row.price);
            price.dispatchEvent(new Event('input',{bubbles:true}));
          }
          recalc();
        }
      });
      if (window.ErpInputPro) {
        window.ErpInputPro.bindShortcuts(bd, {
          onAltN: () => addItemRow(),
          onF2: () => {
            const sels = bd.querySelectorAll('#piLinesBody .pi-it');
            if (sels.length) {
              const last = sels[sels.length - 1];
              (last.parentElement.querySelector('.invoice-item-search') || last).focus();
            }
          },
        });
      }
      bd.querySelector('#piAddLcBtn').addEventListener('click', addLcRow);
    }

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'piSearch');
      let _snap = null;
      if (activeTab === 'wac') {
        const wacRes = await apiFetch(`/api/purchasing/item-costs?search=${encodeURIComponent(search)}`);
        const costs = wacRes.items || [];
        container.innerHTML = `
          <div class="panel section-card">
            <div class="toolbar">
              <div class="toolbar-group" style="flex-wrap:wrap;">
                <div class="erp-subtabs">
                  <button type="button" id="piTabInv" class="erp-subtab">🧾 فواتير المشتريات</button>
                  <button type="button" id="piTabWac" class="erp-subtab active">📊 متوسط التكلفة المرجح (WAC)</button>
                </div>
                <input id="piSearch" class="input" style="width:220px;" placeholder="بحث بالصنف..." value="${escapeHtml(search)}">
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>كود الصنف</th><th>اسم الصنف</th><th>الوحدة الأساسية</th><th>الكمية المتاحة</th><th>آخر تكلفة شراء</th><th>متوسط التكلفة (WAC)</th><th>إجمالي القيمة المخزنية</th></tr></thead>
                <tbody>
                  ${costs.map((c) => `
                    <tr>
                      <td class="mono">${escapeHtml(c.item_code)}</td>
                      <td style="font-weight:700;">${escapeHtml(c.item_name)}</td>
                      <td>${escapeHtml(c.base_unit_name)}</td>
                      <td class="mono">${fmtNum(c.total_qty_on_hand, 2)}</td>
                      <td class="mono">${fmtNum(c.last_purchase_cost_base, 4)}</td>
                      <td class="mono" style="font-weight:700;color:var(--emerald);">${fmtNum(c.avg_cost_base, 4)}</td>
                      <td class="mono" style="font-weight:700;">${fmtNum(c.total_value_base, 2)}</td>
                    </tr>`).join('')}
                </tbody>
              </table>
            </div>
          </div>`;
      } else {
        const qs = new URLSearchParams({ status_filter: statusFilter, search, page: String(page), page_size: String(pageSize) });
        const data = await apiFetch(`/api/purchasing/invoices?${qs.toString()}`);
        const rows = data.items || [];
        if (currentSearch && !currentSearch()) return;
        _snap = window.captureInputFocus?.();
        container.innerHTML = `
          <div class="panel section-card">
            <div class="toolbar">
              <div class="toolbar-group" style="flex-wrap:wrap;">
                <div class="erp-subtabs">
                  <button type="button" id="piTabInv" class="erp-subtab active">🧾 فواتير المشتريات (${data.total_count || 0})</button>
                  <button type="button" id="piTabWac" class="erp-subtab">📊 متوسط التكلفة (WAC)</button>
                </div>
                <input id="piSearch" class="input" style="width:200px;" placeholder="بحث برقم الفاتورة أو المورد..." value="${escapeHtml(search)}">
                <select id="piStFlt" class="select" style="width:130px;">
                  <option value="">كل الحالات</option>
                  <option value="POSTED" ${statusFilter === 'POSTED' ? 'selected' : ''}>مرحّلة</option>
                  <option value="CANCELLED" ${statusFilter === 'CANCELLED' ? 'selected' : ''}>ملغاة</option>
                </select>
              </div>
              <div class="toolbar-group">
                ${item.can_add ? '<button id="addPiBtn" type="button" class="btn btn-primary">+ فاتورة مشتريات جديدة</button>' : ''}
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>رقم الفاتورة</th><th>التاريخ</th><th>المورد</th><th>المخزن</th><th>السداد</th><th>الصافي (أساسي)</th><th>تكاليف التوريد</th><th>الحالة</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${rows.map((r) => `
                    <tr>
                      <td class="mono" style="font-weight:700;">${escapeHtml(r.invoice_no)}</td>
                      <td class="mono">${escapeHtml(r.invoice_date)}</td>
                      <td>${escapeHtml(r.supplier_name)}</td>
                      <td>${escapeHtml(r.store_name)}</td>
                      <td>${escapeHtml(r.payment_type_ar)}</td>
                      <td class="mono">${fmtNum(r.net_total_base)}</td>
                      <td class="mono" style="color:var(--amber);">${fmtNum(r.landed_cost_base)}</td>
                      <td><span class="pill ${r.status === 'POSTED' ? 'pill-ok' : 'pill-out'}">${escapeHtml(r.status_ar)}</span></td>
                      <td><button type="button" class="btn btn-sm pi-view-btn" data-id="${r.invoice_id}">👁️ تفاصيل</button></td>
                    </tr>`).join('') || '<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:24px;">لا توجد فواتير مشتريات مسجلة بعد.</td></tr>'}
                </tbody>
              </table>
            </div>
            <div id="piPagerMount" style="margin-top:12px;"></div>
          </div>`;
        if (window.PagerPro) {
          window.PagerPro.render(document.getElementById('piPagerMount'), {
            page: data.page || 1,
            pageSize,
            totalPages: data.total_pages || Math.max(1, Math.ceil((data.total_count || rows.length) / pageSize)),
            totalCount: data.total_count || rows.length,
            storageKey: 'erp_pager_pi',
            onChange: (p, size) => { page = p; pageSize = size; load(); },
          });
        }
      }

      document.getElementById('piTabInv').addEventListener('click', () => { activeTab = 'invoices'; load(); });
      document.getElementById('piTabWac').addEventListener('click', () => { activeTab = 'wac'; load(); });
      const sEl = document.getElementById('piSearch');
      const runS = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; page = 1; load(); }, 280) : ((v) => { search = v; page = 1; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(sEl, runS) : sEl.addEventListener('input', (e) => runS(e.target.value));
      const stEl = document.getElementById('piStFlt');
      if (stEl) stEl.addEventListener('change', (e) => { statusFilter = e.target.value; page = 1; load(); });
      if (_snap && window.restoreInputFocus) window.restoreInputFocus(_snap);

      const addBtn = document.getElementById('addPiBtn');
      if (addBtn) addBtn.addEventListener('click', openCreateInvoiceModal);
      container.querySelectorAll('.pi-view-btn').forEach((b) => b.addEventListener('click', () => openInvoiceDetailModal(Number(b.dataset.id))));
    }

    await load();
  }

  const HANDLERS = {
    Suppliers: renderSuppliers,
    PurchaseInvoices: renderPurchaseInvoices,
  };

  window.PurchasingUI = {
    canHandle(screenName) {
      return Boolean(HANDLERS[screenName]);
    },
    async render(item, container, ctx) {
      const fn = HANDLERS[item.screen_name];
      if (fn) await fn(item, container, ctx);
    },
  };
})();
