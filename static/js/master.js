(() => {
  'use strict';

  const LOOKUP_TABS = [
    { key: 'directors', title: 'الموجّهون', perm: 'TransactionDirectors' },
    { key: 'entities', title: 'الجهات المستفيدة', perm: 'DirectedEntities' },
    { key: 'drivers', title: 'السائقون', perm: 'Drivers' },
    { key: 'sectors', title: 'القطاعات', perm: 'Sectors' },
    { key: 'vehicles', title: 'المركبات والأرقام المميزة', perm: 'Vehicles' },
  ];

  function openDynamicModal(title, bodyHtml, onSubmit, wide = false) {
    let backdrop = document.getElementById('dynamicModalBackdrop');
    if (!backdrop) {
      backdrop = document.createElement('div');
      backdrop.id = 'dynamicModalBackdrop';
      backdrop.className = 'modal-backdrop';
      document.body.appendChild(backdrop);
    }
    backdrop.innerHTML = `
      <div class="panel modal-box" style="${wide ? 'max-width:860px;max-height:88vh;overflow-y:auto;' : ''}">
        <div class="section-head" style="margin-bottom:16px;">
          <h3>${String(title || '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}</h3>
          <button id="dynModalClose" type="button" class="btn btn-ghost btn-sm">✕</button>
        </div>
        <div id="dynModalAlert" class="alert alert-error"></div>
        <div id="dynModalBody">${bodyHtml}</div>
      </div>`;
    backdrop.classList.add('open');

    const modalBody=backdrop.firstElementChild;
    let lifecycle;
    const close = () => {if(backdrop.firstElementChild!==modalBody)return;backdrop.classList.remove('open');lifecycle?.cleanup();};
    const closeBtn=document.getElementById('dynModalClose');
    lifecycle=window.GlassModalPro?.attachLegacy?.(backdrop,{close,protectDirty:true,closeButton:closeBtn});
    const requestClose=lifecycle?.requestClose||close;
    closeBtn.addEventListener('click', requestClose);
    backdrop.onclick = (e) => { if (e.target === backdrop) requestClose(); };

    const form = backdrop.querySelector('form');
    if (form && onSubmit) {
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const alertEl = document.getElementById('dynModalAlert');
        alertEl.classList.remove('show');
        const run = async () => {
          try {
            await onSubmit(form, close);
          } catch (err) {
            alertEl.textContent = err.message || 'حدث خطأ أثناء الحفظ.';
            alertEl.classList.add('show');
          }
        };
        if (window.withSubmitLock) await window.withSubmitLock(form, run);
        else await run();
      });
    }
    return { close, backdrop };
  }

  async function renderStores(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeSubTab = 'stores';
    let search = '';
    let viewMode = 'tree';
    let storeGroups = [];
    let accounts = [];

    async function fetchGroupMeta() {
      const [gRes, aRes] = await Promise.all([
        apiFetch('/api/groups/stores').catch(() => ({ items: [] })),
        apiFetch('/api/accounting/accounts?include_inactive=false').catch(() => ({ items: [] })),
      ]);
      storeGroups = gRes.items || [];
      accounts = (aRes.items || aRes || []).filter((a) => a.allow_posting !== false);
    }

    function openGroupModal(title, bodyHtml, onSubmit, widthPx = 680) {
      if (window.GlassModalPro) {
        return window.GlassModalPro.open({ title, bodyHtml, onSubmit, widthPx, errorFallback: 'تعذّر حفظ بيانات مجموعة المخازن.' });
      }
      return openDynamicModal(title, bodyHtml, onSubmit, true);
    }

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'mSearch');
      const [data] = await Promise.all([
        apiFetch(`/api/master/stores?search=${encodeURIComponent(search)}`),
        fetchGroupMeta(),
      ]);
      const rows = data.items || [];
      const accMap = new Map(accounts.map((a) => [Number(a.account_id), a]));
      const storeToGrp = new Map();
      storeGroups.forEach((g) => (g.assigned_store_ids || []).forEach((sid) => storeToGrp.set(Number(sid), g)));
      if (currentSearch && !currentSearch()) return;
      const _mSnap = window.captureInputFocus ? window.captureInputFocus() : null;

      const subTabsHtml = `
        <div class="erp-subtabs" role="tablist">
          <button type="button" class="erp-subtab ${activeSubTab === 'stores' ? 'active' : ''}" data-subtab="stores">🏢 المخازن الشجرية (${rows.length})</button>
          <button type="button" class="erp-subtab ${activeSubTab === 'groups' ? 'active' : ''}" data-subtab="groups">🗂️ مجموعات المخازن المحاسبية (${storeGroups.length})</button>
        </div>`;

      if (activeSubTab === 'groups') {
        const accLabel = (aid, fb) => {
          const a = accMap.get(Number(aid));
          return a ? `${a.account_code} — ${a.account_name}` : (aid ? `#${aid}` : fb);
        };
        const storeNameMap = new Map(rows.map((r) => [Number(r.store_id), r.store_name]));

        container.innerHTML = `
          ${subTabsHtml}
          <div class="panel section-card">
            <div class="toolbar">
              <div class="toolbar-group">
                <span style="font-weight:700;color:var(--text);">مجموعات المخازن وقواعد الترحيل الآلي للصرف الداخلي وفروقات الجرد</span>
              </div>
              <div class="toolbar-group" style="display:flex;gap:8px;flex-wrap:wrap;">
                ${item.can_edit ? '<button id="assignStoreGrpBtn" type="button" class="btn">🔗 ربط مخزن بمجموعة</button>' : ''}
                ${item.can_add ? '<button id="addStoreGroupBtn" type="button" class="btn btn-primary">+ مجموعة مخازن جديدة</button>' : ''}
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>الكود</th><th>اسم المجموعة</th><th>حساب المخزون</th><th>حساب مصروف الصرف الداخلي</th><th>حساب فروقات الجرد</th><th>ترحيل الصرف الداخلي آلياً</th><th>المخازن المرتبطة</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${storeGroups.map((g) => {
                    const linkedNames = (g.assigned_store_ids || []).map((sid) => storeNameMap.get(Number(sid)) || `#${sid}`).join('، ');
                    return `
                      <tr>
                        <td class="mono" style="font-weight:700;">${escapeHtml(g.group_code)}</td>
                        <td style="font-weight:700;">${escapeHtml(g.group_name)}</td>
                        <td class="mono">${escapeHtml(accLabel(g.inventory_account_id, '1105 (افتراضي)'))}</td>
                        <td class="mono">${escapeHtml(accLabel(g.internal_issue_expense_account_id, '5201 (افتراضي)'))}</td>
                        <td class="mono">${escapeHtml(accLabel(g.variance_account_id, '5101 (افتراضي)'))}</td>
                        <td><span class="pill ${g.auto_post_internal_issue ? 'pill-ok' : 'pill-phase'}">${g.auto_post_internal_issue ? 'مفعّل آلياً ✓' : 'يدوي'}</span></td>
                        <td>${linkedNames ? `<span class="pill pill-transfer">${escapeHtml(linkedNames)}</span>` : '<span style="color:var(--muted);">غير مرتبط</span>'}</td>
                        <td>${item.can_edit ? `<button type="button" class="btn btn-sm edit-store-grp-btn" data-id="${g.group_id}">✏️ تعديل</button>` : '—'}</td>
                      </tr>`;
                  }).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:20px;">لا توجد مجموعات مخازن مسجلة.</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>`;

        container.querySelectorAll('.erp-subtab').forEach((b) => b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); }));

        container.querySelectorAll('.edit-store-grp-btn').forEach((btn) => {
          btn.addEventListener('click', () => {
            const g = storeGroups.find((x) => Number(x.group_id) === Number(btn.dataset.id));
            if (!g) return;
            const accOptsById = (curId) => accounts.map((a) => `<option value="${a.account_id}" ${Number(a.account_id) === Number(curId) ? 'selected' : ''}>${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`).join('');
            openGroupModal(`تعديل مجموعة المخازن — ${g.group_code}`, `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>كود المجموعة</label><input name="group_code" class="input mono" required value="${escapeHtml(g.group_code)}"></div>
                  <div class="field"><label>اسم المجموعة</label><input name="group_name" class="input" required value="${escapeHtml(g.group_name)}"></div>
                  <div class="field"><label>حساب المخزون</label><select name="inventory_account_id" class="input"><option value="">— افتراضي (1105) —</option>${accOptsById(g.inventory_account_id)}</select></div>
                  <div class="field"><label>حساب مصروف الصرف الداخلي</label><select name="internal_issue_expense_account_id" class="input"><option value="">— افتراضي (5201) —</option>${accOptsById(g.internal_issue_expense_account_id)}</select></div>
                  <div class="field"><label>حساب فروقات الجرد</label><select name="variance_account_id" class="input"><option value="">— افتراضي (5101) —</option>${accOptsById(g.variance_account_id)}</select></div>
                  <div class="field"><label>ترحيل الصرف الداخلي آلياً</label><select name="auto_post_internal_issue" class="input"><option value="1" ${g.auto_post_internal_issue ? 'selected' : ''}>مفعّل آلياً</option><option value="0" ${!g.auto_post_internal_issue ? 'selected' : ''}>يدوي</option></select></div>
                  <div class="field"><label>الحالة</label><select name="is_active" class="input"><option value="1" ${g.is_active !== false ? 'selected' : ''}>نشطة</option><option value="0" ${g.is_active === false ? 'selected' : ''}>موقوفة</option></select></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn erp-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ التعديلات</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              await apiFetch(`/api/groups/stores/${g.group_id}`, {
                method: 'PUT',
                body: JSON.stringify({
                  group_code: fd.get('group_code'),
                  group_name: fd.get('group_name'),
                  inventory_account_id: fd.get('inventory_account_id') ? Number(fd.get('inventory_account_id')) : null,
                  internal_issue_expense_account_id: fd.get('internal_issue_expense_account_id') ? Number(fd.get('internal_issue_expense_account_id')) : null,
                  variance_account_id: fd.get('variance_account_id') ? Number(fd.get('variance_account_id')) : null,
                  auto_post_internal_issue: fd.get('auto_post_internal_issue') === '1',
                  is_active: fd.get('is_active') === '1',
                }),
              });
              close();
              if (window.showToast) window.showToast('تم تحديث مجموعة المخازن بنجاح', 'success');
              await load();
            });
          });
        });

        const addGrpBtn = document.getElementById('addStoreGroupBtn');
        if (addGrpBtn) {
          addGrpBtn.addEventListener('click', () => {
            const accOpts = (defCode) => accounts.map((a) => `<option value="${a.account_id}" ${a.account_code === defCode ? 'selected' : ''}>${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`).join('');
            openGroupModal('إضافة مجموعة مخازن محاسبية جديدة', `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>كود المجموعة (مثل STR-SPARE)</label><input name="group_code" class="input mono" required placeholder="STR-SPARE"></div>
                  <div class="field"><label>اسم المجموعة</label><input name="group_name" class="input" required placeholder="مخازن قطع الغيار والزيوت"></div>
                  <div class="field"><label>حساب المخزون (الأصل)</label><select name="inventory_account_id" class="input"><option value="">— 1105 الافتراضي —</option>${accOpts('1105')}</select></div>
                  <div class="field"><label>حساب مصروف الصرف الداخلي</label><select name="internal_issue_expense_account_id" class="input"><option value="">— 5201 الافتراضي —</option>${accOpts('5201')}</select></div>
                  <div class="field"><label>حساب فروقات الجرد السنوي</label><select name="variance_account_id" class="input"><option value="">— 5101 الافتراضي —</option>${accOpts('5101')}</select></div>
                  <div class="field" style="display:flex;align-items:center;padding-top:18px;">
                    <label><input type="checkbox" name="auto_post_internal_issue" class="perm-check" checked> تفعيل الترحيل المحاسبي الآلي لسندات الصرف الداخلي</label>
                  </div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn erp-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ المجموعة</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              await apiFetch('/api/groups/stores', {
                method: 'POST',
                body: JSON.stringify({
                  group_code: String(fd.get('group_code') || '').trim().toUpperCase(),
                  group_name: String(fd.get('group_name') || '').trim(),
                  inventory_account_id: fd.get('inventory_account_id') ? Number(fd.get('inventory_account_id')) : null,
                  internal_issue_expense_account_id: fd.get('internal_issue_expense_account_id') ? Number(fd.get('internal_issue_expense_account_id')) : null,
                  variance_account_id: fd.get('variance_account_id') ? Number(fd.get('variance_account_id')) : null,
                  auto_post_internal_issue: Boolean(form.querySelector('[name="auto_post_internal_issue"]').checked),
                }),
              });
              if (window.showToast) window.showToast('تمت إضافة مجموعة المخازن المحاسبية بنجاح.', 'success');
              if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم حفظ مجموعة المخازن ✓');
              close();
              load();
            }, 720);
          });
        }

        const assignBtn = document.getElementById('assignStoreGrpBtn');
        if (assignBtn) {
          assignBtn.addEventListener('click', () => {
            const stOpts = rows.map((r) => `<option value="${r.store_id}">${escapeHtml(r.store_code)} — ${escapeHtml(r.store_path || r.store_name)}</option>`).join('');
            const grpOpts = storeGroups.map((g) => `<option value="${g.group_id}">${escapeHtml(g.group_code)} — ${escapeHtml(g.group_name)}</option>`).join('');
            openGroupModal('ربط مخزن بمجموعة محاسبية', `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>المخزن</label><select name="store_id" class="input" required>${stOpts}</select></div>
                  <div class="field"><label>المجموعة المحاسبية</label><select name="group_id" class="input" required>${grpOpts}</select></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn erp-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">تأكيد الربط</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              await apiFetch('/api/groups/stores/assign', {
                method: 'POST',
                body: JSON.stringify({ store_id: Number(fd.get('store_id')), group_id: Number(fd.get('group_id')) }),
              });
              if (window.showToast) window.showToast('تم ربط المخزن بالمجموعة المحاسبية بنجاح.', 'success');
              close();
              load();
            }, 560);
          });
        }
        return;
      }

      container.innerHTML = `
        ${subTabsHtml}
        <div class="panel section-card">
          <div class="toolbar">
            <div class="toolbar-group">
              <input id="mSearch" class="input" style="width:280px;" placeholder="بحث بالاسم أو الكود أو المسار..." value="${escapeHtml(search)}">
              <span class="pill pill-transfer">إجمالي المخازن: ${rows.length}</span>
            </div>
            <div class="toolbar-group">
              <button id="toggleStoreViewBtn" type="button" class="btn">${viewMode === 'tree' ? '📋 عرض جدول' : '🌳 عرض شجري'}</button>
              ${item.can_add ? '<button id="impStoreBtn" type="button" class="btn">📤 استيراد Excel</button><button id="addStoreBtn" class="btn btn-primary">+ مخزن جديد</button>' : ''}
            </div>
          </div>
          <div id="storesTreeMount" style="display:${viewMode === 'tree' ? 'block' : 'none'};"></div>
          <div class="table-wrap" style="display:${viewMode === 'table' ? 'block' : 'none'};">
            <table>
              <thead><tr><th>الكود</th><th>المسار الشجري للمخزن</th><th>المجموعة المحاسبية</th><th>النوع</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((r) => {
                  const grp = storeToGrp.get(Number(r.store_id));
                  return `
                  <tr>
                    <td class="mono">${escapeHtml(r.store_code)}</td>
                    <td>${escapeHtml(r.store_path)}</td>
                    <td>${grp ? `<span class="pill pill-transfer">${escapeHtml(grp.group_name)}</span>` : '<span style="color:var(--muted);">افتراضي (1105)</span>'}</td>
                    <td><span class="pill ${r.is_leaf ? 'pill-ok' : 'pill-phase'}">${r.is_leaf ? 'تشغيلي طرفي' : 'مخزن أب'}</span></td>
                    <td><span class="pill ${r.is_active ? 'pill-ok' : 'pill-out'}">${r.is_active ? 'نشط' : 'معطّل'}</span></td>
                    <td class="action-btns">
                      ${item.can_edit ? `<button class="btn btn-sm edit-btn" data-id="${r.store_id}">تعديل</button>` : ''}
                      ${item.can_delete ? `<button class="btn btn-sm btn-danger del-btn" data-id="${r.store_id}">حذف</button>` : ''}
                    </td>
                  </tr>`;
                }).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--muted);">لا توجد مخازن مطابقة</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>`;

      container.querySelectorAll('.erp-subtab').forEach((b) => b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); }));
      const mSearchEl = document.getElementById('mSearch');
      const runMSearch = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; load(); }, 300) : ((v) => { search = v; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(mSearchEl, runMSearch) : mSearchEl.addEventListener('input', (e) => runMSearch(e.target.value));
      mSearchEl.addEventListener('change', (e) => { search = e.target.value; load(); });
      if (_mSnap && window.restoreInputFocus) window.restoreInputFocus(_mSnap);

      const showForm = async (existing = null, defaultParentId = null) => {
        const nextRes = existing ? { next_code: existing.store_code } : await apiFetch(`/api/master/stores/next-code?is_root=${!defaultParentId}`);
        const parentOpts = ['<option value="">— مخزن رئيسي (جذر) —</option>']
          .concat(rows.filter((x) => !existing || x.store_id !== existing.store_id)
            .map((x) => `<option value="${x.store_id}" ${((existing && existing.parent_store_id === x.store_id) || (!existing && defaultParentId === x.store_id)) ? 'selected' : ''}>${escapeHtml(x.store_path)}</option>`))
          .join('');
        openDynamicModal(existing ? 'تعديل مخزن' : 'إضافة مخزن جديد', `
          <form>
            <div class="field"><label>الكود التلقائي</label><input id="fCode" class="input mono" value="${escapeHtml(nextRes.next_code)}" disabled></div>
            <div class="field"><label>اسم المخزن</label><input name="store_name" class="input" value="${escapeHtml(existing ? existing.store_name : '')}" required></div>
            <div class="field"><label>المخزن الأب (اختياري)</label><select name="parent_store_id" id="fParent" class="select">${parentOpts}</select></div>
            ${existing ? `<div class="field"><label><input type="checkbox" name="is_active" class="perm-check" ${existing.is_active ? 'checked' : ''}> المخزن نشط</label></div>` : ''}
            <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:16px;"><button type="submit" class="btn btn-primary">حفظ</button></div>
          </form>`,
          async (form, close) => {
            const fd = new FormData(form);
            const payload = {
              store_name: fd.get('store_name'),
              parent_store_id: fd.get('parent_store_id') ? Number(fd.get('parent_store_id')) : null,
              is_active: existing ? form.querySelector('[name="is_active"]').checked : true,
            };
            await apiFetch(existing ? `/api/master/stores/${existing.store_id}` : '/api/master/stores', {
              method: existing ? 'PUT' : 'POST', body: JSON.stringify(payload),
            });
            close();
            load();
          });
        if (!existing) {
          document.getElementById('fParent').addEventListener('change', async (e) => {
            const r = await apiFetch(`/api/master/stores/next-code?is_root=${!e.target.value}`);
            document.getElementById('fCode').value = r.next_code;
          });
        }
      };

      const togBtn = document.getElementById('toggleStoreViewBtn');
      if (togBtn) togBtn.addEventListener('click', () => { viewMode = viewMode === 'tree' ? 'table' : 'tree'; load(); });

      const stMount = document.getElementById('storesTreeMount');
      if (stMount && viewMode === 'tree' && window.TreePro) {
        window.TreePro.render(stMount, {
          items: rows,
          idKey: 'store_id',
          parentKey: 'parent_store_id',
          labelKey: 'store_name',
          codeKey: 'store_code',
          storageKey: 'moit_tree_stores',
          iconFn: (n, hasKids) => hasKids ? '🏢' : '📦',
          badgeFn: (n) => {
            const g = storeToGrp.get(Number(n.store_id));
            return g ? `${n.is_leaf ? 'طرفي' : 'رئيسي'} · ${g.group_code}` : (n.is_leaf ? 'طرفي' : 'رئيسي');
          },
          actionsFn: (n) => {
            const acts = [];
            if (item.can_add) acts.push({ label: '+ فرع', title: 'إضافة مخزن فرعي', onClick: () => showForm(null, n.store_id) });
            if (item.can_edit) acts.push({ label: 'تعديل', onClick: () => showForm(n) });
            if (item.can_delete) acts.push({ label: 'حذف', cls: 'act-danger', onClick: async () => {
              if (!(await window.openGlassConfirmModal('هل تريد حذف هذا المخزن؟'))) return;
              await apiFetch(`/api/master/stores/${n.store_id}`, { method: 'DELETE' });
              load();
            }});
            return acts;
          },
        });
      }

      const impStoreBtn = document.getElementById('impStoreBtn');
      if (impStoreBtn && window.BulkImportPro) impStoreBtn.addEventListener('click', () => window.BulkImportPro.open({ entity: 'stores', canEdit: !!item.can_edit, onCommitted: () => load() }));
      const addBtn = document.getElementById('addStoreBtn');
      if (addBtn) addBtn.addEventListener('click', () => showForm(null));
      container.querySelectorAll('.edit-btn').forEach((b) => b.addEventListener('click', () => {
        showForm(rows.find((x) => x.store_id === Number(b.dataset.id)));
      }));
      container.querySelectorAll('.del-btn').forEach((b) => b.addEventListener('click', async () => {
        if (!(await window.openGlassConfirmModal('هل تريد حذف هذا المخزن؟'))) return;
        try { await apiFetch(`/api/master/stores/${b.dataset.id}`, { method: 'DELETE' }); load(); }
        catch (err) { if (window.showToast) window.showToast(err.message || 'حدث خطأ أثناء التنفيذ.', 'error'); }
      }));
    }
    await load();
  }

  async function renderCategories(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeSubTab = 'categories';
    let search = '';
    let viewMode = 'tree';
    let itemGroups = [];
    let accounts = [];

    async function fetchItemGroupMeta() {
      const [gRes, aRes] = await Promise.all([
        apiFetch('/api/groups/item-accounting').catch(() => ({ items: [] })),
        apiFetch('/api/accounting/accounts?include_inactive=false').catch(() => ({ items: [] })),
      ]);
      itemGroups = gRes.items || [];
      accounts = (aRes.items || aRes || []).filter((a) => a.allow_posting !== false);
    }

    function openGroupModal(title, bodyHtml, onSubmit, widthPx = 700) {
      if (window.GlassModalPro) {
        return window.GlassModalPro.open({ title, bodyHtml, onSubmit, widthPx, errorFallback: 'تعذّر حفظ مجموعة الأصناف المحاسبية.' });
      }
      return openDynamicModal(title, bodyHtml, onSubmit, true);
    }

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'cSearch');
      const [data] = await Promise.all([
        apiFetch(`/api/master/categories?search=${encodeURIComponent(search)}`),
        fetchItemGroupMeta(),
      ]);
      const rows = data.items || [];
      const accMap = new Map(accounts.map((a) => [Number(a.account_id), a]));
      const catToGrp = new Map();
      itemGroups.forEach((g) => (g.assigned_category_ids || []).forEach((cid) => catToGrp.set(Number(cid), g)));
      if (currentSearch && !currentSearch()) return;
      const _cSnap = window.captureInputFocus ? window.captureInputFocus() : null;

      const subTabsHtml = `
        <div class="erp-subtabs" role="tablist">
          <button type="button" class="erp-subtab ${activeSubTab === 'categories' ? 'active' : ''}" data-subtab="categories">🏷️ شجرة التصنيفات (${rows.length})</button>
          <button type="button" class="erp-subtab ${activeSubTab === 'groups' ? 'active' : ''}" data-subtab="groups">📊 مجموعات الأصناف المحاسبية (${itemGroups.length})</button>
        </div>`;

      if (activeSubTab === 'groups') {
        const accLabel = (aid, fb) => {
          const a = accMap.get(Number(aid));
          return a ? `${a.account_code} — ${a.account_name}` : (aid ? `#${aid}` : fb);
        };
        const catNameMap = new Map(rows.map((r) => [Number(r.category_id), r.category_name]));

        container.innerHTML = `
          ${subTabsHtml}
          <div class="panel section-card">
            <div class="toolbar">
              <div class="toolbar-group">
                <span style="font-weight:700;color:var(--text);">مجموعات الأصناف المحاسبية (توجيه المخزون والمبيعات والتكلفة وفروقات الجرد)</span>
              </div>
              <div class="toolbar-group" style="display:flex;gap:8px;flex-wrap:wrap;">
                ${item.can_edit ? '<button id="assignCatGrpBtn" type="button" class="btn">🔗 ربط تصنيف بمجموعة</button>' : ''}
                ${item.can_add ? '<button id="addItemAcctGroupBtn" type="button" class="btn btn-primary">+ مجموعة أصناف محاسبية</button>' : ''}
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>الكود</th><th>اسم المجموعة</th><th>حساب المخزون</th><th>إيراد المبيعات</th><th>تكلفة المبيعات (COGS)</th><th>فروقات الجرد</th><th>التصنيفات المرتبطة</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${itemGroups.map((g) => {
                    const linked = (g.assigned_category_ids || []).map((cid) => catNameMap.get(Number(cid)) || `#${cid}`).join('، ');
                    return `
                      <tr>
                        <td class="mono" style="font-weight:700;">${escapeHtml(g.group_code)}</td>
                        <td style="font-weight:700;">${escapeHtml(g.group_name)}</td>
                        <td class="mono">${escapeHtml(accLabel(g.inventory_account_id, '1105'))}</td>
                        <td class="mono">${escapeHtml(accLabel(g.sales_revenue_account_id, '4101'))}</td>
                        <td class="mono">${escapeHtml(accLabel(g.cogs_account_id, '5101'))}</td>
                        <td class="mono">${escapeHtml(accLabel(g.variance_account_id, '5101'))}</td>
                        <td>${linked ? `<span class="pill pill-transfer">${escapeHtml(linked)}</span>` : '<span style="color:var(--muted);">غير مرتبط</span>'}</td>
                        <td>${item.can_edit ? `<button type="button" class="btn btn-sm edit-item-grp-btn" data-id="${g.group_id}">✏️ تعديل</button>` : '—'}</td>
                      </tr>`;
                  }).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:20px;">لا توجد مجموعات أصناف محاسبية مسجلة.</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>`;

        container.querySelectorAll('.erp-subtab').forEach((b) => b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); }));

        container.querySelectorAll('.edit-item-grp-btn').forEach((btn) => {
          btn.addEventListener('click', () => {
            const g = itemGroups.find((x) => Number(x.group_id) === Number(btn.dataset.id));
            if (!g) return;
            const accOptsById = (curId) => accounts.map((a) => `<option value="${a.account_id}" ${Number(a.account_id) === Number(curId) ? 'selected' : ''}>${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`).join('');
            openGroupModal(`تعديل مجموعة الأصناف المحاسبية — ${g.group_code}`, `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>كود المجموعة</label><input name="group_code" class="input mono" required value="${escapeHtml(g.group_code)}"></div>
                  <div class="field"><label>اسم المجموعة</label><input name="group_name" class="input" required value="${escapeHtml(g.group_name)}"></div>
                  <div class="field"><label>حساب المخزون</label><select name="inventory_account_id" class="input"><option value="">— افتراضي (1105) —</option>${accOptsById(g.inventory_account_id)}</select></div>
                  <div class="field"><label>حساب إيراد المبيعات</label><select name="sales_revenue_account_id" class="input"><option value="">— افتراضي (4101) —</option>${accOptsById(g.sales_revenue_account_id)}</select></div>
                  <div class="field"><label>حساب تكلفة المبيعات (COGS)</label><select name="cogs_account_id" class="input"><option value="">— افتراضي (5101) —</option>${accOptsById(g.cogs_account_id)}</select></div>
                  <div class="field"><label>حساب فروقات الجرد</label><select name="variance_account_id" class="input"><option value="">— افتراضي (5101) —</option>${accOptsById(g.variance_account_id)}</select></div>
                  <div class="field"><label>الحالة</label><select name="is_active" class="input"><option value="1" ${g.is_active !== false ? 'selected' : ''}>نشطة</option><option value="0" ${g.is_active === false ? 'selected' : ''}>موقوفة</option></select></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn erp-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ التعديلات</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              await apiFetch(`/api/groups/item-accounting/${g.group_id}`, {
                method: 'PUT',
                body: JSON.stringify({
                  group_code: fd.get('group_code'),
                  group_name: fd.get('group_name'),
                  inventory_account_id: fd.get('inventory_account_id') ? Number(fd.get('inventory_account_id')) : null,
                  sales_revenue_account_id: fd.get('sales_revenue_account_id') ? Number(fd.get('sales_revenue_account_id')) : null,
                  cogs_account_id: fd.get('cogs_account_id') ? Number(fd.get('cogs_account_id')) : null,
                  variance_account_id: fd.get('variance_account_id') ? Number(fd.get('variance_account_id')) : null,
                  is_active: fd.get('is_active') === '1',
                }),
              });
              close();
              if (window.showToast) window.showToast('تم تحديث مجموعة الأصناف المحاسبية بنجاح', 'success');
              await load();
            });
          });
        });

        const addGrpBtn = document.getElementById('addItemAcctGroupBtn');
        if (addGrpBtn) {
          addGrpBtn.addEventListener('click', () => {
            const accOpts = (defCode) => accounts.map((a) => `<option value="${a.account_id}" ${a.account_code === defCode ? 'selected' : ''}>${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`).join('');
            openGroupModal('إضافة مجموعة أصناف محاسبية جديدة', `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>كود المجموعة (مثل ITM-ELEC)</label><input name="group_code" class="input mono" required placeholder="ITM-ELEC"></div>
                  <div class="field"><label>اسم المجموعة</label><input name="group_name" class="input" required placeholder="الأجهزة والمعدات التقنية"></div>
                  <div class="field"><label>حساب المخزون</label><select name="inventory_account_id" class="input"><option value="">— 1105 الافتراضي —</option>${accOpts('1105')}</select></div>
                  <div class="field"><label>حساب إيراد المبيعات</label><select name="sales_revenue_account_id" class="input"><option value="">— 4101 الافتراضي —</option>${accOpts('4101')}</select></div>
                  <div class="field"><label>حساب تكلفة المبيعات (COGS)</label><select name="cogs_account_id" class="input"><option value="">— 5101 الافتراضي —</option>${accOpts('5101')}</select></div>
                  <div class="field"><label>حساب فروقات الجرد</label><select name="variance_account_id" class="input"><option value="">— 5101 الافتراضي —</option>${accOpts('5101')}</select></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn erp-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">حفظ المجموعة</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              await apiFetch('/api/groups/item-accounting', {
                method: 'POST',
                body: JSON.stringify({
                  group_code: String(fd.get('group_code') || '').trim().toUpperCase(),
                  group_name: String(fd.get('group_name') || '').trim(),
                  inventory_account_id: fd.get('inventory_account_id') ? Number(fd.get('inventory_account_id')) : null,
                  sales_revenue_account_id: fd.get('sales_revenue_account_id') ? Number(fd.get('sales_revenue_account_id')) : null,
                  cogs_account_id: fd.get('cogs_account_id') ? Number(fd.get('cogs_account_id')) : null,
                  variance_account_id: fd.get('variance_account_id') ? Number(fd.get('variance_account_id')) : null,
                }),
              });
              if (window.showToast) window.showToast('تمت إضافة مجموعة الأصناف المحاسبية بنجاح.', 'success');
              if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم حفظ مجموعة الأصناف ✓');
              close();
              load();
            }, 720);
          });
        }

        const assignBtn = document.getElementById('assignCatGrpBtn');
        if (assignBtn) {
          assignBtn.addEventListener('click', () => {
            const catOpts = rows.map((r) => `<option value="${r.category_id}">${escapeHtml(r.category_code)} — ${escapeHtml(r.category_path || r.category_name)}</option>`).join('');
            const grpOpts = itemGroups.map((g) => `<option value="${g.group_id}">${escapeHtml(g.group_code)} — ${escapeHtml(g.group_name)}</option>`).join('');
            openGroupModal('ربط تصنيف أصناف بمجموعة محاسبية', `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>التصنيف</label><select name="category_id" class="input" required>${catOpts}</select></div>
                  <div class="field"><label>المجموعة المحاسبية</label><select name="group_id" class="input" required>${grpOpts}</select></div>
                </div>
                <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
                  <button type="button" class="btn erp-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">تأكيد الربط</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              await apiFetch('/api/groups/item-accounting/assign', {
                method: 'POST',
                body: JSON.stringify({ category_id: Number(fd.get('category_id')), group_id: Number(fd.get('group_id')) }),
              });
              if (window.showToast) window.showToast('تم ربط التصنيف بالمجموعة المحاسبية بنجاح.', 'success');
              close();
              load();
            }, 560);
          });
        }
        return;
      }

      container.innerHTML = `
        ${subTabsHtml}
        <div class="panel section-card">
          <div class="toolbar">
            <div class="toolbar-group">
              <input id="cSearch" class="input" style="width:280px;" placeholder="بحث في التصنيفات..." value="${escapeHtml(search)}">
              <span class="pill pill-transfer">التصنيفات: ${rows.length}</span>
            </div>
            <div class="toolbar-group">
              <button id="toggleCatViewBtn" type="button" class="btn">${viewMode === 'tree' ? '📋 عرض جدول' : '🌳 عرض شجري'}</button>
              ${item.can_add ? '<button id="impCatBtn" type="button" class="btn">📤 استيراد Excel</button><button id="addCatBtn" class="btn btn-primary">+ تصنيف جديد</button>' : ''}
            </div>
          </div>
          <div id="catsTreeMount" style="display:${viewMode === 'tree' ? 'block' : 'none'};"></div>
          <div class="table-wrap" style="display:${viewMode === 'table' ? 'block' : 'none'};">
            <table>
              <thead><tr><th>الكود</th><th>المسار الشجري للتصنيف</th><th>المجموعة المحاسبية</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((r) => {
                  const grp = catToGrp.get(Number(r.category_id));
                  return `
                  <tr>
                    <td class="mono">${escapeHtml(r.category_code)}</td>
                    <td>${escapeHtml(r.category_path)}</td>
                    <td>${grp ? `<span class="pill pill-transfer">${escapeHtml(grp.group_name)}</span>` : '<span style="color:var(--muted);">افتراضي</span>'}</td>
                    <td><span class="pill ${r.is_active ? 'pill-ok' : 'pill-out'}">${r.is_active ? 'نشط' : 'معطّل'}</span></td>
                    <td class="action-btns">
                      ${item.can_edit ? `<button class="btn btn-sm edit-btn" data-id="${r.category_id}">تعديل</button>` : ''}
                      ${item.can_delete ? `<button class="btn btn-sm btn-danger del-btn" data-id="${r.category_id}">حذف</button>` : ''}
                    </td>
                  </tr>`;
                }).join('')}
              </tbody>
            </table>
          </div>
        </div>`;

      container.querySelectorAll('.erp-subtab').forEach((b) => b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); }));
      const cSearchEl = document.getElementById('cSearch');
      const runCSearch = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; load(); }, 300) : ((v) => { search = v; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(cSearchEl, runCSearch) : cSearchEl.addEventListener('input', (e) => runCSearch(e.target.value));
      cSearchEl.addEventListener('change', (e) => { search = e.target.value; load(); });
      if (_cSnap && window.restoreInputFocus) window.restoreInputFocus(_cSnap);

      const showForm = async (existing = null) => {
        const nextRes = existing ? { next_code: existing.category_code } : await apiFetch('/api/master/categories/next-code?is_root=true');
        const parentOpts = ['<option value="">— تصنيف رئيسي —</option>']
          .concat(rows.filter((x) => !existing || x.category_id !== existing.category_id)
            .map((x) => `<option value="${x.category_id}" ${existing && existing.parent_category_id === x.category_id ? 'selected' : ''}>${escapeHtml(x.category_path)}</option>`))
          .join('');
        openDynamicModal(existing ? 'تعديل تصنيف' : 'إضافة تصنيف جديد', `
          <form>
            <div class="field"><label>الكود التلقائي</label><input id="fcCode" class="input mono" value="${escapeHtml(nextRes.next_code)}" disabled></div>
            <div class="field"><label>اسم التصنيف</label><input name="category_name" class="input" value="${escapeHtml(existing ? existing.category_name : '')}" required></div>
            <div class="field"><label>التصنيف الأب</label><select name="parent_category_id" id="fcParent" class="select">${parentOpts}</select></div>
            ${existing ? `<div class="field"><label><input type="checkbox" name="is_active" class="perm-check" ${existing.is_active ? 'checked' : ''}> التصنيف نشط</label></div>` : ''}
            <div style="display:flex;justify-content:flex-end;margin-top:16px;"><button type="submit" class="btn btn-primary">حفظ</button></div>
          </form>`,
          async (form, close) => {
            const fd = new FormData(form);
            await apiFetch(existing ? `/api/master/categories/${existing.category_id}` : '/api/master/categories', {
              method: existing ? 'PUT' : 'POST',
              body: JSON.stringify({
                category_name: fd.get('category_name'),
                parent_category_id: fd.get('parent_category_id') ? Number(fd.get('parent_category_id')) : null,
                is_active: existing ? form.querySelector('[name="is_active"]').checked : true,
              }),
            });
            close();
            load();
          });
        if (!existing) {
          document.getElementById('fcParent').addEventListener('change', async (e) => {
            const r = await apiFetch(`/api/master/categories/next-code?is_root=${!e.target.value}`);
            document.getElementById('fcCode').value = r.next_code;
          });
        }
      };

      const togBtn = document.getElementById('toggleCatViewBtn');
      if (togBtn) togBtn.addEventListener('click', () => { viewMode = viewMode === 'tree' ? 'table' : 'tree'; load(); });

      const catMount = document.getElementById('catsTreeMount');
      if (catMount && viewMode === 'tree' && window.TreePro) {
        window.TreePro.render(catMount, {
          items: rows,
          idKey: 'category_id',
          parentKey: 'parent_category_id',
          labelKey: 'category_name',
          codeKey: 'category_code',
          storageKey: 'moit_tree_cats',
          iconFn: (n, hasKids) => hasKids ? '📂' : '🏷️',
          badgeFn: (n) => {
            const g = catToGrp.get(Number(n.category_id));
            return g ? g.group_code : (n.is_active ? 'نشط' : 'معطّل');
          },
          actionsFn: (n) => {
            const acts = [];
            if (item.can_edit) acts.push({ label: 'تعديل', onClick: () => showForm(n) });
            if (item.can_delete) acts.push({ label: 'حذف', cls: 'act-danger', onClick: async () => {
              if (!(await window.openGlassConfirmModal('هل تريد حذف هذا التصنيف؟'))) return;
              await apiFetch(`/api/master/categories/${n.category_id}`, { method: 'DELETE' });
              load();
            }});
            return acts;
          },
        });
      }

      const impCatBtn = document.getElementById('impCatBtn');
      if (impCatBtn && window.BulkImportPro) impCatBtn.addEventListener('click', () => window.BulkImportPro.open({ entity: 'categories', canEdit: !!item.can_edit, onCommitted: () => load() }));
      const addBtn = document.getElementById('addCatBtn');
      if (addBtn) addBtn.addEventListener('click', () => showForm(null));
      container.querySelectorAll('.edit-btn').forEach((b) => b.addEventListener('click', () => {
        showForm(rows.find((x) => x.category_id === Number(b.dataset.id)));
      }));
      container.querySelectorAll('.del-btn').forEach((b) => b.addEventListener('click', async () => {
        if (!(await window.openGlassConfirmModal('هل تريد حذف هذا التصنيف؟'))) return;
        try { await apiFetch(`/api/master/categories/${b.dataset.id}`, { method: 'DELETE' }); load(); }
        catch (err) { if (window.showToast) window.showToast(err.message || 'حدث خطأ أثناء التنفيذ.', 'error'); }
      }));
    }
    await load();
  }

  async function renderUnits(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    async function load() {
      const data = await apiFetch('/api/master/units');
      const rows = data.items || [];
      const __fSnap = window.captureInputFocus ? window.captureInputFocus() : null;
      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar">
            <span class="pill pill-transfer">وحدات القياس المعرّفة: ${rows.length}</span>
            <div class="toolbar-group">${item.can_add ? '<button id="impUnitBtn" type="button" class="btn">📤 استيراد Excel</button><button id="addUnitBtn" class="btn btn-primary">+ وحدة قياس جديدة</button>' : ''}</div>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>الرقم</th><th>اسم الوحدة</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((r) => `
                  <tr>
                    <td class="mono">${r.unit_id}</td>
                    <td>${escapeHtml(r.unit_name)}</td>
                    <td><span class="pill ${r.is_active ? 'pill-ok' : 'pill-out'}">${r.is_active ? 'نشطة' : 'معطّلة'}</span></td>
                    <td class="action-btns">
                      ${item.can_edit ? `<button class="btn btn-sm edit-btn" data-id="${r.unit_id}">تعديل</button>` : ''}
                      ${item.can_delete ? `<button class="btn btn-sm btn-danger del-btn" data-id="${r.unit_id}">حذف</button>` : ''}
                    </td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </div>`;

      const showForm = (existing = null) => {
        openDynamicModal(existing ? 'تعديل وحدة قياس' : 'إضافة وحدة قياس', `
          <form>
            <div class="field"><label>اسم الوحدة</label><input name="unit_name" class="input" value="${escapeHtml(existing ? existing.unit_name : '')}" required></div>
            ${existing ? `<div class="field"><label><input type="checkbox" name="is_active" class="perm-check" ${existing.is_active ? 'checked' : ''}> الوحدة نشطة</label></div>` : ''}
            <div style="display:flex;justify-content:flex-end;margin-top:16px;"><button type="submit" class="btn btn-primary">حفظ</button></div>
          </form>`,
          async (form, close) => {
            const fd = new FormData(form);
            await apiFetch(existing ? `/api/master/units/${existing.unit_id}` : '/api/master/units', {
              method: existing ? 'PUT' : 'POST',
              body: JSON.stringify({
                unit_name: fd.get('unit_name'),
                is_active: existing ? form.querySelector('[name="is_active"]').checked : true,
              }),
            });
            close();
            load();
          });
      };

      const impUnitBtn = document.getElementById('impUnitBtn');
      if (impUnitBtn && window.BulkImportPro) impUnitBtn.addEventListener('click', () => window.BulkImportPro.open({ entity: 'units', canEdit: !!item.can_edit, onCommitted: () => load() }));
      const addBtn = document.getElementById('addUnitBtn');
      if (addBtn) addBtn.addEventListener('click', () => showForm(null));
      container.querySelectorAll('.edit-btn').forEach((b) => b.addEventListener('click', () => {
        showForm(rows.find((x) => x.unit_id === Number(b.dataset.id)));
      }));
      container.querySelectorAll('.del-btn').forEach((b) => b.addEventListener('click', async () => {
        if (!(await window.openGlassConfirmModal('حذف هذه الوحدة؟'))) return;
        try { await apiFetch(`/api/master/units/${b.dataset.id}`, { method: 'DELETE' }); load(); }
        catch (err) { if (window.showToast) window.showToast(err.message || 'حدث خطأ أثناء التنفيذ.', 'error'); }
      }));
    }
    await load();
  }

  async function renderItems(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let search = '';
    let page = 1;
    let pageSize = window.PagerPro ? window.PagerPro.getSavedSize('moit_ps_items', 25) : 25;

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'iSearch');
      const data = await apiFetch(`/api/master/items?search=${encodeURIComponent(search)}&page=${page}&page_size=${pageSize}`);
      const rows = data.items || [];
      const totalCount = data.total_count ?? rows.length;
      const totalPages = data.total_pages ?? 1;
      page = data.page ?? page;
      const cats = data.categories || [];
      const units = data.units || [];

      if (currentSearch && !currentSearch()) return;
      const _iSnap = window.captureInputFocus ? window.captureInputFocus() : null;
      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar">
            <div class="toolbar-group">
              <input id="iSearch" class="input" style="width:280px;" placeholder="بحث بالكود أو اسم الصنف..." value="${escapeHtml(search)}">
              <span class="pill pill-transfer">الإجمالي: ${totalCount}</span><span class="pill pill-ok">نشطة: ${rows.filter((x) => x.is_active).length}</span><span class="pill pill-out">موقوفة: ${rows.filter((x) => !x.is_active).length}</span>
            </div>
            <div class="toolbar-group">${item.can_print ? '<button id="batchBarcodeBtn" type="button" class="btn">🏷️ طباعة ملصقات</button>' : ''}${item.can_add ? '<button id="impItemBtn" type="button" class="btn">📤 استيراد Excel</button><button id="addItemBtn" type="button" class="btn btn-primary">+ صنف جديد</button>' : ''}</div>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>الكود</th><th>اسم الصنف</th><th>التصنيف</th><th>الوحدة الافتراضية</th><th>وحدات التحويل</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((r) => `
                  <tr>
                    <td class="mono">${escapeHtml(r.item_code)}</td>
                    <td><button type="button" class="item360-link" data-iid="${r.item_id}" title="عرض بطاقة الصنف الشاملة 360°">${escapeHtml(r.item_name)} <span style="font-size:11px;color:#2DD4BF;">360°</span></button></td>
                    <td>${escapeHtml(r.category_path)}</td>
                    <td>${escapeHtml(r.unit_name)}</td>
                    <td><button type="button" class="btn btn-sm units-btn" data-id="${r.item_id}">إدارة الوحدات (${r.units_count ?? 1})</button> ${item.can_print ? `<button type="button" class="btn btn-sm bc-btn" data-id="${r.item_id}" title="طباعة ملصق باركود/QR">🏷️</button>` : ''}</td>
                    <td><span class="pill ${r.is_active ? 'pill-ok' : 'pill-out'}">${r.is_active ? 'نشط' : 'معطّل'}</span></td>
                    <td class="action-btns">
                      ${item.can_edit ? `<button class="btn btn-sm edit-btn" data-id="${r.item_id}">تعديل</button>` : ''} ${item.can_delete ? `<button class="btn btn-sm btn-danger del-item" data-id="${r.item_id}">حذف</button>` : ''}
                    </td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </div>`;

      const iSearchEl = document.getElementById('iSearch');
      const runISearch = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; page = 1; load(); }, 300) : ((v) => { search = v; page = 1; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(iSearchEl, runISearch) : iSearchEl.addEventListener('input', (e) => runISearch(e.target.value));
      iSearchEl.addEventListener('change', (e) => { search = e.target.value; page = 1; load(); });
      if (_iSnap && window.restoreInputFocus) window.restoreInputFocus(_iSnap);
      if (window.PagerPro) {
        const iPager = document.createElement('div');
        container.querySelector('.section-card').appendChild(iPager);
        window.PagerPro.render(iPager, {
          page, pageSize, totalCount, totalPages, storageKey: 'moit_ps_items',
          onChange: (p, ps) => { page = p; pageSize = ps; load(); },
        });
      }

      const showForm = (existing = null) => {
        const catOpts = cats.map((c) => `<option value="${c.category_id}" ${existing && existing.category_id === c.category_id ? 'selected' : ''}>${escapeHtml(c.category_path)}</option>`).join('');
        const unitOpts = units.map((u) => `<option value="${u.unit_id}" ${existing && existing.unit_id === u.unit_id ? 'selected' : ''}>${escapeHtml(u.unit_name)}</option>`).join('');
        openDynamicModal(existing ? 'تعديل صنف' : 'إضافة صنف جديد', `
          <form>
            <div class="field"><label>كود الصنف / الباركود</label><input class="input mono" value="${escapeHtml(existing ? existing.item_code : data.next_code)}" disabled></div>
            <div class="field"><label>اسم الصنف</label><input name="item_name" class="input" value="${escapeHtml(existing ? existing.item_name : '')}" required></div>
            <div class="form-grid-2">
              <div class="field"><label>التصنيف</label><select name="category_id" class="select">${catOpts}</select></div>
              <div class="field"><label>الوحدة الافتراضية</label><select name="unit_id" class="select">${unitOpts}</select></div>
            </div>
            ${existing ? `<div class="field"><label><input type="checkbox" name="is_active" class="perm-check" ${existing.is_active ? 'checked' : ''}> الصنف نشط</label></div>` : ''}
            <div style="display:flex;justify-content:flex-end;margin-top:16px;"><button type="submit" class="btn btn-primary">حفظ الصنف</button></div>
          </form>`,
          async (form, close) => {
            const fd = new FormData(form);
            await apiFetch(existing ? `/api/master/items/${existing.item_id}` : '/api/master/items', {
              method: existing ? 'PUT' : 'POST',
              body: JSON.stringify({
                item_name: fd.get('item_name'),
                category_id: Number(fd.get('category_id')),
                unit_id: Number(fd.get('unit_id')),
                is_active: existing ? form.querySelector('[name="is_active"]').checked : true,
              }),
            });
            close();
            load();
          });
      };

      const openUnitBarcodeModal = async (rec, u) => {
        const endpoint = `/api/master/items/units/${u.item_unit_id}/barcodes`;
        const res = await apiFetch(endpoint);
        const codes = res.items || [];
        const modal = openDynamicModal('باركود الوحدة — ' + u.unit_name, `
          <p style="color:var(--muted);">ربط رمز مسح مستقل بهذه الوحدة. الأصفار البادئة محفوظة.</p>
          <div class="table-wrap"><table><thead><tr><th>الباركود</th><th>الإجراء</th></tr></thead><tbody>
          ${codes.map(b=>`<tr><td class="mono">${escapeHtml(b.barcode)}</td><td>${item.can_delete ? `<button type="button" class="btn btn-sm btn-danger del-unit-code" data-code="${escapeHtml(b.barcode)}">إلغاء الربط</button>` : ''}</td></tr>`).join('') || '<tr><td colspan="2">لا توجد أكواد مرتبطة</td></tr>'}
          </tbody></table></div>
          ${item.can_edit ? '<form><div class="field"><label>باركود الوحدة</label><input name="barcode" class="input mono" type="text" maxlength="64" pattern="[A-Za-z0-9._-]+" required></div><button type="submit" class="btn btn-primary">ربط الباركود</button></form>' : ''}
          <button type="button" class="btn" id="backToItemUnits">العودة إلى الوحدات</button>`, async(form,close)=>{
            await apiFetch(endpoint,{method:'POST',body:JSON.stringify({barcode:new FormData(form).get('barcode')})});
            close(); await openUnitBarcodeModal(rec,u);
          });
        modal.backdrop.querySelector('#backToItemUnits').addEventListener('click',async()=>{
          modal.close(); await openUnitsModal(rec);
        });
        modal.backdrop.querySelectorAll('.del-unit-code').forEach(btn=>btn.addEventListener('click',async()=>{
          if (typeof window.openGlassConfirmModal!=='function' || !await window.openGlassConfirmModal('إلغاء ربط هذا الباركود؟')) return;
          btn.disabled=true;
          try {
            await apiFetch(endpoint+'/'+encodeURIComponent(btn.dataset.code),{method:'DELETE'});
            modal.close(); await openUnitBarcodeModal(rec,u);
          } catch(err) { if(window.showToast) window.showToast(err.message,'error'); btn.disabled=false; }
        }));
      };
      const openUnitsModal = async (rec) => {
        const res = await apiFetch(`/api/master/items/${rec.item_id}/units`);
        const iuRows = res.items || [];
        const unitOpts = units.map((u) => `<option value="${u.unit_id}">${escapeHtml(u.unit_name)}</option>`).join('');
        const { close } = openDynamicModal(`وحدات ومعاملات التحويل — ${escapeHtml(rec.item_name)}`, `
          <div class="table-wrap" style="margin-bottom:18px;">
            <table>
              <thead><tr><th>الوحدة</th><th>معامل التحويل</th><th>افتراضية</th><th>الباركود</th><th>حذف</th></tr></thead>
              <tbody>
                ${iuRows.map((u) => `
                  <tr>
                    <td>${escapeHtml(u.unit_name)}</td>
                    <td class="mono">${u.conversion_factor}</td>
                    <td>${u.is_default ? '<span class="pill pill-ok">افتراضية</span>' : '—'}</td>
                    <td><button type="button" class="btn btn-sm unit-barcode-btn" data-iuid="${u.item_unit_id}">إدارة الباركود</button></td>
                    <td>${item.can_delete ? `<button type="button" class="btn btn-sm btn-danger del-iu" data-iuid="${u.item_unit_id}">حذف</button>` : ''}</td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>
          ${item.can_edit ? `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>إضافة وحدة فرعية</label><select name="unit_id" class="select">${unitOpts}</select></div>
              <div class="field"><label>معامل التحويل للوحدة الأساسية</label><input name="conversion_factor" type="number" step="0.01" min="0.01" value="1" class="input mono" required></div>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <label><input type="checkbox" name="is_default" class="perm-check"> تعيين كوحدة افتراضية</label>
              <button type="submit" class="btn btn-primary">+ ربط الوحدة</button>
            </div>
          </form>` : ''}`,
          async (form, closeModal) => {
            const fd = new FormData(form);
            await apiFetch(`/api/master/items/${rec.item_id}/units`, {
              method: 'POST',
              body: JSON.stringify({
                unit_id: Number(fd.get('unit_id')),
                conversion_factor: Number(fd.get('conversion_factor')),
                is_default: form.querySelector('[name="is_default"]').checked,
              }),
            });
            closeModal();
            openUnitsModal(rec);
            load();
          }, true);
        document.querySelectorAll('.unit-barcode-btn').forEach(btn=>btn.addEventListener('click',async()=>{
          const unit=iuRows.find(u=>Number(u.item_unit_id)===Number(btn.dataset.iuid));
          if(!unit) return;
          try { await openUnitBarcodeModal(rec,unit); }
          catch(err) { if(window.showToast) window.showToast(err.message,'error'); }
        }));
        document.querySelectorAll('.del-iu').forEach((b) => b.addEventListener('click', async () => {
          await apiFetch(`/api/master/items/units/${b.dataset.iuid}`, { method: 'DELETE' });
          close();
          openUnitsModal(rec);
          load();
        }));
      };

      const batchBcBtn = document.getElementById('batchBarcodeBtn');
      if (batchBcBtn && window.BarcodePro) {
        batchBcBtn.addEventListener('click', () => window.BarcodePro.openLabelStudioModal(rows, [], document.getElementById('brandOrg')?.textContent || ''));
      }
      container.querySelectorAll('.bc-btn').forEach((b) => b.addEventListener('click', () => {
        if (!window.BarcodePro) return;
        const it = rows.find((x) => x.item_id === Number(b.dataset.id));
        if (it) window.BarcodePro.openLabelStudioModal(rows, [it.item_id], document.getElementById('brandOrg')?.textContent || '');
      }));
      const impItemBtn = document.getElementById('impItemBtn');
      if (impItemBtn && window.BulkImportPro) impItemBtn.addEventListener('click', () => window.BulkImportPro.open({ entity: 'items', canEdit: !!item.can_edit, onCommitted: () => load() }));
      const addBtn = document.getElementById('addItemBtn');
      if (addBtn) addBtn.addEventListener('click', () => showForm(null));
      container.querySelectorAll('.edit-btn').forEach((b) => b.addEventListener('click', () => {
        showForm(rows.find((x) => x.item_id === Number(b.dataset.id)));
      }));
      container.querySelectorAll('.item360-link').forEach((el) => el.addEventListener('click', () => {
        if (window.ItemDrawer360) window.ItemDrawer360.open(Number(el.dataset.iid), apiFetch);
      }));
      container.querySelectorAll('.del-item').forEach((b) => b.addEventListener('click', async () => {
        if (!(await window.openGlassConfirmModal('الحذف مسموح فقط للصنف غير المستخدم في حركات أو أرصدة. هل تريد المتابعة؟'))) return;
        try {
          await apiFetch(`/api/master/items/${b.dataset.id}`, { method: 'DELETE' });
          if (window.showToast) window.showToast('تم حذف الصنف غير المستخدم بنجاح.');
          load();
        } catch (err) {
          if (window.showToast) window.showToast(err.message || 'تعذّر حذف الصنف.', 'error');
        }
      }));
      container.querySelectorAll('.units-btn').forEach((b) => b.addEventListener('click', () => {
        openUnitsModal(rows.find((x) => x.item_id === Number(b.dataset.id)));
      }));
    }
    await load();
  }

  async function renderLookups(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeTab = 'directors';

    async function load() {
      const isVeh = activeTab === 'vehicles';
      const data = await apiFetch(isVeh ? '/api/master/vehicles' : `/api/master/lookups/${activeTab}`);
      const rows = data.items || [];

      const __fSnap = window.captureInputFocus ? window.captureInputFocus() : null;
      container.innerHTML = `
        <div class="panel section-card">
          <div class="tabs-bar">
            ${LOOKUP_TABS.map((t) => `<button type="button" class="tab-btn ${t.key === activeTab ? 'active' : ''}" data-tab="${t.key}">${t.title}</button>`).join('')}
          </div>
          <div class="toolbar">
            <span class="pill pill-transfer">عدد السجلات: ${rows.length}</span>
            <div class="toolbar-group">${item.can_add ? `<button id="impLkpBtn" type="button" class="btn">📤 استيراد Excel</button><button id="addLkpBtn" class="btn btn-primary">+ إضافة ${isVeh ? 'مركبة' : 'سجل جديد'}</button>` : ''}</div>
          </div>
          <div class="table-wrap">
            ${isVeh ? `
              <table>
                <thead><tr><th>الرقم المميز</th><th>رقم اللوحة</th><th>النوع</th><th>الموديل</th><th>اللون</th><th>السنة</th><th>آخر عداد</th><th>تاريخ آخر زيت</th><th>الحالة</th><th>تعديل</th></tr></thead>
                <tbody>
                  ${rows.map((v) => `
                    <tr>
                      <td class="mono">${escapeHtml(v.unique_no)}</td>
                      <td>${escapeHtml(v.plate_no || '—')}</td>
                      <td>${escapeHtml(v.vehicle_type || '—')}</td>
                      <td>${escapeHtml(v.model || '—')}</td>
                      <td>${escapeHtml(v.color || '—')}</td>
                      <td class="mono">${v.manufacture_year || '—'}</td>
                      <td class="mono">${v.last_meter != null ? v.last_meter + ' كم' : '—'}</td>
                      <td class="mono">${escapeHtml(v.last_oil_change_date || '—')}</td>
                      <td><span class="pill ${v.is_active ? 'pill-ok' : 'pill-out'}">${v.is_active ? 'نشطة' : 'معطّلة'}</span></td>
                      <td>${item.can_edit ? `<button class="btn btn-sm edit-v" data-id="${v.vehicle_id}">تعديل</button>` : ''}</td>
                    </tr>`).join('')}
                </tbody>
              </table>` : `
              <table>
                <thead><tr><th>الرقم</th><th>الاسم</th><th>الحالة</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${rows.map((r) => `
                    <tr>
                      <td class="mono">${r.id}</td>
                      <td>${escapeHtml(r.name)}</td>
                      <td><span class="pill ${r.is_active ? 'pill-ok' : 'pill-out'}">${r.is_active ? 'نشط' : 'معطّل'}</span></td>
                      <td>${item.can_edit ? `<button class="btn btn-sm edit-l" data-id="${r.id}">تعديل</button>` : ''}</td>
                    </tr>`).join('')}
                </tbody>
              </table>`}
          </div>
        </div>`;

      container.querySelectorAll('.tab-btn').forEach((b) => b.addEventListener('click', () => {
        activeTab = b.dataset.tab;
        load();
      }));

      const showVehicleForm = (existing = null) => {
        openDynamicModal(existing ? 'تعديل مركبة' : 'إضافة مركبة جديدة', `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>الرقم المميز</label><input name="unique_no" class="input mono" value="${escapeHtml(existing ? existing.unique_no : '')}" required></div>
              <div class="field"><label>رقم اللوحة</label><input name="plate_no" class="input" value="${escapeHtml(existing ? existing.plate_no : '')}"></div>
              <div class="field"><label>نوع المركبة</label><input name="vehicle_type" class="input" value="${escapeHtml(existing ? existing.vehicle_type : '')}"></div>
              <div class="field"><label>الموديل</label><input name="model" class="input" value="${escapeHtml(existing ? existing.model : '')}"></div>
              <div class="field"><label>اللون</label><input name="color" class="input" value="${escapeHtml(existing ? existing.color : '')}"></div>
              <div class="field"><label>سنة الصنع</label><input name="manufacture_year" type="number" min="1950" max="2100" class="input mono" value="${existing && existing.manufacture_year ? existing.manufacture_year : ''}"></div>
            </div>
            ${existing ? `<div class="field"><label><input type="checkbox" name="is_active" class="perm-check" ${existing.is_active ? 'checked' : ''}> المركبة نشطة</label></div>` : ''}
            <div style="display:flex;justify-content:flex-end;margin-top:14px;"><button type="submit" class="btn btn-primary">حفظ المركبة</button></div>
          </form>`,
          async (form, close) => {
            const fd = new FormData(form);
            await apiFetch(existing ? `/api/master/vehicles/${existing.vehicle_id}` : '/api/master/vehicles', {
              method: existing ? 'PUT' : 'POST',
              body: JSON.stringify({
                unique_no: fd.get('unique_no'),
                plate_no: fd.get('plate_no') || '',
                vehicle_type: fd.get('vehicle_type') || '',
                model: fd.get('model') || '',
                color: fd.get('color') || '',
                manufacture_year: fd.get('manufacture_year') ? Number(fd.get('manufacture_year')) : null,
                is_active: existing ? form.querySelector('[name="is_active"]').checked : true,
              }),
            });
            close();
            load();
          });
      };

      const showSimpleForm = (existing = null) => {
        openDynamicModal(existing ? 'تعديل سجل' : 'إضافة سجل جديد', `
          <form>
            <div class="field"><label>الاسم</label><input name="name" class="input" value="${escapeHtml(existing ? existing.name : '')}" required></div>
            ${existing ? `<div class="field"><label><input type="checkbox" name="is_active" class="perm-check" ${existing.is_active ? 'checked' : ''}> نشط</label></div>` : ''}
            <div style="display:flex;justify-content:flex-end;margin-top:14px;"><button type="submit" class="btn btn-primary">حفظ</button></div>
          </form>`,
          async (form, close) => {
            const fd = new FormData(form);
            await apiFetch(existing ? `/api/master/lookups/${activeTab}/${existing.id}` : `/api/master/lookups/${activeTab}`, {
              method: existing ? 'PUT' : 'POST',
              body: JSON.stringify({
                name: fd.get('name'),
                is_active: existing ? form.querySelector('[name="is_active"]').checked : true,
              }),
            });
            close();
            load();
          });
      };

      const impLkpBtn = document.getElementById('impLkpBtn');
      if (impLkpBtn && window.BulkImportPro) impLkpBtn.addEventListener('click', () => window.BulkImportPro.open({ entity: activeTab, canEdit: !!item.can_edit, onCommitted: () => load() }));
      const addBtn = document.getElementById('addLkpBtn');
      if (addBtn) addBtn.addEventListener('click', () => (isVeh ? showVehicleForm(null) : showSimpleForm(null)));
      container.querySelectorAll('.edit-v').forEach((b) => b.addEventListener('click', () => showVehicleForm(rows.find((x) => x.vehicle_id === Number(b.dataset.id)))));
      container.querySelectorAll('.edit-l').forEach((b) => b.addEventListener('click', () => showSimpleForm(rows.find((x) => x.id === Number(b.dataset.id)))));
    }
    await load();
  }

  async function renderUsers(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    async function load() {
      const data = await apiFetch('/api/master/users');
      const rows = data.items || [];
      const __fSnap = window.captureInputFocus ? window.captureInputFocus() : null;
      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar">
            <span class="pill pill-transfer">إجمالي المستخدمين: ${rows.length}</span>
            ${item.can_add ? '<button id="addUserBtn" class="btn btn-primary">+ مستخدم جديد</button>' : ''}
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>المعرف</th><th>اسم المستخدم</th><th>الاسم الكامل</th><th>الشاشات المصرحة</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((u) => `
                  <tr>
                    <td class="mono">${u.user_id}</td>
                    <td class="mono">@${escapeHtml(u.username)}</td>
                    <td>${escapeHtml(u.full_name)}</td>
                    <td><span class="pill pill-transfer">${u.screens_count ?? u.permitted_screens ?? 40} / 40 شاشة</span></td>
                    <td><span class="pill ${u.is_active ? 'pill-ok' : 'pill-out'}">${u.is_active ? 'نشط' : 'موقوف'}</span></td>
                    <td class="action-btns">
                      ${item.can_edit ? `<button class="btn btn-sm edit-u" data-id="${u.user_id}">تعديل</button>` : ''}
                      ${item.can_edit ? `<button class="btn btn-sm btn-primary perm-u" data-id="${u.user_id}">مصفوفة الصلاحيات</button>` : ''}
                    </td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </div>`;

      const showUserForm = (existing = null) => {
        openDynamicModal(existing ? 'تعديل مستخدم' : 'إنشاء مستخدم جديد', `
          <form>
            <div class="field"><label>اسم المستخدم</label><input name="username" class="input mono" value="${escapeHtml(existing ? existing.username : '')}" required></div>
            <div class="field"><label>الاسم الكامل</label><input name="full_name" class="input" value="${escapeHtml(existing ? existing.full_name : '')}" required></div>
            <div class="field"><label>${existing ? 'كلمة مرور جديدة (اتركه فارغاً دون تغيير)' : 'كلمة المرور'}</label><input name="password" type="password" class="input" ${existing ? '' : 'required minlength="4"'}></div>
            ${existing ? `<div class="field"><label><input type="checkbox" name="is_active" class="perm-check" ${existing.is_active ? 'checked' : ''}> الحساب نشط</label></div>` : ''}
            <div style="display:flex;justify-content:flex-end;margin-top:16px;"><button type="submit" class="btn btn-primary">حفظ</button></div>
          </form>`,
          async (form, close) => {
            const fd = new FormData(form);
            const pwd = (fd.get('password') || '').toString().trim();
            await apiFetch(existing ? `/api/master/users/${existing.user_id}` : '/api/master/users', {
              method: existing ? 'PUT' : 'POST',
              body: JSON.stringify({
                username: fd.get('username'),
                full_name: fd.get('full_name'),
                password: pwd || null,
                is_active: existing ? form.querySelector('[name="is_active"]').checked : true,
              }),
            });
            close();
            load();
          });
      };

      const openPermMatrix = async (u) => {
        const res = await apiFetch(`/api/master/users/${u.user_id}/permissions`);
        const matrix = res.items || [];
        openDynamicModal(`مصفوفة الصلاحيات (${matrix.length} شاشة) — ${escapeHtml(u.full_name)}`, `
          <form>
            <div class="toolbar" style="margin-bottom:12px;">
              <div class="toolbar-group">
                <button type="button" id="chkAll" class="btn btn-sm">تحديد الكل</button>
                <button type="button" id="unchkAll" class="btn btn-sm">إلغاء الكل</button>
              </div>
              <button type="submit" class="btn btn-primary">حفظ الصلاحيات</button>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>الشاشة</th><th>المجموعة</th><th>عرض</th><th>إضافة</th><th>تعديل</th><th>حذف</th><th>طباعة</th></tr></thead>
                <tbody>
                  ${matrix.map((m) => `
                    <tr data-sname="${escapeHtml(m.screen_name)}">
                      <td>${escapeHtml(m.title_ar)}</td>
                      <td style="font-size:12.5px;color:var(--muted);">${escapeHtml(m.group_ar)}</td>
                      <td><input type="checkbox" class="perm-check p-view" ${m.can_view ? 'checked' : ''}></td>
                      <td><input type="checkbox" class="perm-check p-add" ${m.can_add ? 'checked' : ''}></td>
                      <td><input type="checkbox" class="perm-check p-edit" ${m.can_edit ? 'checked' : ''}></td>
                      <td><input type="checkbox" class="perm-check p-del" ${m.can_delete ? 'checked' : ''}></td>
                      <td><input type="checkbox" class="perm-check p-print" ${m.can_print ? 'checked' : ''}></td>
                    </tr>`).join('')}
                </tbody>
              </table>
            </div>
          </form>`,
          async (form, close) => {
            const payload = Array.from(form.querySelectorAll('tbody tr')).map((tr) => ({
              screen_name: tr.dataset.sname,
              can_view: tr.querySelector('.p-view').checked,
              can_add: tr.querySelector('.p-add').checked,
              can_edit: tr.querySelector('.p-edit').checked,
              can_delete: tr.querySelector('.p-del').checked,
              can_print: tr.querySelector('.p-print').checked,
            }));
            await apiFetch(`/api/master/users/${u.user_id}/permissions`, {
              method: 'PUT',
              body: JSON.stringify({ permissions: payload }),
            });
            close();
            load();
          }, true);
        document.getElementById('chkAll').addEventListener('click', () => {
          document.querySelectorAll('#dynModalBody .perm-check').forEach((c) => { c.checked = true; });
        });
        document.getElementById('unchkAll').addEventListener('click', () => {
          document.querySelectorAll('#dynModalBody .perm-check').forEach((c) => { c.checked = false; });
        });
      };

      const addBtn = document.getElementById('addUserBtn');
      if (addBtn) addBtn.addEventListener('click', () => showUserForm(null));
      container.querySelectorAll('.edit-u').forEach((b) => b.addEventListener('click', () => showUserForm(rows.find((x) => x.user_id === Number(b.dataset.id)))));
      container.querySelectorAll('.perm-u').forEach((b) => b.addEventListener('click', () => openPermMatrix(rows.find((x) => x.user_id === Number(b.dataset.id)))));
    }
    await load();
  }

  window.MasterUI = {
    async render(item, container, ctx) {
      const map = {
        Stores: renderStores,
        Categories: renderCategories,
        Units: renderUnits,
        Items: renderItems,
        TransactionLookups: renderLookups,
        Users: renderUsers,
      };
      const fn = map[item.screen_name];
      if (fn) await fn(item, container, ctx);
    },
  };
})();
