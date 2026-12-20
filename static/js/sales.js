/**
 * ERP Phase 5 — Sovereign Luminous Glass Customers, Hybrid Pricing, Sales Invoices & Quick POS UI (v13.4)
 * Screens: Customers, SalesInvoices, QuickPOS
 * Zero native dialogs, full RTL, RBAC-gated, auto hybrid price lookup & live COGS/Gross Profit view.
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
  // 1. CUSTOMERS DIRECTORY & CUSTOMER GROUPS (دليل ومجموعات العملاء — v17.1)
  // ==========================================================
  async function renderCustomers(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeSubTab = 'list';
    let search = '';
    let groupFilter = '';
    let listPage = 1;
    let listSize = window.PagerPro?.getSavedSize('erp_pager_customers', 20) || 20;
    let listRevision = 0;
    let cachedGroups = [];
    let cachedAccounts = [];

    const TIER_AR = { WHOLESALE: 'جملة', RETAIL: 'تجزئة', CORPORATE: 'شركات ومؤسسات', STANDARD: 'قياسي' };

    async function fetchGroupsAndAccounts() {
      const [gRes, aRes] = await Promise.all([
        apiFetch('/api/groups/customers').catch(() => ({ items: [] })),
        apiFetch('/api/accounting/accounts?include_inactive=false').catch(() => ({ items: [] })),
      ]);
      cachedGroups = gRes.items || [];
      cachedAccounts = (aRes.items || aRes || []).filter((a) => a.allow_posting !== false);
    }

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'cusSearch');
      const revision = ++listRevision;
      await fetchGroupsAndAccounts();
      if (revision !== listRevision) return;
      const accMap = new Map(cachedAccounts.map((a) => [Number(a.account_id), a]));
      if (currentSearch && !currentSearch()) return;
      const _snap = window.captureInputFocus ? window.captureInputFocus() : null;

      const subTabsHtml = `
        <div class="erp-subtabs" role="tablist">
          <button type="button" class="erp-subtab ${activeSubTab === 'list' ? 'active' : ''}" data-subtab="list">👥 دليل العملاء</button>
          <button type="button" class="erp-subtab ${activeSubTab === 'groups' ? 'active' : ''}" data-subtab="groups">🗂️ مجموعات العملاء (${cachedGroups.length})</button>
        </div>`;

      if (activeSubTab === 'groups') {
        container.innerHTML = `
          ${subTabsHtml}
          <div class="panel section-card">
            <div class="toolbar">
              <div class="toolbar-group">
                <span style="font-weight:700;color:var(--text);">مجموعات العملاء وحدود الائتمان وقواعد الترحيل الافتراضية</span>
              </div>
              <div class="toolbar-group">
                ${item.can_add ? '<button id="addCusGroupBtn" type="button" class="btn btn-primary">+ مجموعة عملاء جديدة</button>' : ''}
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>الكود</th><th>اسم المجموعة</th><th>حساب الذمم الافتراضي (AR)</th><th>حد الائتمان الافتراضي</th><th>الخصم الافتراضي</th><th>فئة التسعير</th><th>الحالة</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${cachedGroups.map((g) => {
                    const acc = accMap.get(Number(g.parent_receivable_account_id));
                    const accLabel = acc ? `${acc.account_code} — ${acc.account_name}` : (g.parent_receivable_account_id ? `#${g.parent_receivable_account_id}` : '1104 (افتراضي النظام)');
                    const tierLbl = TIER_AR[g.price_tier_code] || g.price_tier_code || 'قياسي';
                    return `
                      <tr>
                        <td class="mono" style="font-weight:700;">${escapeHtml(g.group_code)}</td>
                        <td style="font-weight:700;">${escapeHtml(g.group_name)}</td>
                        <td class="mono">${escapeHtml(accLabel)}</td>
                        <td class="mono">${Number(g.default_credit_limit || 0) > 0 ? fmtNum(g.default_credit_limit) : 'مفتوح'}</td>
                        <td class="mono">${Number(g.default_discount_pct || 0).toFixed(1)}%</td>
                        <td><span class="pill" style="background:rgba(45,212,191,0.14);color:var(--teal);">${escapeHtml(tierLbl)}</span></td>
                        <td><span class="pill ${g.is_active !== false ? 'pill-ok' : 'pill-out'}">${g.is_active !== false ? 'نشطة' : 'موقوفة'}</span></td>
                        <td>${item.can_edit ? `<button type="button" class="btn btn-sm edit-cus-grp-btn" data-id="${g.group_id}">✏️ تعديل</button>` : '—'}</td>
                      </tr>`;
                  }).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:20px;">لا توجد مجموعات عملاء مسجلة.</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>`;

        container.querySelectorAll('.erp-subtab').forEach((b) => {
          b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); });
        });

        container.querySelectorAll('.edit-cus-grp-btn').forEach((btn) => {
          btn.addEventListener('click', () => {
            const g = cachedGroups.find((x) => Number(x.group_id) === Number(btn.dataset.id));
            if (!g) return;
            const accOpts = cachedAccounts.map((a) => `<option value="${a.account_id}" ${Number(a.account_id) === Number(g.parent_receivable_account_id) ? 'selected' : ''}>${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`).join('');
            const curTier = g.price_tier_code || 'STANDARD';
            openModal(`تعديل مجموعة العملاء — ${g.group_code}`, `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>كود المجموعة</label><input name="group_code" class="input mono" required value="${escapeHtml(g.group_code)}"></div>
                  <div class="field"><label>اسم المجموعة</label><input name="group_name" class="input" required value="${escapeHtml(g.group_name)}"></div>
                  <div class="field"><label>حساب الذمم الافتراضي (AR)</label><select name="parent_receivable_account_id" class="input"><option value="">— حساب ذمم العملاء الافتراضي (1104) —</option>${accOpts}</select></div>
                  <div class="field"><label>فئة التسعير</label><select name="price_tier_code" class="input">
                    <option value="STANDARD" ${curTier === 'STANDARD' ? 'selected' : ''}>قياسي</option>
                    <option value="WHOLESALE" ${curTier === 'WHOLESALE' ? 'selected' : ''}>جملة</option>
                    <option value="RETAIL" ${curTier === 'RETAIL' ? 'selected' : ''}>تجزئة</option>
                    <option value="CORPORATE" ${curTier === 'CORPORATE' ? 'selected' : ''}>شركات ومؤسسات</option>
                  </select></div>
                  <div class="field"><label>حد الائتمان الافتراضي</label><input name="default_credit_limit" type="number" step="0.01" min="0" class="input mono" value="${Number(g.default_credit_limit || 0)}"></div>
                  <div class="field"><label>نسبة الخصم الافتراضية %</label><input name="default_discount_pct" type="number" step="0.1" min="0" max="100" class="input mono" value="${Number(g.default_discount_pct || 0)}"></div>
                  <div class="field"><label>الحالة</label><select name="is_active" class="input"><option value="1" ${g.is_active !== false ? 'selected' : ''}>نشطة</option><option value="0" ${g.is_active === false ? 'selected' : ''}>موقوفة</option></select></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn sal-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ التعديلات</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              await apiFetch(`/api/groups/customers/${g.group_id}`, {
                method: 'PUT',
                body: JSON.stringify({
                  group_code: fd.get('group_code'),
                  group_name: fd.get('group_name'),
                  parent_receivable_account_id: fd.get('parent_receivable_account_id') ? Number(fd.get('parent_receivable_account_id')) : null,
                  default_credit_limit: Number(fd.get('default_credit_limit') || 0),
                  default_discount_pct: Number(fd.get('default_discount_pct') || 0),
                  price_tier_code: fd.get('price_tier_code') || 'STANDARD',
                  is_active: fd.get('is_active') === '1',
                }),
              });
              close();
              if (window.showToast) window.showToast('تم تحديث مجموعة العملاء بنجاح', 'success');
              await load();
            });
          });
        });

        const addGrpBtn = document.getElementById('addCusGroupBtn');
        if (addGrpBtn) {
          addGrpBtn.addEventListener('click', () => {
            const accOpts = cachedAccounts.map((a) => `<option value="${a.account_id}" ${a.account_code === '1104' ? 'selected' : ''}>${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`).join('');
            openModal('إضافة مجموعة عملاء جديدة', `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>كود المجموعة (مثل CUS-VIP)</label><input name="group_code" class="input mono" required placeholder="CUS-VIP"></div>
                  <div class="field"><label>اسم المجموعة</label><input name="group_name" class="input" required placeholder="كبار العملاء VIP"></div>
                  <div class="field"><label>حساب الذمم الافتراضي (يورث تلقائياً للعملاء)</label><select name="parent_receivable_account_id" class="input"><option value="">— حساب ذمم العملاء الافتراضي (1104) —</option>${accOpts}</select></div>
                  <div class="field"><label>فئة التسعير</label><select name="price_tier_code" class="input"><option value="WHOLESALE">جملة (WHOLESALE)</option><option value="RETAIL">تجزئة (RETAIL)</option><option value="CORPORATE">شركات ومؤسسات (CORPORATE)</option><option value="STANDARD" selected>قياسي (STANDARD)</option></select></div>
                  <div class="field"><label>حد الائتمان الافتراضي (0 = مفتوح)</label><input name="default_credit_limit" type="number" step="0.0001" min="0" class="input mono" value="0"></div>
                  <div class="field"><label>نسبة الخصم الافتراضية (%)</label><input name="default_discount_pct" type="number" step="0.1" min="0" max="100" class="input mono" value="0"></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn sls-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ المجموعة</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              const payload = {
                group_code: String(fd.get('group_code') || '').trim().toUpperCase(),
                group_name: String(fd.get('group_name') || '').trim(),
                parent_receivable_account_id: fd.get('parent_receivable_account_id') ? Number(fd.get('parent_receivable_account_id')) : null,
                default_credit_limit: Number(fd.get('default_credit_limit') || 0),
                default_discount_pct: Number(fd.get('default_discount_pct') || 0),
                price_tier_code: String(fd.get('price_tier_code') || 'STANDARD'),
              };
              await apiFetch('/api/groups/customers', { method: 'POST', body: JSON.stringify(payload) });
              toast('تمت إضافة مجموعة العملاء بنجاح.', 'success');
              if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم حفظ مجموعة العملاء ✓');
              close();
              load();
            }, 680);
          });
        }
        return;
      }

      const qs = new URLSearchParams({ include_inactive: 'true', search });
      if (groupFilter) qs.set('group_id', groupFilter);
      const data = await apiFetch(`/api/sales/customers?${qs.toString()}`);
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
              <input id="cusSearch" class="input" style="width:220px;" placeholder="بحث بالكود أو اسم العميل أو الهاتف..." value="${escapeHtml(search)}">
              <select id="cusGroupFilter" class="input" style="width:200px;">
                <option value="">جميع مجموعات العملاء</option>
                ${cachedGroups.map((g) => `<option value="${g.group_id}" ${String(groupFilter) === String(g.group_id) ? 'selected' : ''}>${escapeHtml(g.group_name)} (${escapeHtml(g.group_code)})</option>`).join('')}
              </select>
            </div>
            <div class="toolbar-group">
              ${item.can_add ? '<button id="addCusBtn" type="button" class="btn btn-primary">+ عميل جديد</button>' : ''}
            </div>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>الكود</th><th>اسم العميل</th><th>المجموعة</th><th>الهاتف</th><th>حد الائتمان</th><th>الرصيد المستحق (ذمة)</th><th>الحساب</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((c) => `
                  <tr>
                    <td class="mono">${escapeHtml(c.customer_code)}</td>
                    <td style="font-weight:700;">${escapeHtml(c.customer_name)}</td>
                    <td>${c.customer_group_name ? `<span class="pill" style="background:rgba(45,212,191,0.14);color:var(--teal);">${escapeHtml(c.customer_group_name)}</span>` : '<span style="color:var(--muted);">—</span>'}</td>
                    <td class="mono">${escapeHtml(c.phone || '—')}</td>
                    <td class="mono">${c.credit_limit_base > 0 ? fmtNum(c.credit_limit_base) : 'مفتوح'}</td>
                    <td class="mono" style="font-weight:700;color:var(--primary);">${fmtNum(c.receivable_balance_base)}</td>
                    <td class="mono">${escapeHtml(c.account_code)}</td>
                    <td><span class="pill ${c.is_active ? 'pill-ok' : 'pill-out'}">${c.is_active ? 'نشط' : 'موقوف'}</span></td>
                    <td class="action-btns">
                      <button type="button" class="btn btn-sm cus-360-btn" data-id="${c.customer_id}" title="ملف العميل 360°">🔍 360°</button>
                      ${item.can_edit ? `<button type="button" class="btn btn-sm edit-cus-btn" data-id="${c.customer_id}">تعديل</button>` : ''}
                    </td>
                  </tr>`).join('') || '<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:20px;">لا يوجد عملاء مسجلون.</td></tr>'}
              </tbody>
            </table>
          </div>
          <div id="cusPagerMount" style="margin-top:12px;"></div>
        </div>`;

      container.querySelectorAll('.erp-subtab').forEach((b) => {
        b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); });
      });

      container.querySelectorAll('.cus-360-btn').forEach((b) => {
        b.addEventListener('click', () => {
          const cus = rows.find((x) => x.customer_id === Number(b.dataset.id));
          if (cus && window.ErpDrawer360) window.ErpDrawer360.openCustomer(cus, ctx);
        });
      });
      if (window.PagerPro) {
        window.PagerPro.render(document.getElementById('cusPagerMount'), {
          page: listPage, pageSize: listSize, totalPages: listPages, totalCount: allRows.length,
          storageKey: 'erp_pager_customers', onChange: (p, size) => { listPage = p; listSize = size; load(); },
        });
      }

      const sEl = document.getElementById('cusSearch');
      const runS = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; listPage = 1; load(); }, 280) : ((v) => { search = v; listPage = 1; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(sEl, runS) : sEl.addEventListener('input', (e) => runS(e.target.value));
      const gEl = document.getElementById('cusGroupFilter');
      if (gEl) gEl.addEventListener('change', (e) => { groupFilter = e.target.value; listPage = 1; load(); });
      if (_snap && window.restoreInputFocus) window.restoreInputFocus(_snap);

      const showForm = (existing = null) => {
        const grpOpts = cachedGroups.map((g) => `<option value="${g.group_id}" data-limit="${Number(g.default_credit_limit || 0)}" ${existing && Number(existing.customer_group_id) === Number(g.group_id) ? 'selected' : ''}>${escapeHtml(g.group_name)} (${escapeHtml(g.group_code)})</option>`).join('');
        openModal(existing ? 'تعديل بيانات العميل' : 'إضافة عميل جديد', `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>كود العميل (تلقائي إذا تُرك فارغاً)</label><input name="customer_code" class="input mono" value="${escapeHtml(existing ? existing.customer_code : '')}" ${existing ? 'disabled' : ''}></div>
              <div class="field"><label>اسم العميل</label><input name="customer_name" class="input" value="${escapeHtml(existing ? existing.customer_name : '')}" required></div>
              <div class="field"><label>مجموعة العملاء (توريث الذمم وحد الائتمان)</label><select name="customer_group_id" id="cusFormGroupSel" class="input"><option value="">— بدون مجموعة (حساب 1104 الافتراضي) —</option>${grpOpts}</select></div>
              <div class="field"><label>حد الائتمان (0 = توريث من المجموعة أو مفتوح)</label><input name="credit_limit_base" id="cusFormCreditLim" type="number" step="0.0001" min="0" class="input mono" value="${existing ? existing.credit_limit_base : 0}"></div>
              <div class="field"><label>رقم الهاتف</label><input name="phone" type="tel" maxlength="60" autocomplete="tel" class="input mono" value="${escapeHtml(existing ? existing.phone : '')}"></div>
              <div class="field"><label>البريد الإلكتروني</label><input name="email" type="email" maxlength="120" autocomplete="email" class="input" value="${escapeHtml(existing ? (existing.email || '') : '')}"></div>
              <div class="field"><label>الرقم الضريبي</label><input name="tax_no" class="input mono" value="${escapeHtml(existing ? existing.tax_no : '')}"></div>
              <div class="field" style="grid-column:1/-1;"><label>العنوان</label><input name="address" class="input" value="${escapeHtml(existing ? existing.address : '')}"></div>
            </div>
            ${existing ? `<div class="field" style="margin-top:8px;"><label><input type="checkbox" name="is_active" ${existing.is_active ? 'checked' : ''}> العميل نشط</label></div>` : ''}
            <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
              <button type="button" class="btn sls-m-close">إلغاء</button>
              <button type="submit" class="btn btn-primary">حفظ العميل</button>
            </div>
          </form>`, async (form, close) => {
          const fd = new FormData(form);
          const payload = {
            customer_code: String(fd.get('customer_code') || '').trim() || null,
            customer_name: String(fd.get('customer_name') || '').trim(),
            customer_group_id: fd.get('customer_group_id') ? Number(fd.get('customer_group_id')) : null,
            phone: String(form.elements.namedItem('phone').value || '').trim(),
            email: String(form.elements.namedItem('email').value || '').trim(),
            tax_no: String(fd.get('tax_no') || '').trim(),
            address: String(fd.get('address') || '').trim(),
            credit_limit_base: Number(fd.get('credit_limit_base') || 0),
            is_active: existing ? Boolean(fd.get('is_active')) : true,
          };
          if (existing) {
            const changes = {};
            for (const [key, value] of Object.entries(payload)) {
              if (key === 'customer_code') continue;
              const old = existing[key];
              if (key === 'customer_group_id') {
                if (Number(old || 0) !== Number(value || 0)) changes[key] = value;
              } else if (key === 'credit_limit_base') {
                if (Number(old || 0) !== Number(value)) changes[key] = value;
              } else if (key === 'is_active' ? Boolean(old) !== value : String(old ?? '').trim() !== value) {
                changes[key] = value;
              }
            }
            const saved = await apiFetch(`/api/sales/customers/${existing.customer_id}`, { method: 'PUT', body: JSON.stringify(changes) });
            // A successful HTTP response alone is not a verified customer edit.
            if (!saved.item || Number(saved.item.customer_id) !== Number(existing.customer_id) ||
                ['phone','email'].some(key => Object.hasOwn(changes,key) && String(saved.item[key] ?? '') !== changes[key])) {
              throw new Error('لم تتطابق بيانات العميل المحفوظة مع المدخلات؛ بقي النموذج مفتوحاً للمراجعة.');
            }
            toast('تم تحديث بيانات العميل.', 'success');
            if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم تحديث العميل ✓');
          } else {
            await apiFetch('/api/sales/customers', { method: 'POST', body: JSON.stringify(payload) });
            toast('تمت إضافة العميل بنجاح.', 'success');
          }
          close();
          load();
        }, 680);
        // Live credit limit auto-fill when picking a customer group
        setTimeout(() => {
          const gSel = document.getElementById('cusFormGroupSel');
          const cLim = document.getElementById('cusFormCreditLim');
          if (gSel && cLim) {
            gSel.addEventListener('change', () => {
              const opt = gSel.options[gSel.selectedIndex];
              const defLim = opt ? Number(opt.dataset.limit || 0) : 0;
              if (!existing || Number(cLim.value || 0) === 0) {
                cLim.value = String(defLim);
              }
            });
          }
        }, 20);
      };

      const addBtn = document.getElementById('addCusBtn');
      if (addBtn) addBtn.addEventListener('click', () => showForm(null));
      container.querySelectorAll('.edit-cus-btn').forEach((b) => b.addEventListener('click', () => showForm(rows.find((x) => x.customer_id === Number(b.dataset.id)))));
    }

    await load();
  }

  // ==========================================================
  // 2. SALES INVOICES & HYBRID PRICING (فواتير المبيعات والتسعير)
  // ==========================================================
  async function renderSalesInvoices(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeTab = 'invoices';
    let search = '';
    let statusFilter = '';
    let page = 1;
    let pageSize = window.PagerPro?.getSavedSize('erp_pager_si', 20) || 20;

    async function openInvoiceDetailModal(invoiceId) {
      const inv = await apiFetch(`/api/sales/invoices/${invoiceId}`);
      const body = `
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px;margin-bottom:14px;padding:12px;border-radius:12px;background:rgba(45,212,191,0.06);border:1px solid rgba(45,212,191,0.2);">
          <div><small style="color:var(--muted);">رقم الفاتورة</small><div class="mono" style="font-weight:700;">${escapeHtml(inv.invoice_no)}</div></div>
          <div><small style="color:var(--muted);">العميل</small><div>${escapeHtml(inv.customer_name)}</div></div>
          <div><small style="color:var(--muted);">التاريخ</small><div class="mono">${escapeHtml(inv.invoice_date)}</div></div>
          <div><small style="color:var(--muted);">المخزن الصارف</small><div>${escapeHtml(inv.store_name)}</div></div>
          <div><small style="color:var(--muted);">صافي المبيعات</small><div class="mono" style="font-weight:700;">${fmtNum(inv.net_total_base)}</div></div>
          <div><small style="color:var(--muted);">التكلفة (COGS)</small><div class="mono" style="color:var(--amber);">${fmtNum(inv.total_cogs_base)}</div></div>
          <div><small style="color:var(--muted);">مجمل الربح</small><div class="mono" style="font-weight:800;color:var(--emerald);">${fmtNum(inv.gross_profit_base)}</div></div>
        </div>
        <div class="table-wrap" style="margin-bottom:14px;">
          <table>
            <thead><tr><th>#</th><th>الصنف</th><th>الوحدة</th><th>الكمية</th><th>سعر البيع</th><th>الصافي</th><th>متوسط التكلفة (WAC)</th><th>تكلفة السطر (COGS)</th></tr></thead>
            <tbody>
              ${(inv.lines || []).map((ln) => `
                <tr>
                  <td class="mono">${ln.line_no}</td>
                  <td>${escapeHtml(ln.item_code)} — ${escapeHtml(ln.item_name)}</td>
                  <td>${escapeHtml(ln.unit_name)}</td>
                  <td class="mono">${fmtNum(ln.quantity)}</td>
                  <td class="mono">${fmtNum(ln.unit_price_foreign)}</td>
                  <td class="mono" style="font-weight:700;">${fmtNum(ln.line_total_base)}</td>
                  <td class="mono">${fmtNum(ln.unit_wac_base, 4)}</td>
                  <td class="mono" style="color:var(--amber);">${fmtNum(ln.line_cogs_base)}</td>
                </tr>`).join('')}
            </tbody>
          </table>
        </div>
        <div id="siCancelBox" style="display:none;margin-top:12px;padding:12px;border-radius:12px;background:rgba(244,63,94,0.08);border:1px solid rgba(244,63,94,0.35);">
          <form id="siCancelForm">
            <div class="form-grid-2">
              <div class="field"><label>تاريخ الإلغاء</label><input name="cancel_date" type="date" class="input mono" value="${escapeHtml(inv.invoice_date)}" required></div>
              <div class="field"><label>سبب الإلغاء</label><input name="reason" class="input" placeholder="مثال: مرتجع مبيعات كامل" required></div>
            </div>
            <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:10px;">
              <button type="button" id="siAbortCancel" class="btn btn-sm">تراجع</button>
              <button type="submit" class="btn btn-sm btn-danger">تأكيد إلغاء الفاتورة وإرجاع المخزون</button>
            </div>
          </form>
        </div>
        <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px;">
          ${item.can_print ? '<button type="button" id="siPrintBtn" class="btn btn-primary">🖨️ طباعة A4 (QR)</button>' : ''}
          ${(item.can_delete && inv.status === 'POSTED') ? '<button type="button" id="siShowCancelBtn" class="btn btn-danger">↩️ إلغاء الفاتورة</button>' : ''}
          <button type="button" class="btn sls-m-close">إغلاق</button>
        </div>`;

      const { bd, close } = openModal(`تفاصيل فاتورة المبيعات — ${escapeHtml(inv.invoice_no)}`, body, null, 960);
      const prSiBtn = bd.querySelector('#siPrintBtn');
      if (prSiBtn) prSiBtn.addEventListener('click', () => { if (window.ErpPrintPro) window.ErpPrintPro.printSalesInvoice(inv); });
      const showBtn = bd.querySelector('#siShowCancelBtn');
      const box = bd.querySelector('#siCancelBox');
      const abortBtn = bd.querySelector('#siAbortCancel');
      const cForm = bd.querySelector('#siCancelForm');
      if (showBtn && box) showBtn.addEventListener('click', () => { box.style.display = 'block'; showBtn.style.display = 'none'; });
      if (abortBtn && box && showBtn) abortBtn.addEventListener('click', () => { box.style.display = 'none'; showBtn.style.display = 'inline-flex'; });
      if (cForm) {
        cForm.addEventListener('submit', async (e) => {
          e.preventDefault();
          try {
            const fd = new FormData(cForm);
            await apiFetch(`/api/sales/invoices/${invoiceId}/cancel`, {
              method: 'POST',
              body: JSON.stringify({ cancel_date: String(fd.get('cancel_date') || ''), reason: String(fd.get('reason') || '').trim() }),
            });
            toast(`تم إلغاء الفاتورة ${inv.invoice_no} وإرجاع الكميات وعكس القيد.`, 'success');
            close();
            load();
          } catch (err) {
            toast(arErr(err, 'تعذّر إلغاء الفاتورة.'), 'error');
          }
        });
      }
    }

    async function openCreateSalesModal() {
      const requestId = window.newPostingId();
      let rateSnapshot = null;
      let rateVersion = 0;
      const refreshRows = new Set();
      const [cusRes, stRes, itRes, unRes, curRes, boxRes, bnkRes] = await Promise.all([
        apiFetch('/api/sales/customers'),
        apiFetch('/api/master/stores'),
        window.loadInvoiceItems(apiFetch),
        apiFetch('/api/master/units'),
        apiFetch('/api/accounting/currencies'),
        apiFetch('/api/treasury/cash-boxes'),
        apiFetch('/api/treasury/bank-accounts'),
      ]);
      const cuss = cusRes.items || [];
      const stores = (stRes.items || []).filter((s) => s.is_leaf && s.is_active);
      const itemsList = itRes.items || [];
      const units = unRes.items || [];
      const curs = (curRes.items || []).filter((c) => c.is_active);
      const boxes = boxRes.items || [];
      const banks = bnkRes.items || [];

      const compactCatalog = window.createInvoiceCatalog(itemsList, x => x.default_unit_id || x.unit_id || x.base_unit_id);
      const itemOpts = compactCatalog ? '<option value="">— اختر صنفاً —</option>' : ['<option value="">— اختر صنفاً —</option>'].concat(itemsList.map((x) => `<option value="${x.item_id}" data-unit="${x.default_unit_id || x.unit_id || x.base_unit_id || ''}">${escapeHtml(x.item_code)} — ${escapeHtml(x.item_name)}</option>`)).join('');
      const unitOpts = units.map((u) => `<option value="${u.unit_id}">${escapeHtml(u.unit_name)}</option>`).join('');

      const body = `
        <form id="newSiForm">
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:12px;">
            <div class="field"><label>العميل</label><select name="customer_id" class="select" required>${cuss.map((c) => `<option value="${c.customer_id}">${escapeHtml(c.customer_code)} — ${escapeHtml(c.customer_name)}</option>`).join('')}</select></div>
            <div class="field"><label>المخزن الصارف</label><select name="store_id" class="select" required>${stores.map((s) => `<option value="${s.store_id}">${escapeHtml(s.store_name)}</option>`).join('')}</select></div>
            <div class="field"><label>تاريخ الفاتورة</label><input name="invoice_date" type="date" class="input mono" value="${todayIso()}" required></div>
            <div class="field"><label>تاريخ الاستحقاق</label><input name="due_date" type="date" class="input mono"></div>
            <div class="field"><label>الضريبة</label><input name="tax_foreign" type="number" min="0" step="0.0001" class="input mono" value="0"></div>

            <div class="field"><label>طريقة التحصيل</label>
              <select name="payment_type" id="siPayType" class="select">
                <option value="CASH">نقدي (صندوق)</option>
                <option value="BANK">تحويل بنكي</option>
                <option value="CREDIT">آجل (ذمم عملاء)</option>
              </select>
            </div>
            <div class="field" id="siBoxW"><label>الصندوق</label><select name="cash_box_id" class="select">${boxes.map((b) => `<option value="${b.cash_box_id}">${escapeHtml(b.box_name)}</option>`).join('')}</select></div>
            <div class="field" id="siBnkW" style="display:none;"><label>البنك</label><select name="bank_account_id" class="select">${banks.map((b) => `<option value="${b.bank_account_id}">${escapeHtml(b.bank_name)}</option>`).join('')}</select></div>
            <div class="field"><label>العملة</label><select name="currency_id" id="siCurSel" class="select">${curs.map((c) => `<option value="${c.currency_id}" data-rate="${c.current_rate || 1}" ${c.is_base ? 'selected' : ''}>${escapeHtml(c.currency_code)}</option>`).join('')}</select></div>
            <div class="field"><label>سعر الصرف المعتمد (أساس لكل وحدة عملة)</label><input id="siRate" class="input mono" readonly value=""><button type="button" id="siRefreshRate" class="btn btn-sm">تحديث السعر</button></div>
            <div class="field"><label>الخصم بعملة المستند</label><input name="discount_foreign" id="siDisc" type="number" step="0.0001" min="0" class="input mono" value="0"></div>
          </div>

          ${window.ErpInputPro ? window.ErpInputPro.kbdBarHtml([{ key: 'Alt+N', label: 'إضافة صنف' }, { key: 'F2', label: 'اختيار الصنف' }, { key: 'Ctrl+Enter', label: 'ترحيل الفاتورة' }]) : ''}
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
            <strong>أصناف الفاتورة (جلب السعر آلياً + خصم مخزني + ترحيل الإيراد و COGS)</strong>
            <div class="toolbar-group"><button type="button" id="siPasteLnBtn" class="btn btn-sm">لصق من Excel</button><button type="button" id="siAddLnBtn" class="btn btn-sm">+ صنف</button></div>
          </div>
          <div class="table-wrap" style="margin-bottom:12px;">
            <table>
              <thead><tr><th>الصنف</th><th>الوحدة</th><th>الكمية</th><th>سعر البيع بعملة المستند</th><th>الإجمالي</th><th></th></tr></thead>
              <tbody id="siLinesBody"></tbody>
            </table>
          </div>

          <div style="display:flex;justify-content:space-between;align-items:center;padding:12px 14px;border-radius:12px;background:rgba(45,212,191,0.08);border:1px solid rgba(45,212,191,0.28);margin-bottom:14px;">
            <div>صافي فاتورة المبيعات: <strong id="siNetTot" class="mono" style="font-size:18px;color:var(--emerald);">0.00</strong></div>
            <div style="display:flex;gap:10px;">
              <button type="button" class="btn sls-m-close">إلغاء</button>
              <button type="submit" class="btn btn-primary">حفظ وترحيل الفاتورة</button>
            </div>
          </div>
        </form>`;

      const { bd } = openModal('إنشاء فاتورة مبيعات جديدة (تكامل مخزني + COGS + قيد محاسبي)', body, async (form, close) => {
        const fd = new FormData(form);
        if (!rateSnapshot || rateSnapshot.currency_id !== Number(fd.get('currency_id')) ||
            rateSnapshot.on_date !== String(fd.get('invoice_date'))) {
          throw new Error('سعر الصرف غير جاهز. حدّث السعر قبل الترحيل.');
        }
        const lines = [];
        for (const tr of Array.from(form.querySelectorAll('#siLinesBody tr'))) {
          const iid = Number(tr.querySelector('.si-it').value || 0);
          if (!iid) continue;
          const qtyInp = tr.querySelector('.si-qty');
          const prInp = tr.querySelector('.si-pr');
          const qty = window.ErpInputPro.requireFinancialDecimal(qtyInp, 3, 0.001, 'الكمية');
          const pr = window.ErpInputPro.requireFinancialDecimal(prInp, 4, 0, 'سعر البيع');
          if (!['quoted', 'manual'].includes(prInp.dataset.priceState) ||
              !prInp.value.trim() || !Number.isFinite(pr) || pr < 0) {
            throw new Error('أكمل السعر بعملة المستند أو أعد تأكيده بعد تغيير العملة أو التاريخ.');
          }
          if (qty <= 0) {
            if (window.ErpInputPro) window.ErpInputPro.setFieldError(qtyInp, 'يجب إدخال كمية أكبر من صفر.');
            throw new Error('يجب إدخال كمية أكبر من صفر لكل صنف.');
          }
          const minPr = Number(prInp.dataset.minPrice || 0);
          if (minPr > 0 && pr < minPr) {
            const msg = `السعر المدخل (${fmtNum(pr)}) أقل من الحد الأدنى المسموح (${fmtNum(minPr)}).`;
            if (window.ErpInputPro) window.ErpInputPro.setFieldError(prInp, msg);
            throw new Error(msg);
          }
          lines.push({
            item_id: iid,
            unit_id: Number(tr.querySelector('.si-un').value || 0),
            quantity: qty,
            unit_price_foreign: pr,
          });
        }
        if (!lines.length) throw new Error('يجب إضافة صنف واحد على الأقل للفاتورة.');
        const ptype = String(fd.get('payment_type') || 'CASH');
        const resp = await apiFetch('/api/sales/invoices', {
          method: 'POST',
          body: JSON.stringify({
            request_id: requestId,
            customer_id: Number(fd.get('customer_id')),
            store_id: Number(fd.get('store_id')),
            invoice_date: String(fd.get('invoice_date') || ''),
            due_date: fd.get('due_date') || null,
            tax_foreign: fd.get('tax_foreign') === '' || fd.get('tax_foreign') == null ? 0 : window.ErpInputPro.requireFinancialDecimal(form.querySelector('[name="tax_foreign"]'), 4, 0, 'الضريبة'),
            payment_type: ptype,
            cash_box_id: ptype === 'CASH' ? Number(fd.get('cash_box_id')) : null,
            bank_account_id: ptype === 'BANK' ? Number(fd.get('bank_account_id')) : null,
            currency_id: Number(fd.get('currency_id')),
            exchange_rate: rateSnapshot.exchange_rate,
            discount_foreign: fd.get('discount_foreign') === '' || fd.get('discount_foreign') == null ? 0 : window.ErpInputPro.requireFinancialDecimal(form.querySelector('[name="discount_foreign"]'), 4, 0, 'الخصم'),
            lines,
          }),
        });
        toast(`تم ترحيل فاتورة المبيعات ${resp.invoice ? resp.invoice.invoice_no : ''} بنجاح.`, 'success');
        close();
        load();
      }, 960);

      const pSel = bd.querySelector('#siPayType');
      pSel.addEventListener('change', () => {
        bd.querySelector('#siBoxW').style.display = pSel.value === 'CASH' ? 'block' : 'none';
        bd.querySelector('#siBnkW').style.display = pSel.value === 'BANK' ? 'block' : 'none';
      });
      const recalc = () => {
        const rows = Array.from(bd.querySelectorAll('#siLinesBody tr'));
        const data = rows.map(tr => tr.querySelector('.si-it').value ? {
          qty: tr.querySelector('.si-qty').value, price: tr.querySelector('.si-pr').value
        } : null);
        const totals = window.ErpInputPro.invoicePreview(data,
          bd.querySelector('#siDisc').value, bd.querySelector('[name=tax_foreign]').value);
        rows.forEach((tr, i) => { tr.querySelector('.si-lt').textContent = totals.lines[i]; });
        bd.querySelector('#siNetTot').textContent = totals.net;
      };
      bd.querySelector('[name=tax_foreign]').addEventListener('input', recalc);
      bd.querySelector('#siDisc').addEventListener('input', recalc);

      const curSel = bd.querySelector('#siCurSel');
      const dateInp = bd.querySelector('[name=invoice_date]');
      const rateInp = bd.querySelector('#siRate');
      const refreshRate = async () => {
        const version = ++rateVersion;
        rateSnapshot = null;
        rateInp.value = '';
        for (const refresh of refreshRows) refresh(false);
        try {
          const data = await apiFetch(`/api/sales/invoice-rate?currency_id=${encodeURIComponent(curSel.value)}&on_date=${encodeURIComponent(dateInp.value)}`);
          if (version !== rateVersion || !bd.isConnected) return;
          if (!(Number(data.exchange_rate) > 0)) throw new Error('سعر الصرف غير صالح.');
          rateSnapshot = data;
          rateInp.value = String(data.exchange_rate);
          for (const refresh of refreshRows) refresh(true);
        } catch (err) {
          if (version === rateVersion && bd.isConnected) toast(err.message || 'تعذّر جلب سعر الصرف.', 'error');
        }
      };
      curSel.addEventListener('change', refreshRate);
      dateInp.addEventListener('change', refreshRate);
      bd.querySelector('#siRefreshRate').addEventListener('click', refreshRate);

      const addRow = () => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
          <td><select class="select si-it" style="min-width:190px;">${itemOpts}</select></td>
          <td><select class="select si-un" style="min-width:110px;">${unitOpts}</select></td>
          <td><input type="number" step="0.001" min="0.001" class="input mono si-qty" value="1" style="width:90px;"></td>
          <td><input type="number" step="0.0001" min="0" class="input mono si-pr" value="" style="width:105px;"></td>
          <td class="mono si-lt">0.00</td>
          <td><button type="button" class="btn btn-sm btn-danger si-rm">✕</button></td>`;
        const itSel = tr.querySelector('.si-it');
        if (compactCatalog) compactCatalog.attach(itSel);
        const unSel = tr.querySelector('.si-un');
        const prInp = tr.querySelector('.si-pr');
        let priceVersion = 0;
        let manualPrice = false;
        const mark = (state, message = '') => {
          prInp.dataset.priceState = state;
          prInp.title = message;
          prInp.setAttribute('aria-invalid', ['quoted','manual'].includes(state) ? 'false' : 'true');
        };
        const fetchPrice = async () => {
          const version = ++priceVersion;
          const iid = Number(itSel.value || 0);
          const uid = Number(unSel.value || 0);
          const snapshot = rateSnapshot;
          prInp.value = '';
          mark('pending', 'جلب السعر بعملة المستند');
          recalc();
          if (!iid || !uid || !snapshot) return;
          try {
            const p = await apiFetch(`/api/sales/prices/resolve?item_id=${iid}&unit_id=${uid}&currency_id=${snapshot.currency_id}&on_date=${encodeURIComponent(snapshot.on_date)}`);
            if (version !== priceVersion || !tr.isConnected || snapshot !== rateSnapshot) return;
            if (Number(p.exchange_rate) !== Number(snapshot.exchange_rate)) {
              mark('stale', 'تغير سعر الصرف؛ حدّثه قبل الترحيل.');
              toast('تغير سعر الصرف أثناء الإدخال. حدّث السعر.', 'error');
              return;
            }
            if (p.sale_price_foreign != null && Number(p.sale_price_foreign) > 0) {
              prInp.value = String(p.sale_price_foreign);
              mark('quoted');
              recalc();
              if (p.below_cost_warning) toast('⚠️ تنبيه: سعر البيع أقل من متوسط التكلفة (WAC) لهذا الصنف.', 'error');
            } else {
              mark('missing', 'لا يوجد سعر صالح؛ أدخل سعر المستند يدوياً.');
            }
          } catch (err) {
            if (version === priceVersion && tr.isConnected) {
              mark('missing', 'تعذّر جلب السعر؛ أدخله يدوياً أو حدّث السعر.');
              toast(err.message || 'تعذّر جلب السعر.', 'error');
            }
          }
        };
        const refresh = (ready) => {
          ++priceVersion;
          if (manualPrice) {
            mark('unconfirmed', 'أعد تأكيد السعر اليدوي بعملة المستند الحالية.');
            return;
          }
          if (ready) fetchPrice();
          else { prInp.value = ''; mark('pending'); recalc(); }
        };
        refreshRows.add(refresh);
        itSel.addEventListener('change', () => {
          const opt = itSel.options[itSel.selectedIndex];
          const bu = opt ? opt.getAttribute('data-unit') : '';
          if (bu) unSel.value = bu;
          manualPrice = false;
          fetchPrice();
        });
        unSel.addEventListener('change', () => { manualPrice = false; fetchPrice(); });
        tr.querySelector('.si-qty').addEventListener('input', recalc);
        prInp.addEventListener('input', () => {
          ++priceVersion;
          manualPrice = true;
          mark(rateSnapshot && prInp.value.trim() !== '' ? 'manual' : 'unconfirmed');
          recalc();
        });
        tr.querySelector('.si-rm').addEventListener('click', () => {
          ++priceVersion;
          refreshRows.delete(refresh);
          tr.remove(); recalc();
        });
        bd.querySelector('#siLinesBody').appendChild(tr);
        return tr;
      };
      addRow();
      refreshRate();
      bd.querySelector('#siAddLnBtn').addEventListener('click', addRow);
      window.ErpInputPro.attachInvoicePaste({
        button:bd.querySelector('#siPasteLnBtn'),root:bd,items:itemsList,units,unitOf:x=>x.default_unit_id || x.unit_id || x.base_unit_id,
        canApply:()=>!!rateSnapshot && rateSnapshot.currency_id===Number(curSel.value) && rateSnapshot.on_date===dateInp.value,
        addRows: rows=>{
          for(const row of rows) {
            const tr=addRow();
            const select=tr.querySelector('.si-it'), id=String(row.item.item_id);
            if(!Array.from(select.options).some(opt=>opt.value===id)){
              const option=new Option(String(row.item.item_code)+' — '+String(row.item.item_name),id);
              option.dataset.unit=String(row.unit.unit_id);
              select.appendChild(option);
            }
            select.value=id;
            tr.querySelector('.si-un').value=String(row.unit.unit_id);
            tr.querySelector('.si-qty').value=String(row.qty);
            const price=tr.querySelector('.si-pr');
            price.value=String(row.price);
            price.dispatchEvent(new Event('input',{bubbles:true}));
          }
          recalc();
        }
      });
      if (window.ErpInputPro) {
        window.ErpInputPro.bindShortcuts(bd, {
          onAltN: () => addRow(),
          onF2: () => {
            const sels = bd.querySelectorAll('#siLinesBody .si-it');
            if (sels.length) {
              const last = sels[sels.length - 1];
              (last.parentElement.querySelector('.invoice-item-search') || last).focus();
            }
          },
        });
      }
    }

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'siSearch');
      let _snap = null;
      if (activeTab === 'prices') {
        const [prRes, itRes, unRes] = await Promise.all([
          apiFetch('/api/sales/prices'),
          window.loadInvoiceItems(apiFetch),
          apiFetch('/api/master/units'),
        ]);
        const prices = prRes.items || [];
        const itemsList = itRes.items || [];
        const units = unRes.items || [];
        container.innerHTML = `
          <div class="panel section-card">
            <div class="toolbar">
              <div class="erp-subtabs">
                <button type="button" id="siTabInv" class="erp-subtab">🧾 فواتير المبيعات</button>
                <button type="button" id="siTabPr" class="erp-subtab active">🏷️ قائمة الأسعار متعددة الوحدات</button>
              </div>
              <div class="toolbar-group">
                ${item.can_edit ? '<button type="button" id="addPriceBtn" class="btn btn-primary">+ تحديد سعر صنف/وحدة</button>' : ''}
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>كود الصنف</th><th>اسم الصنف</th><th>الوحدة</th><th>سعر البيع (أساسي)</th><th>الحد الأدنى للسعر</th></tr></thead>
                <tbody>
                  ${prices.map((p) => `
                    <tr>
                      <td class="mono">${escapeHtml(p.item_code)}</td>
                      <td style="font-weight:700;">${escapeHtml(p.item_name)}</td>
                      <td>${escapeHtml(p.unit_name)}</td>
                      <td class="mono" style="font-weight:700;color:var(--emerald);">${fmtNum(p.sale_price_base)}</td>
                      <td class="mono">${fmtNum(p.min_price_base)}</td>
                    </tr>`).join('') || '<tr><td colspan="5" style="text-align:center;color:var(--muted);padding:20px;">لم تُسجّل أسعار مخصصة بعد — يمكنك إضافة سعر للوحدة الأساسية وسيُحسب تلقائياً للوحدات الكبرى بمعامل التحويل!</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>`;

        const apBtn = document.getElementById('addPriceBtn');
        if (apBtn) {
          apBtn.addEventListener('click', () => {
            openModal('تحديد سعر بيع لصنف / وحدة', `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>الصنف</label><select name="item_id" class="select" required>${itemsList.map((x) => `<option value="${x.item_id}">${escapeHtml(x.item_code)} — ${escapeHtml(x.item_name)}</option>`).join('')}</select></div>
                  <div class="field"><label>الوحدة</label><select name="unit_id" class="select" required>${units.map((u) => `<option value="${u.unit_id}">${escapeHtml(u.unit_name)}</option>`).join('')}</select></div>
                  <div class="field"><label>سعر البيع بالعملة الأساسية</label><input name="sale_price_base" type="number" step="0.0001" min="0" class="input mono" required></div>
                  <div class="field"><label>الحد الأدنى المسموح (اختياري)</label><input name="min_price_base" type="number" step="0.0001" min="0" class="input mono" value="0"></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:14px;">
                  <button type="button" class="btn sls-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ السعر</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              await apiFetch('/api/sales/prices', {
                method: 'POST',
                body: JSON.stringify({
                  item_id: Number(fd.get('item_id')), unit_id: Number(fd.get('unit_id')),
                  sale_price_base: Number(fd.get('sale_price_base')), min_price_base: Number(fd.get('min_price_base') || 0), pricing_currency_id: fd.get('pricing_currency_id') ? Number(fd.get('pricing_currency_id')) : null, pricing_unit_price: fd.get('pricing_unit_price') ? Number(fd.get('pricing_unit_price')) : null,
                }),
              });
              toast('تم حفظ السعر بنجاح.', 'success');
              close();
              load();
            }, 600);
          });
        }
      } else {
        const qs = new URLSearchParams({ status_filter: statusFilter, search, page: String(page), page_size: String(pageSize) });
        const data = await apiFetch(`/api/sales/invoices?${qs.toString()}`);
        const rows = data.items || [];
        if (currentSearch && !currentSearch()) return;
        _snap = window.captureInputFocus?.();
        container.innerHTML = `
          <div class="panel section-card">
            <div class="toolbar">
              <div class="toolbar-group" style="flex-wrap:wrap;">
                <div class="erp-subtabs">
                  <button type="button" id="siTabInv" class="erp-subtab active">🧾 فواتير المبيعات (${data.total_count || 0})</button>
                  <button type="button" id="siTabPr" class="erp-subtab">🏷️ قائمة الأسعار</button>
                </div>
                <input id="siSearch" class="input" style="width:200px;" placeholder="بحث برقم الفاتورة أو العميل..." value="${escapeHtml(search)}">
                <select id="siStFlt" class="select" style="width:130px;">
                  <option value="">كل الحالات</option>
                  <option value="POSTED" ${statusFilter === 'POSTED' ? 'selected' : ''}>مرحّلة</option>
                  <option value="CANCELLED" ${statusFilter === 'CANCELLED' ? 'selected' : ''}>ملغاة</option>
                </select>
              </div>
              <div class="toolbar-group">
                ${item.can_add ? '<button id="addSiBtn" type="button" class="btn btn-primary">+ فاتورة مبيعات جديدة</button>' : ''}
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>رقم الفاتورة</th><th>التاريخ</th><th>العميل</th><th>التحصيل</th><th>الصافي</th><th>التكلفة (COGS)</th><th>مجمل الربح</th><th>الحالة</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${rows.map((r) => `
                    <tr>
                      <td class="mono" style="font-weight:700;">${escapeHtml(r.invoice_no)}</td>
                      <td class="mono">${escapeHtml(r.invoice_date)}</td>
                      <td>${escapeHtml(r.customer_name)}</td>
                      <td>${escapeHtml(r.payment_type_ar)}</td>
                      <td class="mono" style="font-weight:700;">${fmtNum(r.net_total_base)}</td>
                      <td class="mono" style="color:var(--amber);">${fmtNum(r.total_cogs_base)}</td>
                      <td class="mono" style="font-weight:700;color:var(--emerald);">${fmtNum(r.gross_profit_base)}</td>
                      <td><span class="pill ${r.status === 'POSTED' ? 'pill-ok' : 'pill-out'}">${escapeHtml(r.status_ar)}</span></td>
                      <td><button type="button" class="btn btn-sm si-view-btn" data-id="${r.invoice_id}">👁️ تفاصيل</button></td>
                    </tr>`).join('') || '<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:24px;">لا توجد فواتير مبيعات مسجلة بعد.</td></tr>'}
                </tbody>
              </table>
            </div>
            <div id="siPagerMount" style="margin-top:12px;"></div>
          </div>`;

        if (window.PagerPro) {
          window.PagerPro.render(document.getElementById('siPagerMount'), {
            page: data.page || 1,
            pageSize,
            totalPages: data.total_pages || Math.max(1, Math.ceil((data.total_count || rows.length) / pageSize)),
            totalCount: data.total_count || rows.length,
            storageKey: 'erp_pager_si',
            onChange: (p, size) => { page = p; pageSize = size; load(); },
          });
        }

        const sEl = document.getElementById('siSearch');
        const runS = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; page = 1; load(); }, 280) : ((v) => { search = v; page = 1; load(); });
        window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(sEl, runS) : sEl.addEventListener('input', (e) => runS(e.target.value));
        document.getElementById('siStFlt').addEventListener('change', (e) => { statusFilter = e.target.value; page = 1; load(); });
        if (_snap && window.restoreInputFocus) window.restoreInputFocus(_snap);
        const addBtn = document.getElementById('addSiBtn');
        if (addBtn) addBtn.addEventListener('click', openCreateSalesModal);
        container.querySelectorAll('.si-view-btn').forEach((b) => b.addEventListener('click', () => openInvoiceDetailModal(Number(b.dataset.id))));
      }

      document.getElementById('siTabInv').addEventListener('click', () => { activeTab = 'invoices'; load(); });
      document.getElementById('siTabPr').addEventListener('click', () => { activeTab = 'prices'; load(); });
    }

    await load();
  }

  // ==========================================================
  // 3. QUICK POS (شاشة البيع السريع — كاشير اختياري)
  // ==========================================================
  // FIFO accepts every Enter event independently. No debounce on actual scans.
  function createPosScanQueue(process, changed, failed, limit = 256) {
    const queue = [];
    let running = false;
    let current = 0;
    const pending = () => queue.length + current;
    async function drain() {
      if (running) return;
      running = true;
      try {
        while (queue.length) {
          const event = queue.shift();
          current = 1;
          changed(pending());
          try { await process(event); }
          catch (error) { failed(error, event); }
          finally { current = 0; changed(pending()); }
        }
      } finally { running = false; }
    }
    return { pending, enqueue(event) {
      if (pending() >= limit) return false;
      queue.push(event);
      changed(pending());
      void drain();
      return true;
    }};
  }

  async function renderQuickPOS(item, container, ctx) {
    const { apiFetch, escapeHtml, actorId } = ctx;
    const [cusRes, stRes, itRes, unRes, pilotRes] = await Promise.all([
      apiFetch('/api/sales/customers'),
      apiFetch('/api/master/stores'),
      apiFetch('/api/sales/pos-search?limit=40'),
      apiFetch('/api/master/units'),
      apiFetch('/api/sales/pos/workspace').catch(()=>({enabled:false})),
    ]);
    const cuss = cusRes.items || [];
    const stores = (stRes.items || []).filter((s) => s.is_leaf && s.is_active);
    let itemsList = itRes.items || [];
    const defaultUnitId = (unRes.items && unRes.items[0]) ? unRes.items[0].unit_id : 1;
    let cart = [];
    let pilot = pilotRes || {enabled:false};
    let activeDraft = null, pendingClaim = null, pendingReview = null, pendingHold = null;
    let pilotBusy = false;
    let draftEditing=false, draftEditUncertain=false;
    const draftTicketKey='moit.pos.draft.ticket.v20.'+String(actorId);
    const rememberDraftTicket=t=>{sessionStorage.setItem(draftTicketKey,JSON.stringify(t));};
    const readDraftTicket=()=>{try {const t=JSON.parse(sessionStorage.getItem(draftTicketKey)||'null');return t&&pilot.enabled&&typeof t.shift_id==='string'&&typeof t.draft_id==='string'?t:null;}catch(_){return null;}};
    const clearDraftTicket=()=>sessionStorage.removeItem(draftTicketKey);
    const unresolvedDraftTicket=()=>!!readDraftTicket()&&!activeDraft;
    let shiftHistory = null, selectedShiftReport = null;
    let mixedQuote = null;
    const mixedEnabled = () => !!pilot.shift && (pilot.payment_methods || []).includes('MIXED');
    let openId = window.newPostingId(), closeId = window.newPostingId();
    const pilotRoot = '/api/sales/pos/shifts';
    const shiftPath = () => pilotRoot+'/'+encodeURIComponent(pilot.shift.shift_id);
    const postJson = (url,body) => apiFetch(url,{method:'POST',body:JSON.stringify(body)});
    async function refreshPilot() {
      const next=await apiFetch('/api/sales/pos/workspace');
      if (!next.enabled) throw Error('توقف مسار الورديات التجريبي.');
      pilot=next;
    }
    function invoiceBody(payType) {
      return {request_id:requestId,invoice_date:todayIso(),
        customer_id:Number(container.querySelector('#posCus').value),
        store_id:Number(container.querySelector('#posStore').value),
        payment_type:payType,is_pos:true,notes:'نقطة البيع السريعة (POS)',
        lines:cart.map(c=>({item_id:c.item_id,unit_id:c.unit_id,quantity:c.qty,unit_price_foreign:c.price}))};
    }
    function pilotConfirmed() {
      activeDraft=null; pendingClaim=null; pendingReview=null; pendingHold=null; mixedQuote=null;draftEditing=false;draftEditUncertain=false;
      try{clearDraftTicket();}catch(_){}
      if (pilot.enabled) void refreshPilot().then(()=>{if(isCurrent()&&!paying)renderPos();}).catch(()=>{});
    }
    let confirmedPosInvoiceId = null;
    let filterText = '';
    let scanCompleted = 0;
    let scanFailed = 0;
    let lastFailedCode = '';
    const viewToken = {};
    container._moitPosView = viewToken;
    const isCurrent = () => container.isConnected && container._moitPosView === viewToken &&
      !!container.querySelector('#posSearch');

    let requestId = window.newPostingId();
    let paying = false;
    let outcomeUnknown = false;
    const pendingKey = 'moit.pos.pending.v192.' + String(actorId);
    let pendingStorageReady = Number.isInteger(Number(actorId)) && Number(actorId) > 0;
    try {
      const pending = sessionStorage.getItem(pendingKey);
      if (pending) {
        if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(pending)) throw Error('invalid pending ID');
        requestId = pending;
        outcomeUnknown = true;
      }
    } catch (_) { pendingStorageReady = false; }
    function rememberPending() {
      if (!pendingStorageReady) throw Error('تعذر تأمين معرف طلب البيع.');
      const pending = sessionStorage.getItem(pendingKey);
      if (pending && pending !== requestId) throw Error('يوجد طلب بيع سابق غير مؤكد.');
      sessionStorage.setItem(pendingKey, requestId);
      if (sessionStorage.getItem(pendingKey) !== requestId) throw Error('تعذر حفظ معرف الطلب.');
    }
    function clearPending() {
      if (sessionStorage.getItem(pendingKey) === requestId) sessionStorage.removeItem(pendingKey);
    }
    let searchSequence = 0;
    let renderVersion = 0;
    async function lookup(text) {
      const first=await apiFetch(`/api/sales/pos-search?search=${encodeURIComponent(text)}&limit=40`);
      if((first.items||[]).length||!text.trim())return first.items||[];
      return (await apiFetch(`/api/sales/pos-search?search=${encodeURIComponent(text)}&contains=true&limit=40`)).items||[];
    }
    async function addItem(it, deferRender = false, stillCurrent = () => true) {
      if (paying || outcomeUnknown) return;
      if (container.querySelector('.pos-c-qty:invalid, .pos-c-pr:invalid')) throw Error('صحح المدخلات الحالية أولاً.');
      const uid = it.barcode_unit_id || it.default_unit_id || it.unit_id || it.base_unit_id || defaultUnitId;
      const price = await apiFetch(`/api/sales/prices/resolve?item_id=${it.item_id}&unit_id=${uid}`);
      if (price.source === 'MANUAL' || price.sale_price_base == null || !Number.isFinite(Number(price.sale_price_base))) {
        throw new Error('السعر غير متوفر. أدخل سعر الصنف في شاشة التسعير أولاً.');
      }
      if (paying || outcomeUnknown || !stillCurrent()) return false;
      const existing = cart.find(c => c.item_id === it.item_id && c.unit_id === uid);
      if (existing) {
        const next = Math.round(existing.qty * 1000) + 1000;
        if (!Number.isSafeInteger(next)) throw Error('الكمية تتجاوز الحد الآمن.');
        existing.qty = next / 1000;
      } else cart.push({item_id:it.item_id, item_name:it.item_name, unit_id:uid, unit_name:it.unit_name || String(uid), qty:1, price:Number(price.sale_price_base)});
      if (!deferRender) {
        filterText = '';
        renderPos();
        container.querySelector('#posSearch')?.focus();
      }
      return true;
    }
    function applyConfirmedInvoice(inv) {
      if (!inv || inv.status !== 'POSTED' || !inv.invoice_id || !inv.invoice_no) return false;
      clearPending();
      confirmedPosInvoiceId = inv.invoice_id;
      outcomeUnknown = false;
      requestId = window.newPostingId();
      cart = [];
      scanCompleted = scanFailed = 0;
      lastFailedCode = '';
      if (typeof pilotConfirmed === 'function') pilotConfirmed();
      toast(`تم إصدار فاتورة البيع السريع ${inv.invoice_no} بنجاح.`, 'success');
      return true;
    }
    async function reconcilePos() {
      if (paying || !outcomeUnknown) return;
      paying = true;
      try {
        const result = await apiFetch(`/api/sales/invoices/request-status/${encodeURIComponent(requestId)}`);
        if (result.state === 'COMMITTED' && applyConfirmedInvoice(result.invoice)) return;
        toast('نتيجة العملية غير مؤكدة — لا تعِد الدفع. راجع حالة الطلب لاحقاً.', 'error');
      } catch (_) {
        toast('تعذر التحقق من نتيجة العملية. لا تعِد الدفع.', 'error');
      } finally {
        paying = false;
        if (container.isConnected && container.querySelector('#posSearch')) renderPos();
      }
    }
    const scanQueue = createPosScanQueue(async event => {
      if (!isCurrent() || paying || outcomeUnknown || pilotBusy || activeDraft || pendingHold || unresolvedDraftTicket() || (pilot.enabled&&!pilot.shift)) throw Error('انتهت جلسة الإدخال الحالية.');
      const exact = event.item || (await apiFetch(`/api/sales/pos-item/${encodeURIComponent(event.code)}`)).item;
      if (!isCurrent()) throw Error('انتهت جلسة الإدخال الحالية.');
      if (!await addItem(exact, true, isCurrent)) throw Error('توقفت جلسة الإدخال.');
      scanCompleted++;
    }, count => {
      if (!isCurrent()) return;
      container.dataset.posDirty = (cart.length || count) ? '1' : '0';
      const status = container.querySelector('#posScanStatus');
      if (status) status.textContent = 'معلقة: ' + count + ' | مضافة: ' + scanCompleted + ' | مرفوضة: ' + scanFailed + (lastFailedCode ? ' | آخر رفض: ' + lastFailedCode : '');
      container.querySelectorAll('#posPayCash, #posPayBank, #posPayMixed, #posClear, #posStore, #posCus, .pos-c-qty, .pos-c-pr, .pos-c-rm').forEach(el => {
        el.disabled = !!count || paying || outcomeUnknown;
      });
      if (!count) {
        const search = container.querySelector('#posSearch');
        const focused = document.activeElement === search;
        filterText = search?.value || '';
        renderPos();
        if (focused) container.querySelector('#posSearch')?.focus();
      }
    }, (err,event) => {
      scanFailed++;
      lastFailedCode = event.code || event.item?.item_code || '';
      if (isCurrent()) toast((event.code ? event.code + ': ' : '') + arErr(err,'تعذر إضافة الصنف.'),'error');
    });
    function mixedPanel() {
      if (!mixedQuote) return '';
      return `<div class="panel section-card" style="margin-bottom:12px;">
        <h4>توزيع الدفع — العملة الأساسية</h4>
        <p>صافي الفاتورة من الخادم: <strong class="mono">${escapeHtml(mixedQuote.quote.net_base)}</strong> | الضريبة: ${escapeHtml(mixedQuote.quote.vat_foreign)}</p>
        <div class="form-grid-2">
          <div class="field"><label>النقد المخصص</label><input id="posMixCash" class="input mono" inputmode="decimal" value="0"></div>
          <div class="field"><label>البنك المخصص</label><input id="posMixBank" class="input mono" inputmode="decimal" value="0"></div>
          <div class="field"><label>الحساب البنكي</label><select id="posMixBankId" class="select"><option value="">اختر</option>${(pilot.banks||[]).map(b=>`<option value="${b.bank_account_id}">${escapeHtml(b.bank_name)}</option>`).join('')}</select></div>
          <div class="field"><label>النقد المستلم</label><input id="posMixReceived" class="input mono" inputmode="decimal" value="0"></div>
        </div>
        <p id="posMixResult" role="status"></p>
        <p>المبلغ المتبقي يُسجل آجلًا على العميل المختار. التحصيل البنكي يحتاج تحققًا خارج النظام؛ التسجيل لا يثبت وصول التحويل.</p>
        <button type="button" id="posMixConfirm" class="btn btn-primary" disabled>تأكيد وترحيل</button>
        <button type="button" id="posMixHold" class="btn" disabled>تعليق الفاتورة المختلطة دون ترحيل</button>
        <button type="button" id="posMixCancel" class="btn">إلغاء توزيع الدفع</button>
      </div>`;
    }
    function shiftReportPanel() {
      const report=selectedShiftReport;
      return `<div class="panel section-card" style="margin-bottom:14px;">
        <div class="toolbar"><button type="button" id="posShiftHistory" class="btn">سجل الورديات</button></div>
        ${shiftHistory?`<div class="table-wrap"><table><thead><tr><th>تاريخ الوردية</th><th>الجهاز</th><th>الحالة</th><th>الإجراء</th></tr></thead><tbody>
          ${shiftHistory.map((s,i)=>`<tr><td>${escapeHtml(String(s.business_date))}</td><td>${escapeHtml(s.device_label)}</td><td>${s.status==='CLOSED'?'مغلقة':'مفتوحة'}</td><td><button type="button" class="btn btn-sm pos-shift-report" data-idx="${i}">التقرير</button></td></tr>`).join('')||'<tr><td colspan="4">لا توجد ورديات</td></tr>'}</tbody></table></div>`:''}
        ${report?`<h4>تقرير الوردية — ${escapeHtml(String(report.shift.business_date))}</h4>
          <p>المستندات حسب حالتها الحالية؛ المرتجعات منسوبة لوردية البيع الأصلي لا لوقت الرد. ليست صافي النقد عند الإغلاق.</p>
          <div class="table-wrap"><table><tbody>
          ${[['الفواتير المرحلة',report.posted_count],['الملغاة',report.cancelled_count],['المبيعات النقدية الأصلية',report.cash_sales_gross],['المبيعات البنكية الأصلية',report.bank_sales_gross],['المبيعات الآجلة الأصلية',report.credit_sales_gross],['إجمالي المبيعات المرحلة',report.gross_posted_sales],['عدد المرتجعات المنسوبة للفواتير',report.attributed_return_count],['قيمة المرتجعات المنسوبة للفواتير',report.attributed_return_total],['الصافي الحالي بعد المرتجعات المنسوبة للفواتير',report.attributed_net_sales],['النقد الافتتاحي',report.shift.opening_count],['النقد المتوقع عند الإغلاق',report.shift.expected_cash],['النقد المعدود',report.shift.counted_cash],['فرق الإغلاق',report.shift.difference],['سبب الفرق',report.shift.difference_reason]].map(([k,v])=>`<tr><th>${k}</th><td class="mono">${escapeHtml(v==null?'غير مسجل':String(v))}</td></tr>`).join('')}
          </tbody></table></div><p>المبلغ البنكي مسجل محاسبياً، ولم يتم تأكيده مصرفياً.</p>`:''}
        </div>`;
    }
    function pilotPanel() {
      if (!pilot.enabled) return '';
      if (!pilot.shift) return `<div class="panel section-card" style="margin-bottom:14px;">
        <h3>وردية الكاشير — مسار تجريبي (نقد / العملة الأساسية)</h3>
        <div class="form-grid-2">
        <div class="field"><label>الفرع / المخزن / الصندوق</label><select id="posShiftScope" class="select">${pilot.scopes.map((s,i)=>`<option value="${i}">${escapeHtml(s.branch_name+' / '+s.store_name+' / '+s.box_name+' ('+s.currency_code+')')}</option>`).join('')}</select></div>
        <div class="field"><label>اسم جهاز الكاشير</label><input id="posDeviceLabel" class="input" maxlength="80" value="POS"></div>
        <div class="field"><label>النقد الافتتاحي المعدود</label><input id="posOpeningCount" class="input mono" inputmode="decimal" placeholder="0.0000"></div>
        </div><button type="button" id="posOpenShift" class="btn btn-primary">فتح وردية</button>${readDraftTicket()?'<button type="button" id="posRecoverClosedDraft" class="btn">تحقق من المسودة السابقة</button>':''}</div>`;
      const shift=pilot.shift,scope=pilot.scopes.find(s=>s.branch_id===shift.branch_id&&s.store_id===shift.store_id&&s.cash_box_id===shift.cash_box_id);
      return `<div class="panel section-card" style="margin-bottom:14px;">
        <h3>وردية مفتوحة — ${escapeHtml(scope?.box_name || String(shift.cash_box_id))}</h3>
        <p>المخزن: ${escapeHtml(scope?.store_name || String(shift.store_id))} | افتتاحي: ${escapeHtml(String(shift.opening_count))} | الجهاز: ${escapeHtml(shift.device_label)}</p>
        <div class="toolbar"><button type="button" id="posHoldDraft" class="btn">${pendingHold?'إعادة التحقق من تعليق السلة':'تعليق الفاتورة'}</button>
        <button type="button" id="posRefreshDrafts" class="btn">تحديث المعلقات</button>
        ${activeDraft?`<button type="button" id="posReleaseDraft" class="btn">إعادة تعليق المستأنفة</button>`:''}</div>
        ${activeDraft?'<p role="status">مسودة مستأنفة حصرياً؛ التعديل يتطلب حفظ مراجعة جديدة قبل الترحيل.</p>':''}
        ${activeDraft?.payload?.payment_type==='MIXED'? `<p role="status">تخصيصات الدفع المحفوظة — لم تُرحّل ولم يُؤكَّد التحصيل البنكي.</p><ul>${(activeDraft.payload.payments||[]).map(r=>`<li>${escapeHtml(({CASH:'نقد',BANK:'بنك',CREDIT:'آجل'})[r.method]||r.method)}: ${escapeHtml(String(r.amount))} | المرجع: ${escapeHtml(String(r.target_id))}</li>`).join('')}</ul><p>النقد المستلم المخطط: ${escapeHtml(String(activeDraft.payload.cash_received))} | لتغيير التخصيص ألغ المسودة وأعد إعدادها.</p>`:''}
        ${activeDraft&&activeDraft.payload.payment_type!=='MIXED'&&pilot.can_edit_draft&&!draftEditing&&!draftEditUncertain?'<button id="posEditDraft" type="button" class="btn">تعديل الكميات والأسعار</button>':''}
        ${readDraftTicket()?'<button id="posRecoverDraftTicket" type="button" class="btn">تحقق من حجز المسودة المحفوظ</button>':''}
        ${draftEditUncertain?'<p role="alert">نتيجة التعديل غير مؤكدة؛ تحقق من الحجز قبل الترحيل أو أي تعديل.</p>':''}
        ${draftEditing&&activeDraft?`<div class="table-wrap"><table><thead><tr><th>الصنف</th><th>الكمية (صفر للإزالة)</th><th>السعر</th></tr></thead><tbody>${activeDraft.payload.lines.map((ln,i)=>`<tr><td>${escapeHtml(cart.find(c=>c.item_id===ln.item_id&&c.unit_id===ln.unit_id)?.item_name||String(ln.item_id))}</td><td><input class="input pos-edit-qty" data-i="${i}" inputmode="decimal" value="${escapeHtml(String(ln.quantity))}"></td><td><input class="input pos-edit-price" data-i="${i}" inputmode="decimal" value="${escapeHtml(String(ln.unit_price_foreign))}"></td></tr>`).join('')}</tbody></table><button id="posSaveDraftEdit" type="button" class="btn btn-primary">حفظ التعديل</button><button id="posCancelDraftEdit" type="button" class="btn">إلغاء التعديل</button></div>`:''}
        ${pendingReview?`<div><strong>تغيرت بيانات المسودة؛ راجع القيم قبل الاستئناف:</strong><pre style="max-height:220px;overflow:auto;white-space:pre-wrap;">${escapeHtml(JSON.stringify({previous:pendingReview.previous,current:pendingReview.current},null,2))}</pre><button type="button" id="posAcceptReview" class="btn btn-primary">أوافق على المراجعة مع إبقاء سعر المسودة</button><button type="button" id="posCancelReview" class="btn">إلغاء المراجعة</button></div>`:''}
        <div class="table-wrap"><table><thead><tr><th>معرف المسودة</th><th>الحالة</th><th>الإجراء</th></tr></thead><tbody>
        ${pilot.drafts.map((d,i)=>`<tr><td class="mono">${escapeHtml(d.draft_id.slice(0,8))}</td><td>${d.status==='CLAIMED'?'مستأنفة':'معلقة'}</td><td>
        ${d.status==='SUSPENDED'?`<button type="button" class="btn btn-sm pos-claim" data-idx="${i}">استئناف</button>`:''}
        ${d.status==='CLAIMED'&&pilot.can_recover&&activeDraft?.draft_id!==d.draft_id?`<button type="button" class="btn btn-sm pos-recover" data-idx="${i}">استرداد الحجز</button>`:''}
        ${d.status==='SUSPENDED'||activeDraft?.draft_id===d.draft_id?`<button type="button" class="btn btn-sm btn-danger pos-discard" data-idx="${i}">إلغاء</button>`:''}
        </td></tr>`).join('')||'<tr><td colspan="3">لا توجد مسودات معلقة</td></tr>'}</tbody></table></div>
        <div class="field"><label>سبب الإلغاء أو استرداد الحجز / فرق الإغلاق (إن وجد)</label><input id="posActionReason" class="input" maxlength="400"></div>
        <div class="toolbar"><button type="button" id="posPreviewClose" class="btn">معاينة النقد المتوقع</button><input id="posCountedCash" class="input mono" inputmode="decimal" placeholder="النقد المعدود"><button type="button" id="posCloseShift" class="btn">إغلاق الوردية</button></div>
        <p id="posExpectedCash" role="status"></p></div>`;
    }
    let unbindPosShortcuts = null;
    // Navigation replaces the whole view. Release its document listener even
    // when the operator only uses the mouse and never presses another key.
    const releasePosShortcuts = () => {
      if (unbindPosShortcuts) { unbindPosShortcuts(); unbindPosShortcuts = null; }
    };
    ctx.signal?.addEventListener('abort', releasePosShortcuts, { once: true });
    function renderPos() {
      if (ctx.signal?.aborted) return;
      container.dataset.posDirty = (cart.length || scanQueue.pending()) ? '1' : '0';
      releasePosShortcuts();
      const prevStore = container.querySelector('#posStore')?.value;
      const prevCustomer = container.querySelector('#posCus')?.value;
      renderVersion++;

      const filtered = itemsList;
      const subtotal = window.ErpInputPro.invoicePreview(cart);

      container.innerHTML = `
        ${pilotPanel()}
        ${pilot.enabled?shiftReportPanel():''}
        ${mixedPanel()}
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:16px;">
          <div class="panel section-card">
            ${window.ErpInputPro ? window.ErpInputPro.kbdBarHtml([{ key: 'F2', label: 'تركيز الباركود' }, { key: 'Enter', label: 'إضافة فورية للسلة' }]) : ''}
            <div class="toolbar" style="margin-bottom:12px;">
              <input id="posSearch" class="input" style="flex:1;" placeholder="ابحث بالصنف أو امسح الباركود ثم اضغط Enter..." value="${escapeHtml(filterText)}">
            </div>
            <div id="posScanStatus" role="status" aria-live="polite" style="font-size:12px;color:var(--muted);margin-bottom:8px;">معلقة: ${scanQueue.pending()} | مضافة: ${scanCompleted} | مرفوضة: ${scanFailed}${lastFailedCode ? ` | آخر رفض: ${escapeHtml(lastFailedCode)}` : ''}</div>
            <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:10px;max-height:540px;overflow-y:auto;">
              ${filtered.slice(0, 40).map((it) => `
                <button type="button" class="panel pos-item-card" data-id="${it.item_id}" style="padding:12px;text-align:right;cursor:pointer;border:1px solid rgba(45,212,191,0.22);border-radius:12px;background:rgba(45,212,191,0.05);color:inherit;">
                  <div class="mono" style="font-size:11px;color:var(--muted);">${escapeHtml(it.item_code)}</div>
                  <div style="font-weight:700;font-size:13.5px;margin-top:4px;">${escapeHtml(it.item_name)}</div>
                </button>`).join('')}
            </div>
          </div>

          <div class="panel section-card">
            <h3 style="margin:0 0 12px 0;">🛒 سلة البيع السريع (POS)</h3>
            <div class="form-grid-2" style="margin-bottom:12px;">
              <div class="field"><label>المخزن</label><select id="posStore" class="select">${stores.map((s) => `<option value="${s.store_id}">${escapeHtml(s.store_name)}</option>`).join('')}</select></div>
              <div class="field"><label>العميل</label><select id="posCus" class="select">${cuss.map((c) => `<option value="${c.customer_id}">${escapeHtml(c.customer_name)}</option>`).join('')}</select></div>
            </div>
            <div class="table-wrap" style="margin-bottom:12px;">
              <table>
                <thead><tr><th>الصنف</th><th>الكمية</th><th>السعر</th><th>الإجمالي</th><th></th></tr></thead>
                <tbody>
                  ${cart.map((c, idx) => `
                    <tr>
                      <td>${escapeHtml(c.item_name)}<div style="font-size:12px;color:var(--muted);">${escapeHtml(c.unit_name || String(c.unit_id))}</div></td>
                      <td><input type="number" required min="0.001" step="0.001" class="input mono pos-c-qty" data-idx="${idx}" value="${c.qty}" style="width:65px;padding:4px 6px;"></td>
                      <td><input type="number" required min="0" step="0.0001" class="input mono pos-c-pr" data-idx="${idx}" value="${c.price}" style="width:82px;padding:4px 6px;"></td>
                      <td class="mono pos-line-total">${subtotal.lines[idx]}</td>
                      <td><button type="button" class="btn btn-sm btn-danger pos-c-rm" data-idx="${idx}">✕</button></td>
                    </tr>`).join('') || '<tr><td colspan="5" style="text-align:center;color:var(--muted);padding:18px;">اضغط على أي صنف لإضافته للسلة</td></tr>'}
                </tbody>
              </table>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;padding:12px;border-radius:12px;background:rgba(16,185,129,0.1);border:1px solid rgba(16,185,129,0.3);margin-bottom:12px;">
              <strong>الإجمالي المطلوب:</strong>
              <strong id="posSubtotal" class="mono" style="font-size:20px;color:var(--emerald);">${subtotal.net}</strong>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              ${item.can_add ? '<button type="button" id="posPayCash" class="btn btn-primary" style="flex:1;">💵 بيع نقدي فوري</button><button type="button" id="posPayBank" class="btn" style="flex:1;">🏦 بيع بنكي</button>' : ''}
              ${item.can_add && mixedEnabled() && !activeDraft ? '<button type="button" id="posPayMixed" class="btn">دفع مختلط</button>' : ''}
              ${item.can_print ? '<select id="posPaperWidth" class="select" aria-label="عرض ورق الإيصال"><option value="80">80mm</option><option value="58">58mm</option><option value="A4">A4</option></select><button type="button" id="posPrint80Btn" class="btn" title="طباعة آخر إيصال مؤكد">🧾 إيصال حراري</button>' : ''}
              <button type="button" id="posClear" class="btn btn-danger">تفريغ</button>
            </div>
          </div>
        </div>`;

      if (prevStore) container.querySelector('#posStore').value = prevStore;
      if (prevCustomer) container.querySelector('#posCus').value = prevCustomer;
      if (pilot.enabled && pilot.shift) {
        container.querySelector('#posStore').value=String(pilot.shift.store_id);
        container.querySelector('#posStore').disabled=true;
      }
      if (activeDraft) container.querySelector('#posCus').value=String(activeDraft.payload.customer_id);
      const posSearchEl = container.querySelector('#posSearch');
      let timer, composingSearch = false;
      posSearchEl.addEventListener('compositionstart', () => {
        composingSearch = true;
        ++searchSequence;
        clearTimeout(timer);
      });
      const queueSearch = () => {
        filterText = posSearchEl.value;
        const seq = ++searchSequence;
        const view = renderVersion;
        clearTimeout(timer);
        timer = setTimeout(async () => {
          try {
            const rows = await lookup(filterText);
            if (seq !== searchSequence || view !== renderVersion || !posSearchEl.isConnected || scanQueue.pending() || pilotBusy || mixedQuote || paying || outcomeUnknown) return;
            if (container.querySelector('.pos-c-qty:invalid, .pos-c-pr:invalid')) return;
            itemsList = rows;
            const snap = document.activeElement === posSearchEl ? window.captureInputFocus?.() : null;
            renderPos();
            if (snap && isCurrent()) window.restoreInputFocus?.(snap);
          } catch (err) { toast(arErr(err, 'تعذّر البحث.'), 'error'); }
        }, 180);
      };
      posSearchEl.addEventListener('input', e => {
        if (!composingSearch && !e.isComposing) queueSearch();
      });
      posSearchEl.addEventListener('compositionend', () => {
        composingSearch = false;
        if (posSearchEl.isConnected) queueSearch();
      });
      posSearchEl.addEventListener('keydown', async (e) => {
        if (e.key !== 'Enter' || e.isComposing) return;
        e.preventDefault();
        if (paying || outcomeUnknown || e.repeat || pilotBusy || activeDraft || pendingHold || (pilot.enabled&&!pilot.shift)) return;
        clearTimeout(timer);
        ++searchSequence;
        const q = posSearchEl.value.trim();
        if (!q) return;
        if (!scanQueue.pending() && !validateCart()) return;
        // Clear synchronously before the scanner emits its next code.
        posSearchEl.value = '';
        filterText = '';
        if (!scanQueue.enqueue({code:q})) {
          posSearchEl.value = q;
          scanFailed++;
          lastFailedCode = q;
          toast('طابور المسح ممتلئ — أعد قراءة هذا الكود بعد انتهاء المعالجة.','error');
        }
      });
      if (window.ErpInputPro) {
        unbindPosShortcuts = window.ErpInputPro.bindShortcuts(container, {
          onF2: () => { const el = container.querySelector('#posSearch'); if (el && !el.disabled && el.getClientRects().length) el.focus(); },
        });
      }
      container.querySelectorAll('.pos-item-card').forEach((card) => {
        card.addEventListener('click', async () => {
          const it = itemsList.find((x) => x.item_id === Number(card.dataset.id));
          if (!it) return;
          if (paying || outcomeUnknown || pilotBusy || activeDraft || pendingHold || (pilot.enabled&&!pilot.shift) || (!scanQueue.pending() && !validateCart())) return;
          if (!scanQueue.enqueue({item:it})) toast('طابور المسح ممتلئ — أعد المحاولة.','error');
        });
      });
      function validateCartInput(inp, apply = false) {
        const isQty = inp.classList.contains('pos-c-qty');
        const raw = inp.value.trim();
        const value = Number(raw);
        const precision = isQty ? 3 : 4;
        const exact = window.ErpInputPro ? window.ErpInputPro.parseFinancialDecimal(raw, precision, isQty ? 0.001 : 0) : value;
        const valid = exact !== null && raw !== '' && inp.validity.valid && Number.isFinite(value) &&
          value >= (isQty ? 0.001 : 0) && /^\d+(?:\.\d+)?$/.test(raw) &&
          (raw.split('.')[1] || '').length <= precision;
        if (!valid) {
          inp.setCustomValidity(isQty ? 'أدخل كمية صحيحة موجبة حتى 3 منازل عشرية.' : 'أدخل سعراً صريحاً غير سالب حتى 4 منازل عشرية.');
          if (window.ErpInputPro) window.ErpInputPro.setFieldError(inp, inp.validationMessage);
          return false;
        }
        if (apply) cart[Number(inp.dataset.idx)][isQty ? 'qty' : 'price'] = value;
        return true;
      }
      const numericInputs = () => Array.from(container.querySelectorAll('.pos-c-qty, .pos-c-pr'));
      function validateCart() {
        const fields = numericInputs();
        fields.forEach(inp => inp.setCustomValidity(''));
        const invalid = fields.find(inp => !validateCartInput(inp));
        if (invalid) { invalid.reportValidity(); return false; }
        fields.forEach(inp => validateCartInput(inp, true));
        return true;
      }
      numericInputs().forEach(inp => {
        inp.addEventListener('input', () => inp.setCustomValidity(''));
        inp.addEventListener('change', () => {
          if (paying || outcomeUnknown) return;
          if (validateCart()) {
            numericInputs().forEach(field => {
              const row = cart[Number(field.dataset.idx)];
              field.closest('tr').querySelector('.pos-line-total').textContent = window.ErpInputPro.invoicePreview([row]).lines[0];
            });
            container.querySelector('#posSubtotal').textContent = window.ErpInputPro.invoicePreview(cart).net;
          }
        });
      });
      container.querySelectorAll('.pos-c-rm').forEach(b => b.addEventListener('click', () => {
        if (paying || outcomeUnknown || scanQueue.pending() || !validateCart()) return;
        cart.splice(Number(b.dataset.idx), 1); renderPos();
      }));
      const posPrBtn = container.querySelector('#posPrint80Btn');
      if (posPrBtn) {
        posPrBtn.disabled = !confirmedPosInvoiceId;
        posPrBtn.title = 'طباعة آخر فاتورة مؤكدة من الخادم';
        posPrBtn.addEventListener('click', async () => {
          if (!confirmedPosInvoiceId || posPrBtn.disabled) return;
          posPrBtn.disabled = true;
          try {
            const inv = await apiFetch(`/api/sales/invoices/${confirmedPosInvoiceId}`);
            if (!posPrBtn.isConnected || !inv.invoice_no || inv.status !== 'POSTED' ||
                !Array.isArray(inv.lines) || !inv.lines.length || inv.net_total_base == null ||
                !inv.payment_type || !inv.invoice_date || !window.ErpPrintPro) {
              throw new Error('لا تتوفر بيانات فاتورة مرحلة قابلة للطباعة.');
            }
            if(container.querySelector('#posPaperWidth')?.value==='A4') {
              window.ErpPrintPro.printSalesInvoice(inv);
              return;
            }
            window.ErpPrintPro.printPosReceipt80mm({
              invoiceNo: inv.invoice_no, date: inv.invoice_date,
              customerName: inv.customer_name, paymentLabel: inv.payment_type_ar || inv.payment_type,
              items: inv.lines.map(ln => ({ item_name: ln.item_name, unit_name:ln.unit_name, qty: ln.quantity, price: ln.unit_price_foreign, lineTotal: ln.line_total_base })),
              total: inv.net_total_base, paperWidth:Number(container.querySelector('#posPaperWidth')?.value||80),
              payments:inv.payments, cashReceived:inv.pos_receipt?.cash_received,cashChange:inv.pos_receipt?.cash_change,deviceLabel:inv.pos_receipt?.device_label,
              discount:inv.discount_foreign,vat:inv.vat_amount_base,
            });
          } catch (err) { toast(arErr(err, 'تعذرت طباعة الفاتورة المؤكدة.'), 'error'); }
          finally { posPrBtn.disabled = false; }
        });
      }
      container.querySelector('#posClear').addEventListener('click', async () => {
        if (paying || outcomeUnknown || pilotBusy || activeDraft || pendingHold || scanQueue.pending() || !cart.length || typeof window.openGlassConfirmModal !== 'function') return;
        const version = renderVersion;
        if (await window.openGlassConfirmModal('هل تريد تفريغ سلة البيع غير المحفوظة؟', 'تفريغ السلة') !== true) return;
        if (paying || outcomeUnknown || scanQueue.pending() || !isCurrent() || version !== renderVersion) return;
        cart = []; scanCompleted = scanFailed = 0; lastFailedCode = ''; renderPos();
      });

      if (outcomeUnknown) {
        const statusBtn = document.createElement('button');
        statusBtn.type = 'button'; statusBtn.className = 'btn';
        statusBtn.textContent = 'التحقق من نتيجة البيع — لا تعِد الدفع';
        statusBtn.addEventListener('click', reconcilePos);
        container.querySelector('#posClear').parentElement.appendChild(statusBtn);
        container.querySelectorAll('#posPayCash, #posPayBank, #posPayMixed, #posClear, #posSearch, #posStore, #posCus, .pos-item-card, .pos-c-qty, .pos-c-pr, .pos-c-rm').forEach(el => { el.disabled = true; });
      }
      const checkout = async (payType, mixedBody=null) => {
        if (paying || outcomeUnknown || pilotBusy || pendingHold || draftEditing || draftEditUncertain || unresolvedDraftTicket() || (mixedQuote && payType!=='MIXED') || (activeDraft&&activeDraft.payload.payment_type!==payType) || (pilot.enabled&&(!pilot.shift||(payType!=='CASH'&&!(payType==='MIXED'&&mixedEnabled()&&(mixedBody||activeDraft)))))) return;
        if (scanQueue.pending()) { toast('انتظر اكتمال المسحات قبل الدفع.','error'); return; }
        if (!pendingStorageReady) { toast('تعذر تأمين سجل طلب البيع؛ لا يمكن بدء الدفع.', 'error'); return; }
        if (!cart.length) { toast('السلة فارغة — أضف صنفاً أولاً.', 'error'); return; }
        if (!validateCart()) return;
        let submitted=false;
        try {
          paying = true;
          container.querySelectorAll('#posMixCash,#posMixBank,#posMixBankId,#posMixReceived,#posMixConfirm,#posMixHold,#posMixCancel').forEach(el=>el.disabled=true);
          container.querySelectorAll('#posPayCash, #posPayBank, #posPayMixed, #posClear, #posSearch, #posStore, #posCus, .pos-item-card, .pos-c-qty, .pos-c-pr, .pos-c-rm').forEach(el => { el.disabled = true; });
          const body=mixedBody || invoiceBody(payType);
          const planBody=activeDraft?activeDraft.payload:body;
          const plan=await postJson('/api/sales/pos/lot-plan',{store_id:planBody.store_id,lines:planBody.lines});
          let confirmed={};
          if(plan.required){
            const message=plan.items.map(r=>String(r.item_name)+' | '+String(r.batch_code)+' | '+String(r.expiry_date)+' | '+String(r.quantity)+' وحدة أساسية').join('\n');
            if(typeof window.openGlassConfirmModal!=='function')throw Error('تعذر عرض تأكيد التشغيلات.');
            const ok=await window.openGlassConfirmModal('طابق التشغيلات التالية مع العبوات الفعلية قبل إتمام البيع:\n'+message,'تمت المطابقة');
            if(ok!==true||!isCurrent())return;
            confirmed={lot_confirmation:plan.confirmation};
          }
          if(!isCurrent())return;
          rememberPending();submitted=true;
          const resp = activeDraft ? await postJson(shiftPath()+'/drafts/'+encodeURIComponent(activeDraft.draft_id)+'/post',{claim_id:activeDraft.claim_id,...confirmed})
            : await postJson(pilot.enabled?shiftPath()+'/sales':'/api/sales/invoices',{...body,...confirmed});
          if (!applyConfirmedInvoice(resp.invoice)) throw new Error('نتيجة الحفظ غير مؤكدة.');
        } catch (err) {
          if (!submitted) {
            toast(arErr(err,'تعذر تجهيز أو مطابقة التشغيلات؛ لم يبدأ الترحيل.'),'error');
          } else if (!err.httpStatus || err.httpStatus >= 500 || err.httpStatus === 409) {
            outcomeUnknown = true;
            mixedQuote=null;
            toast('نتيجة البيع غير مؤكدة — تحقق من الطلب قبل أي إعادة للدفع.', 'error');
          } else {
            clearPending();
            if(payType==='MIXED')mixedQuote=null;
            toast(arErr(err, 'تعذّر إتمام البيع.'), 'error');
          }
        } finally {
          paying = false;
          if (container.isConnected && container.querySelector('#posSearch')) renderPos();
        }
      };
      const pc = document.getElementById('posPayCash');
      const pb = document.getElementById('posPayBank');
      if (pc) { if(activeDraft?.payload?.payment_type==='MIXED')pc.textContent='تأكيد وترحيل الدفع المختلط المحفوظ'; pc.addEventListener('click', () => checkout(activeDraft?.payload?.payment_type||'CASH')); }
      if (pb) pb.addEventListener('click', () => checkout('BANK'));
      const holdMixed = pilot.enabled ? bindPilot(validateCart) : null;
      const mixBtn=container.querySelector('#posPayMixed');
      if(mixBtn) {
        mixBtn.disabled=!!(mixedQuote||paying||outcomeUnknown||pilotBusy||pendingHold||pendingReview||scanQueue.pending()||unresolvedDraftTicket());
        mixBtn.onclick=async()=>{
          if(mixBtn.disabled||!cart.length||!validateCart())return;
          pilotBusy=true;
          const body=invoiceBody('MIXED');
          const version=renderVersion;
          container.querySelectorAll('button,input,select').forEach(el=>el.disabled=true);
          try {
            const r=await postJson(shiftPath()+'/quote',body);
            if(!isCurrent()||version!==renderVersion)return;
            if(!r.quote||r.posting!==false||r.quote.stock.some(x=>!x.sufficient))throw Error('المخزون غير كافٍ أو المعاينة غير مؤكدة.');
            mixedQuote={body,quote:r.quote};
          } catch(err){toast(arErr(err,'تعذرت معاينة الدفع.'),'error');}
          finally{pilotBusy=false;if(isCurrent())renderPos();}
        };
      }
      if(mixedQuote) {
        // Freeze cart and every competing action while quoting. Only the
        // allocation fields below are enabled. Never persist financial data.
        container.querySelectorAll('button,input,select').forEach(el=>el.disabled=true);
        const q=id=>container.querySelector('#'+id);
        const ids=['posMixCash','posMixBank','posMixBankId','posMixReceived'];
        if(!outcomeUnknown&&!paying) {
          ids.forEach(id=>q(id).disabled=false);
          q('posMixCancel').disabled=false;
          q('posMixCancel').onclick=()=>{mixedQuote=null;renderPos();};
        }
        const scaled=v=>{
          const s=String(v).trim();
          if(!/^[0-9]{1,14}(?:[.][0-9]{1,4})?$/.test(s))throw Error('أدخل مبلغاً بدقة أربع منازل عشرية.');
          const [a,b='']=s.split('.');
          return BigInt(a)*10000n+BigInt(b.padEnd(4,'0'));
        };
        const decimal=v=>String(v/10000n)+'.'+String(v%10000n).padStart(4,'0');
        function allocation(){
          const total=scaled(mixedQuote.quote.net_base),cash=scaled(q('posMixCash').value),bank=scaled(q('posMixBank').value),received=scaled(q('posMixReceived').value);
          const credit=total-cash-bank;
          if(credit<0n||received<cash||(cash===0n&&received!==0n))throw Error('المبالغ تتجاوز الصافي أو النقد المستلم غير صحيح.');
          const bankId=Number(q('posMixBankId').value);
          if(bank>0n&&!(pilot.banks||[]).some(b=>b.bank_account_id===bankId))throw Error('حدد حساب البنك.');
          const rows=[];
          if(cash>0n)rows.push({method:'CASH',target_id:pilot.shift.cash_box_id,amount:decimal(cash)});
          if(bank>0n)rows.push({method:'BANK',target_id:bankId,amount:decimal(bank)});
          if(credit>0n)rows.push({method:'CREDIT',target_id:mixedQuote.body.customer_id,amount:decimal(credit)});
          if(rows.length<2)throw Error('يلزم تخصيص طريقتين مختلفتين على الأقل.');
          return {body:{...mixedQuote.body,payments:rows,cash_received:decimal(received)},credit:decimal(credit),change:decimal(received-cash)};
        }
        function update(){
          try{const a=allocation();q('posMixResult').textContent='الآجل: '+a.credit+' | الباقي للعميل: '+a.change;q('posMixConfirm').disabled=paying||outcomeUnknown;q('posMixHold').disabled=paying||outcomeUnknown||!holdMixed;}
          catch(err){q('posMixResult').textContent=err.message;q('posMixConfirm').disabled=true;q('posMixHold').disabled=true;}
        }
        ids.forEach(id=>q(id).addEventListener('input',update));
        q('posMixConfirm').onclick=()=>{if(!q('posMixConfirm').disabled)void checkout('MIXED',allocation().body);};
        q('posMixHold').onclick=()=>{if(!q('posMixHold').disabled&&holdMixed){const body=allocation().body;container.querySelectorAll('button,input,select').forEach(el=>el.disabled=true);void holdMixed(body);}};
        update();
      }
    }

    function bindPilot(validateCart) {
      const q=id=>container.querySelector('#'+id);
      const block=()=>paying||outcomeUnknown||pilotBusy||scanQueue.pending();
      const lock=()=>container.querySelectorAll('#posPayCash,#posPayBank,#posPayMixed,#posClear,#posSearch,#posCus,#posStore,.pos-item-card,.pos-c-qty,.pos-c-pr,.pos-c-rm').forEach(el=>el.disabled=true);
      const run=async fn=>{
        if(block())return;
        pilotBusy=true;
        lock();
        container.querySelectorAll('#posOpenShift,#posHoldDraft,#posRefreshDrafts,#posReleaseDraft,#posAcceptReview,#posCancelReview,#posPreviewClose,#posCloseShift,.pos-claim,.pos-discard,.pos-recover').forEach(b=>b.disabled=true);
        try {await fn();} catch(err){toast(arErr(err,'تعذر تنفيذ إجراء الوردية.'),'error');}
        finally{pilotBusy=false;if(isCurrent())renderPos();}
      };
      const bind=(id,fn)=>q(id)?.addEventListener('click',()=>void run(fn));
      const reason=()=>q('posActionReason')?.value.trim()||'';
      const clearCart=()=>{cart=[];mixedQuote=null;activeDraft=null;pendingClaim=null;pendingReview=null;pendingHold=null;draftEditing=false;draftEditUncertain=false;try{clearDraftTicket();}catch(_){}requestId=window.newPostingId();scanCompleted=scanFailed=0;lastFailedCode='';};
      bind('posShiftHistory',async()=>{
        if(cart.length||pendingHold||pendingReview)throw Error('أكمل السلة الحالية قبل فتح سجل الورديات.');
        shiftHistory=(await apiFetch(pilotRoot)).items||[];
      });
      container.querySelectorAll('.pos-shift-report').forEach(b=>b.onclick=()=>void run(async()=>{
        if(cart.length||pendingHold||pendingReview)throw Error('أكمل السلة الحالية أولاً.');
        const s=shiftHistory[Number(b.dataset.idx)];
        if(s)selectedShiftReport=await apiFetch(pilotRoot+'/'+encodeURIComponent(s.shift_id)+'/report');
      }));
      async function recoverTerminalTicket(){
        const ticket=readDraftTicket();
        if(!ticket||cart.length||pendingHold||pendingReview)throw Error('أكمل السلة الحالية أولاً.');
        const r=await postJson(pilotRoot+'/'+encodeURIComponent(ticket.shift_id)+'/drafts/'+encodeURIComponent(ticket.draft_id)+'/status',{claim_id:ticket.claim_id});
        if(r.shift_status!=='CLOSED'||!['POSTED','DISCARDED'].includes(r.draft?.status))
          throw Error('المسودة السابقة ليست في حالة نهائية مؤكدة؛ راجع المسؤول.');
        if(r.draft.status==='POSTED'){
          const result=await apiFetch('/api/sales/invoices/request-status/'+encodeURIComponent(ticket.draft_id));
          if(result.state!=='COMMITTED'||!applyConfirmedInvoice(result.invoice))throw Error('تعذر إثبات الفاتورة المرحلة.');
        }else clearCart();
        await refreshPilot();
        toast('تم التحقق من المسودة السابقة.','success');
      }
      if(!pilot.shift) {
        lock();
        bind('posRecoverClosedDraft',recoverTerminalTicket);
        bind('posOpenShift',async()=>{
          if(cart.length||pendingHold||activeDraft||unresolvedDraftTicket())throw Error('تحقق من المسودة السابقة أولاً.');
          const scope=pilot.scopes[Number(q('posShiftScope').value)];
          if(!scope)throw Error('لا يوجد نطاق صندوق صالح.');
          await postJson(pilotRoot,{shift_id:openId,branch_id:scope.branch_id,store_id:scope.store_id,cash_box_id:scope.cash_box_id,opening_count:q('posOpeningCount').value.trim(),device_label:q('posDeviceLabel').value.trim()});
          openId=window.newPostingId();await refreshPilot();
        });
        if((block()||unresolvedDraftTicket())&&q('posOpenShift'))q('posOpenShift').disabled=true;
        return;
      }
      if(q('posPayBank'))q('posPayBank').disabled=true;
      if(activeDraft||pendingHold||pendingReview||outcomeUnknown||draftEditUncertain||unresolvedDraftTicket()) {
        lock();
        if(activeDraft&&!outcomeUnknown&&!pendingHold&&!pendingReview&&!draftEditing&&!draftEditUncertain&&q('posPayCash'))q('posPayCash').disabled=false;
      }
      bind('posRefreshDrafts',async()=>{
        await refreshPilot();
        if(pendingHold&&pilot.drafts.some(d=>d.draft_id===pendingHold.request_id)){clearCart();toast('تم تأكيد حفظ المسودة.','success');}
      });
      async function holdDraft(body=null){
        if(activeDraft||pendingReview)throw Error('أعد تعليق المسودة المستأنفة أولاً.');
        if(!pendingHold){if(unresolvedDraftTicket())throw Error('تحقق من المسودة المحفوظة أولاً.');if(!cart.length||!validateCart())return;pendingHold=body||invoiceBody('CASH');}
        rememberDraftTicket({shift_id:pilot.shift.shift_id,draft_id:pendingHold.request_id,claim_id:null});
        mixedQuote=null;
        let result;
        try{result=await postJson(shiftPath()+'/drafts',pendingHold);}
        catch(err){
          // A validated 400 is a known rejection; an unknown response keeps
          // the immutable body and ticket so retry cannot create another draft.
          if(err.httpStatus===400){pendingHold=null;clearDraftTicket();}
          throw err;
        }
        if(result.draft?.status!=='SUSPENDED'||result.draft.draft_id!==pendingHold.request_id)throw Error('نتيجة تعليق الفاتورة غير مؤكدة.');
        clearCart();await refreshPilot();toast('تم تعليق الفاتورة دون ترحيل.','success');
      }
      bind('posHoldDraft',()=>holdDraft());
      function loadClaim(d){
        activeDraft=d;pendingReview=null;requestId=d.draft_id;draftEditing=false;draftEditUncertain=false;
        cart=d.payload.lines.map(ln=>({item_id:ln.item_id,unit_id:ln.unit_id,item_name:itemsList.find(x=>x.item_id===ln.item_id)?.item_name||('#'+ln.item_id),unit_name:String(ln.unit_id),qty:Number(ln.quantity),price:Number(ln.unit_price_foreign)}));
      }
      bind('posEditDraft',async()=>{if(!activeDraft||draftEditUncertain)return;draftEditing=true;});
      bind('posCancelDraftEdit',async()=>{draftEditing=false;});
      bind('posSaveDraftEdit',async()=>{
        if(!draftEditing||!activeDraft||draftEditUncertain)return;
        const lines=activeDraft.payload.lines.map((ln,i)=>({item_id:ln.item_id,unit_id:ln.unit_id,
          quantity:container.querySelector('.pos-edit-qty[data-i="'+i+'"]').value.trim(),
          unit_price_foreign:container.querySelector('.pos-edit-price[data-i="'+i+'"]').value.trim()}));
        if(lines.some(ln=>!/^[0-9]+(?:[.][0-9]{1,3})?$/.test(ln.quantity)||!/^[0-9]+(?:[.][0-9]{1,4})?$/.test(ln.unit_price_foreign)))throw Error('راجع الكمية والسعر والدقة العشرية.');
        const kept=lines.filter(ln=>Number(ln.quantity)>0);
        if(!kept.length)throw Error('لا يمكن حفظ مسودة فارغة؛ استخدم الإلغاء.');
        const d=activeDraft,next=window.newPostingId();
        rememberDraftTicket({shift_id:pilot.shift.shift_id,draft_id:d.draft_id,claim_id:next,previous_claim_id:d.claim_id});
        try{
          const r=await postJson(shiftPath()+'/drafts/'+encodeURIComponent(d.draft_id)+'/edit',{claim_id:d.claim_id,next_claim_id:next,revision:d.revision,lines:kept});
          if(r.draft?.claim_id!==next||!r.draft.payload)throw Error('نتيجة التعديل غير مؤكدة.');
          loadClaim(r.draft);rememberDraftTicket({shift_id:pilot.shift.shift_id,draft_id:d.draft_id,claim_id:next});await refreshPilot();
        }catch(err){draftEditing=false;draftEditUncertain=true;throw err;}
      });
      bind('posRecoverDraftTicket',async()=>{
        const ticket=readDraftTicket();
        if(!ticket||(!activeDraft&&cart.length&&pendingHold?.request_id!==ticket.draft_id)||pendingReview)throw Error('أكمل السلة الحالية أولاً.');
        if(ticket.shift_id!==pilot.shift.shift_id){await recoverTerminalTicket();return;}
        const path=shiftPath()+'/drafts/'+encodeURIComponent(ticket.draft_id)+'/status';
        let r=await postJson(path,{claim_id:ticket.claim_id});
        if(!r.draft?.payload&&ticket.previous_claim_id)r=await postJson(path,{claim_id:ticket.previous_claim_id});
        if(r.draft?.status==='CLAIMED'&&r.draft.payload){
          loadClaim(r.draft);rememberDraftTicket({shift_id:pilot.shift.shift_id,draft_id:ticket.draft_id,claim_id:r.draft.claim_id});await refreshPilot();return;
        }
        if(['SUSPENDED','DISCARDED','POSTED'].includes(r.draft?.status)){
          clearCart();await refreshPilot();toast('تم التحقق من حالة المسودة: '+r.draft.status,'success');return;
        }
        throw Error('الحجز لم يتأكد؛ لا تعِد الترحيل. استخدم استرداد الحجز الموثق.');
      });
      async function resume(d,digest) {
        if(cart.length||activeDraft||pendingHold)throw Error('يجب أن تكون السلة فارغة قبل الاستئناف.');
        const savedTicket=readDraftTicket();
        if(savedTicket&&savedTicket.draft_id!==d.draft_id)throw Error('تحقق من الحجز السابق أولاً.');
        if(!pendingClaim||pendingClaim.draft_id!==d.draft_id)pendingClaim={draft_id:d.draft_id,claim_id:window.newPostingId()};
        const claimId=pendingClaim.claim_id;
        rememberDraftTicket({shift_id:pilot.shift.shift_id,draft_id:d.draft_id,claim_id:claimId});
        const r=await postJson(shiftPath()+'/drafts/'+encodeURIComponent(d.draft_id)+'/claim',{claim_id:claimId,revision:d.revision,accepted_digest:digest||null});
        if(r.draft.status==='CHANGED'){pendingReview={...r.draft,original:d};return;}
        if(r.draft.status!=='CLAIMED'||!r.draft.payload)throw Error('الاستئناف غير مؤكد.');
        loadClaim({...r.draft,claim_id:claimId});
        await refreshPilot();
      }
      container.querySelectorAll('.pos-claim').forEach(b=>b.onclick=()=>void run(()=>resume(pilot.drafts[Number(b.dataset.idx)])));
      bind('posAcceptReview',()=>resume(pendingReview.original,pendingReview.current_digest));
      bind('posCancelReview',async()=>{pendingReview=null;pendingClaim=null;clearDraftTicket();});
      bind('posReleaseDraft',async()=>{
        if(!activeDraft||draftEditing||draftEditUncertain)return;
        await postJson(shiftPath()+'/drafts/'+encodeURIComponent(activeDraft.draft_id)+'/release',{claim_id:activeDraft.claim_id});
        clearCart();await refreshPilot();
      });
      container.querySelectorAll('.pos-discard,.pos-recover').forEach(b=>b.onclick=()=>void run(async()=>{
        if(pendingHold||pendingReview)throw Error('أكمل التحقق من المسودة الحالية أولاً.');
        const d=pilot.drafts[Number(b.dataset.idx)],recover=b.classList.contains('pos-recover'),why=reason();
        if(!why)throw Error('السبب مطلوب.');
        if(typeof window.openGlassConfirmModal!=='function'||!await window.openGlassConfirmModal(recover?'استرداد الحجز وإبطال رمز الجهاز السابق؟':'إلغاء هذه المسودة دون ترحيل؟'))return;
        await postJson(shiftPath()+'/drafts/'+encodeURIComponent(d.draft_id)+(recover?'/recover':'/discard'),{revision:d.revision,reason:why,claim_id:activeDraft?.draft_id===d.draft_id?activeDraft.claim_id:null});
        if(activeDraft?.draft_id===d.draft_id)clearCart();
        pendingClaim=null;await refreshPilot();
      }));
      q('posPreviewClose')?.addEventListener('click',async()=>{
        if(block())return;
        const btn=q('posPreviewClose');btn.disabled=true;
        try{const r=await apiFetch(shiftPath()+'/close-preview');if(btn.isConnected)q('posExpectedCash').textContent='النقد المتوقع حسب الأستاذ: '+r.expected_cash;}
        catch(err){toast(arErr(err,'تعذرت المعاينة.'),'error');}finally{btn.disabled=false;}
      });
      bind('posCloseShift',async()=>{
        if(cart.length||activeDraft||pendingHold||pendingReview)throw Error('أكمل السلة والمسودات أولاً.');
        const counted=q('posCountedCash').value.trim(),why=reason();
        if(typeof window.openGlassConfirmModal!=='function'||!await window.openGlassConfirmModal('إغلاق الوردية وتثبيت النقد المعدود؟'))return;
        const r=await postJson(shiftPath()+'/close',{request_id:closeId,counted,reason:why});
        toast('أغلقت الوردية؛ الفرق: '+r.shift.difference,'success');closeId=window.newPostingId();
        const closedPath=shiftPath(); await refreshPilot();
        selectedShiftReport=await apiFetch(closedPath+'/report');shiftHistory=(await apiFetch(pilotRoot)).items||[];
      });
      if(unresolvedDraftTicket()&&!pendingHold&&!pendingReview)container.querySelectorAll('#posHoldDraft,#posReleaseDraft,#posCloseShift,.pos-claim,.pos-discard,.pos-recover,#posPayCash,#posPayMixed').forEach(b=>b.disabled=true);
      if(draftEditing||draftEditUncertain)container.querySelectorAll('#posHoldDraft,#posReleaseDraft,#posCloseShift,.pos-claim,.pos-discard,.pos-recover,#posPayCash,#posPayMixed').forEach(b=>b.disabled=true);
      if(outcomeUnknown||pilotBusy||scanQueue.pending())container.querySelectorAll('#posHoldDraft,#posRefreshDrafts,#posReleaseDraft,#posAcceptReview,#posCancelReview,#posPreviewClose,#posCloseShift,.pos-claim,.pos-discard,.pos-recover').forEach(b=>b.disabled=true);
      return body=>run(()=>holdDraft(body));
    }
    renderPos();
  }

  const HANDLERS = {
    Customers: renderCustomers,
    SalesInvoices: renderSalesInvoices,
    QuickPOS: renderQuickPOS,
  };

  window.SalesUI = {
    canHandle(screenName) {
      return Boolean(HANDLERS[screenName]);
    },
    async render(item, container, ctx) {
      const fn = HANDLERS[item.screen_name];
      if (fn) await fn(item, container, ctx);
    },
  };
  // F-07: Notify open POS/Sales screens when intraday FX rate changes
  if (window._salesFxListener) window.removeEventListener('erp:fx-updated', window._salesFxListener);
  window._salesFxListener = () => {
    if (window.showToast && document.querySelector('#posCartBody, #salesInvForm')) {
      window.showToast('💱 تم تحديث سعر الصرف اللحظي — تُطبّق الأسعار المرجعية الجديدة تلقائياً.', 'info');
    }
  };
  window.addEventListener('erp:fx-updated', window._salesFxListener);

})();
