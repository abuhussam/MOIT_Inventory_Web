(() => {
  'use strict';

  function openOpsModal(title, bodyHtml, wide = true, canClose = () => true) {
    let backdrop = document.getElementById('opsModalBackdrop');
    if (!backdrop) {
      backdrop = document.createElement('div');
      backdrop.id = 'opsModalBackdrop';
      backdrop.className = 'modal-backdrop';
      document.body.appendChild(backdrop);
    }
    backdrop.innerHTML = `
      <div class="panel modal-box" style="${wide ? 'max-width:980px;max-height:92vh;overflow-y:auto;' : ''}">
        <div class="section-head" style="margin-bottom:16px;">
          <h3>${title}</h3>
          <button id="opsModalClose" type="button" class="btn btn-ghost btn-sm">✕</button>
        </div>
        <div id="opsModalAlert" class="alert alert-error"></div>
        <div id="opsModalBody">${bodyHtml}</div>
      </div>`;
    backdrop.classList.add('open');
    const modalBody = backdrop.firstElementChild;
    let decidingClose = false;
    let lifecycle;
    const close = () => {
      if (decidingClose || backdrop.firstElementChild !== modalBody) return;
      const decision = canClose();
      const apply = (allowed) => {
        if (allowed && backdrop.firstElementChild === modalBody) {backdrop.classList.remove('open');lifecycle?.cleanup();}
      };
      if (decision && typeof decision.then === 'function') {
        decidingClose = true;
        Promise.resolve(decision).then(apply).catch(() => {
          if (window.showToast) window.showToast('تعذر تأكيد الإغلاق.', 'error');
        }).finally(() => { decidingClose = false; });
      } else apply(decision);
    };
    const closeBtn=document.getElementById('opsModalClose');
    lifecycle=window.GlassModalPro?.attachLegacy?.(backdrop,{close,closeButton:closeBtn});
    const requestClose=lifecycle?.requestClose||close;
    closeBtn.addEventListener('click', requestClose);
    backdrop.onclick = (e) => { if (e.target === backdrop) requestClose(); };
    return { close, backdrop };
  }

  function printTransactionA4(tx, escapeHtml, apiFetch) {
    const win = window.open('', '_blank', 'width=900,height=700');
    if (!win) { if (window.showToast) window.showToast('يرجى السماح بالنوافذ المنبثقة للطباعة.', 'error'); return; }
    const rows = (tx.lines || []).map((l, i) => `
      <tr>
        <td>${i + 1}</td>
        <td>${escapeHtml(l.item_code)}</td>
        <td><button type="button" class="item360-link" data-iid="${l.item_id}" title="عرض بطاقة الصنف 360°">${escapeHtml(l.item_name)}</button></td>
        <td>${escapeHtml(l.unit_name)}</td>
        <td>${l.quantity}</td>
        <td>${l.base_quantity}</td>
      </tr>`).join('');
    win.document.write(`<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><title>سند ${escapeHtml(tx.trans_no)}</title>
      <style>
        body{font-family:'Cairo','Segoe UI',Tahoma,sans-serif;padding:28px;color:#0F172A;direction:rtl;}
        .hdr{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #0F172A;padding-bottom:12px;margin-bottom:18px;}
        .meta{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:18px;font-size:14px;}
        .meta div{padding:8px 10px;border:1px solid #CBD5E1;border-radius:6px;}
        table{width:100%;border-collapse:collapse;margin-top:10px;font-size:14px;}
        th,td{border:1px solid #94A3B8;padding:8px 10px;text-align:right;}
        th{background:#F1F5F9;}
        .sigs{display:grid;grid-template-columns:repeat(3,1fr);gap:20px;margin-top:48px;text-align:center;font-size:14px;}
        .sig-line{border-top:1px solid #334155;margin-top:36px;padding-top:6px;}
        @media print { .no-print{display:none;} }
      </style></head><body>
      <div class="no-print" style="margin-bottom:14px;"><button onclick="window.print()" style="padding:8px 18px;font-weight:bold;cursor:pointer;">طباعة السند (A4)</button></div>
      <div class="hdr">
        <div><h2 style="margin:0;">سند ${escapeHtml(tx.trans_type_ar)} مخزني</h2><div>نظام إدارة المخازن والأرشفة الإلكترونية</div></div>
        <div style="display:flex;align-items:center;gap:14px;">
          <div style="text-align:left;"><strong>رقم السند: ${escapeHtml(tx.trans_no)}</strong><div>التاريخ: ${escapeHtml(tx.trans_date)}</div></div>
          ${window.OfflineQR ? window.OfflineQR.buildVerificationBadge(`INV-SYS|TX:${tx.trans_no}|TYPE:${tx.trans_type}|DATE:${tx.trans_date}|LINES:${(tx.lines||[]).length}`, 'توثيق السند') : ''}
        </div>
      </div>
      <div class="meta">
        <div><strong>من مخزن:</strong> ${escapeHtml(tx.from_store || '—')}</div>
        <div><strong>إلى مخزن:</strong> ${escapeHtml(tx.to_store || '—')}</div>
        <div><strong>الموجه / الجهة:</strong> ${escapeHtml(tx.ordered_by || '—')}</div>
        <div><strong>المركبة:</strong> ${escapeHtml(tx.vehicle_unique_no || '—')}</div>
        <div><strong>تغيير زيت:</strong> ${tx.is_oil_change ? 'نعم' : 'لا'}</div>
        <div><strong>أعدّه:</strong> ${escapeHtml(tx.user_name || '—')}</div>
      </div>
      <table><thead><tr><th>#</th><th>كود الصنف</th><th>اسم الصنف</th><th>الوحدة</th><th>الكمية</th><th>بالوحدة الأساسية</th></tr></thead><tbody>${rows}</tbody></table>
      ${tx.notes ? `<p style="margin-top:14px;"><strong>ملاحظات:</strong> ${escapeHtml(tx.notes)}</p>` : ''}
      <div class="sigs">
        <div><div class="sig-line">أمين المخزن</div></div>
        <div><div class="sig-line">المستلم / السائق</div></div>
        <div><div class="sig-line">مدير الإدارة المختصة</div></div>
      </div>
    </body></html>`);
    win.document.close();
    // The print view has its own document. Open the existing drawer in the ERP.
    win.document.querySelectorAll('.item360-link').forEach((el) => {
      el.addEventListener('click', () => {
        if (!window.ItemDrawer360) return;
        window.focus();
        window.ItemDrawer360.open(Number(el.dataset.iid), apiFetch);
      });
    });
  }

  async function renderTransactions(item, container, ctx) {
    const { apiFetch, escapeHtml, actorId } = ctx;
    // Store only opaque request identity, operation and target in the current
    // browser tab. No document amounts, contents, attachments or credentials.
    const pendingKey = 'moit.tx.pending.v191.' + String(actorId);
    function readPending() {
      if (!Number.isInteger(Number(actorId)) || Number(actorId) <= 0) throw new Error('تعذر تحديد المستخدم لاستعادة الطلب.');
      const raw = sessionStorage.getItem(pendingKey);
      if (!raw) return null;
      const v = JSON.parse(raw);
      if (!v || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v.request_id) ||
          !['create','update'].includes(v.operation) ||
          (v.operation === 'update' && (!Number.isInteger(v.trans_id) || v.trans_id <= 0))) {
        throw new Error('تعذر التحقق من سجل طلب الحفظ المحلي.');
      }
      return v;
    }
    function rememberPending(v) {
      const old = readPending();
      if (old && old.request_id !== v.request_id) throw new Error('يوجد طلب حفظ سابق غير مؤكد. تحقق منه أولاً.');
      sessionStorage.setItem(pendingKey, JSON.stringify(v));
      if (readPending()?.request_id !== v.request_id) throw new Error('تعذر حفظ معرف الطلب قبل الترحيل.');
    }
    function clearPending(requestId) {
      if (readPending()?.request_id === requestId) sessionStorage.removeItem(pendingKey);
    }
    async function recoverPending() {
      let pending;
      try {
        pending = readPending();
        if (!pending) { await load(); return; }
        const status = await apiFetch(`/api/ops/transaction-requests/${pending.request_id}?operation=${pending.operation}`);
        if (status.status === 'COMMITTED' && status.trans_id) {
          // Status is authenticated and actor-scoped. Do not replay the write.
          clearPending(pending.request_id);
          if (window.showToast) window.showToast('تم العثور على السند المحفوظ سابقاً. راجع تفاصيله ومرفقاته.');
          await load();
          await openDetail(Number(status.trans_id));
          return;
        }
        if (status.status !== 'NOT_FOUND') throw new Error('حالة الطلب غير معروفة.');
        if (!window.openGlassConfirmModal) return;
        const resume = await window.openGlassConfirmModal(
          'لم يُعثر على نتيجة مؤكدة. يمكنك إعادة إدخال البيانات بنفس معرف الطلب؛ لن يتم إرسال أي حركة تلقائياً. إذا سبق اعتماد الطلب ستُعرض نتيجته السابقة.',
          'إعادة إدخال بنفس المعرف');
        if (!resume) return;
        const original = pending.operation === 'update'
          ? (await apiFetch(`/api/ops/transactions/${pending.trans_id}`)).item : null;
        openComposer(original, pending);
      } catch (err) {
        if (window.showToast) window.showToast(err.message || 'تعذر استعادة حالة الطلب. لم يتم إرسال حركة جديدة.', 'error');
      }
    }
    let filterType = '';
    let activeTab = 'ALL'; // ALL | IN | OUT | TRANSFER | OIL | CANCELLED
    let search = '';
    let page = 1;
    let pageSize = window.PagerPro ? window.PagerPro.getSavedSize('moit_ps_tx', 25) : 25;
    let lookups = await apiFetch('/api/ops/lookups');

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'txSearch');
      const tParam = ['IN', 'OUT', 'TRANSFER'].includes(activeTab) ? activeTab : filterType;
      const oilParam = activeTab === 'OIL' ? '&oil_only=true' : '';
      const canParam = activeTab === 'CANCELLED' ? '&cancelled_only=true' : '';
      const data = await apiFetch(`/api/ops/transactions?trans_type=${encodeURIComponent(tParam)}&search=${encodeURIComponent(search)}${oilParam}${canParam}&page=${page}&page_size=${pageSize}`);
      const rows = data.items || [];
      const totalCount = data.total_count ?? rows.length;
      const totalPages = data.total_pages ?? 1;
      page = data.page ?? page;
      const qTabs = [
        { k: 'ALL', lbl: '📋 الكل' },
        { k: 'IN', lbl: '📥 قبض (IN)' },
        { k: 'OUT', lbl: '📤 صرف (OUT)' },
        { k: 'TRANSFER', lbl: '🔄 تحويل (TRANSFER)' },
        { k: 'OIL', lbl: '🛢️ تغيير زيوت' },
        { k: 'CANCELLED', lbl: '🚫 السندات الملغاة' },
      ];
      if (currentSearch && !currentSearch()) return;
      const __fSnap = window.captureInputFocus ? window.captureInputFocus() : null;
      let pending = null, pendingError = false;
      try { pending = readPending(); } catch (_) { pendingError = true; }
      container.innerHTML = `
        <div class="panel section-card">
          ${pending ? '<div class="alert alert-error show" role="status">توجد حركة سابقة لم تُحسم نتيجتها. <button type="button" class="btn" id="txRecoverBtn">تحقق من طلب الحفظ السابق</button></div>' : ''}
          ${pendingError ? '<div class="alert alert-error show" role="alert">تعذر الوصول إلى سجل طلبات الحفظ. العرض متاح؛ الترحيل متوقف حتى إصلاحه.</div>' : ''}
          <div class="tx-quick-tabs">
            ${qTabs.map((t) => `<button type="button" class="tx-qtab ${activeTab === t.k ? 'is-active' : ''}" data-qtab="${t.k}">${t.lbl}</button>`).join('')}
          </div>
          <div class="toolbar">
            <div class="toolbar-group">
              <input id="txSearch" class="input" style="width:240px;" placeholder="بحث برقم السند أو الجهة..." value="${escapeHtml(search)}">
              <select id="txTypeFilter" class="select" style="width:150px;">
                <option value="">كل الأنواع</option>
                <option value="IN" ${filterType === 'IN' ? 'selected' : ''}>قبض (IN)</option>
                <option value="OUT" ${filterType === 'OUT' ? 'selected' : ''}>صرف (OUT)</option>
                <option value="TRANSFER" ${filterType === 'TRANSFER' ? 'selected' : ''}>تحويل (TRANSFER)</option>
              </select>
              <span class="pill pill-transfer">إجمالي السندات: ${totalCount}</span>
            </div>
            ${item.can_add ? '<button id="newTxBtn" class="btn btn-primary">+ حركة مخزنية جديدة</button>' : ''}
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>رقم السند</th><th>النوع</th><th>التاريخ</th><th>من مخزن</th><th>إلى مخزن</th><th>الموجه / الجهة</th><th>الأصناف</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((r) => {
                  const pCls = r.trans_type === 'IN' ? 'pill-in' : r.trans_type === 'OUT' ? 'pill-out' : 'pill-transfer';
                  return `
                    <tr style="${r.is_cancelled ? 'opacity:0.55;' : ''}">
                      <td class="mono">${escapeHtml(r.trans_no)}</td>
                      <td><span class="pill ${pCls}">${escapeHtml(r.trans_type_ar)}</span> ${r.is_oil_change ? '<span class="pill pill-warn">زيت</span>' : ''}</td>
                      <td class="mono">${escapeHtml(r.trans_date)}</td>
                      <td>${escapeHtml(r.from_store || '—')}</td>
                      <td>${escapeHtml(r.to_store || '—')}</td>
                      <td>${escapeHtml(r.ordered_by || '—')}</td>
                      <td class="mono">${r.lines_count}</td>
                      <td><span class="pill ${r.is_cancelled ? 'pill-out' : 'pill-ok'}">${r.is_cancelled ? 'ملغى' : 'معتمد'}</span></td>
                      <td class="action-btns">
                        <button class="btn btn-sm view-tx" data-id="${r.trans_id}">${item.can_print ? 'عرض / طباعة' : 'عرض'}</button>
                        ${item.can_add ? `<button class="btn btn-sm btn-teal dup-tx" data-id="${r.trans_id}" title="تكرار السند بتاريخ اليوم">تكرار</button>` : ''}
                        ${(!r.is_cancelled && item.can_edit) ? `<button class="btn btn-sm edit-tx" data-id="${r.trans_id}">تعديل</button>` : ''}
                        ${(!r.is_cancelled && item.can_delete) ? `<button class="btn btn-sm btn-danger cancel-tx" data-id="${r.trans_id}">إلغاء</button>` : ''}
                      </td>
                    </tr>`;
                }).join('') || '<tr><td colspan="9" style="text-align:center;color:var(--muted);">لا توجد حركات مطابقة</td></tr>'}
              </tbody>
            </table>
          </div>
          <div id="opsPagerBox"></div>
        </div>`;

      const txSearchEl = document.getElementById('txSearch');
      const runTxSearch = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; page = 1; load(); }, 300) : ((v) => { search = v; page = 1; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(txSearchEl, runTxSearch) : txSearchEl.addEventListener('input', (e) => runTxSearch(e.target.value));
      txSearchEl.addEventListener('change', (e) => { search = e.target.value; page = 1; load(); });
      if (__fSnap && window.restoreInputFocus) window.restoreInputFocus(__fSnap);
      if (window.PagerPro) {
        window.PagerPro.render(document.getElementById('opsPagerBox'), {
          page, pageSize, totalCount, totalPages, storageKey: 'moit_ps_tx',
          onChange: (p, ps) => { page = p; pageSize = ps; load(); },
        });
      }
      container.querySelectorAll('.tx-qtab').forEach((b) => {
        b.addEventListener('click', () => {
          activeTab = b.dataset.qtab;
          filterType = ['IN', 'OUT', 'TRANSFER'].includes(activeTab) ? activeTab : '';
          page = 1;
          load();
        });
      });
      document.getElementById('txTypeFilter').addEventListener('change', (e) => {
        filterType = e.target.value;
        activeTab = filterType || 'ALL';
        page = 1;
        load();
      });
      const recoveryBtn = container.querySelector('#txRecoverBtn');
      if (recoveryBtn) recoveryBtn.addEventListener('click', async () => {
        if (recoveryBtn.disabled) return;
        recoveryBtn.disabled = true;
        try { await recoverPending(); } finally { recoveryBtn.disabled = false; }
      });
      const addBtn = document.getElementById('newTxBtn');
      if(addBtn){
        addBtn.addEventListener('click',()=>openComposer(null));
        addBtn.addEventListener('moit:new-transaction',e=>{
          const type=e.detail?.type;
          if(item.can_add===true&&container.isConnected&&['ANY','IN','OUT','TRANSFER'].includes(type))openComposer(null,null,type);
        });
      }

      container.querySelectorAll('.view-tx').forEach((b) => b.addEventListener('click', () => openDetail(Number(b.dataset.id))));
      container.querySelectorAll('.edit-tx').forEach((b) => b.addEventListener('click', async () => {
        const res = await apiFetch(`/api/ops/transactions/${b.dataset.id}`);
        openComposer(res.item);
      }));
      container.querySelectorAll('.dup-tx').forEach((b) => b.addEventListener('click', async () => {
        const res = await apiFetch(`/api/ops/transactions/${b.dataset.id}`);
        const copy = { ...res.item, trans_id: null, trans_no: null, trans_date: new Date().toISOString().slice(0, 10) };
        openComposer(copy);
        if (window.showToast) window.showToast('تم نسخ بيانات السند بتاريخ اليوم — راجع الكميات ثم اعتمد الحفظ.');
      }));
      container.querySelectorAll('.cancel-tx').forEach((b) => b.addEventListener('click', async () => {
        const reason = await window.openGlassPromptModal({
          title: 'إلغاء السند المخزني',
          label: 'أدخل سبب إلغاء السند (سيتم عكس الأرصدة آلياً مع التحقق من عدم السالب):',
          placeholder: 'مثال: إدخال مكرر أو خطأ في الصنف',
          minLength: 2,
          confirmText: 'تأكيد الإلغاء',
        });
        if (!reason) return;
        try {
          await apiFetch(`/api/ops/transactions/${b.dataset.id}/cancel`, { method: 'POST', body: JSON.stringify({ reason }) });
          if (window.showToast) window.showToast('تم إلغاء السند وعكس الأرصدة بنجاح.');
          load();
        } catch (err) { if (window.showToast) window.showToast(err.message || 'تعذّر إلغاء السند.', 'error'); }
      }));
    }

    function openItemLookupPicker(storeId, onPick) {
      let bd = document.getElementById('itemLookupBackdrop');
      if (bd) bd.remove();
      bd = document.createElement('div');
      bd.id = 'itemLookupBackdrop';
      bd.className = 'modal-backdrop open';
      bd.style.zIndex = '1600';
      bd.innerHTML = `
        <div class="panel modal-box" style="max-width:660px;max-height:80vh;overflow-y:auto;">
          <div class="section-head" style="margin-bottom:12px;">
            <h3>🔍 بحث سريع عن صنف (F2)</h3>
            <button id="ilClose" type="button" class="btn btn-ghost btn-sm">✕</button>
          </div>
          <input id="ilQuery" class="input" placeholder="اكتب اسم الصنف أو الكود (بحث حي مرقّم من الخادم)..." autofocus style="margin-bottom:12px;">
          <div id="ilList" class="table-wrap"></div>
          <div id="ilPager"></div>
        </div>`;
      document.body.appendChild(bd);
      const onIlEsc = (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); close(); } };
      const close = () => { document.removeEventListener('keydown', onIlEsc, true); bd.remove(); };
      document.addEventListener('keydown', onIlEsc, true);
      document.getElementById('ilClose').addEventListener('click', close);
      setTimeout(() => { const qEl = document.getElementById('ilQuery'); if (qEl) qEl.focus(); }, 40);
      bd.onclick = (e) => { if (e.target === bd) close(); };

      let ilPage = 1;
      let ilSize = 20;
      let ilQuery = '';
      const renderList = async () => {
        const ilUrl = `/api/master/items?search=${encodeURIComponent(ilQuery)}&include_inactive=false&page=${ilPage}&page_size=${ilSize}`;
        const res = window.TurboSearch ? await window.TurboSearch.fetchCached(ilUrl, 'f2_picker') : await apiFetch(ilUrl);
        if (!res) return;
        const matches = res.items || [];
        document.getElementById('ilList').innerHTML = `<table><thead><tr><th>الكود</th><th>اسم الصنف</th><th>التصنيف</th><th>الوحدة</th><th>اختيار</th></tr></thead><tbody>
          ${matches.map((i) => `<tr><td class="mono">${escapeHtml(i.item_code)}</td><td>${escapeHtml(i.item_name)}</td><td style="font-size:12.5px;color:var(--muted);">${escapeHtml(i.category_path || '')}</td><td>${escapeHtml(i.unit_name || '')}</td><td><button type="button" class="btn btn-sm btn-primary pick-it" data-iid="${i.item_id}">اختيار</button></td></tr>`).join('') || '<tr><td colspan="5" style="text-align:center;">لا توجد نتائج مطابقة</td></tr>'}
        </tbody></table>`;
        bd.querySelectorAll('.pick-it').forEach((b) => b.addEventListener('click', () => {
          onPick(Number(b.dataset.iid));
          close();
        }));
        if (window.PagerPro) {
          window.PagerPro.render(document.getElementById('ilPager'), {
            page: res.page || ilPage,
            pageSize: ilSize,
            totalCount: res.total_count ?? matches.length,
            totalPages: res.total_pages || 1,
            pageSizes: [10, 20, 50],
            onChange: (p, ps) => { ilPage = p; ilSize = ps; renderList(); },
          });
        }
      };
      renderList();
      const debouncedIl = window.PagerPro ? window.PagerPro.debounce((v) => { ilQuery = v; ilPage = 1; renderList(); }, 300) : ((v) => { ilQuery = v; ilPage = 1; renderList(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(document.getElementById('ilQuery'), debouncedIl) : document.getElementById('ilQuery').addEventListener('input', (e) => debouncedIl(e.target.value));
    }

    function openComposer(existing = null, recovery = null, initialType = 'ANY') {
      const isEdit = Boolean(existing && existing.trans_id);
      const operation = isEdit ? 'update' : 'create';
      try {
        const pending = readPending();
        if (pending && (!recovery || pending.request_id !== recovery.request_id ||
            pending.operation !== operation || (isEdit && pending.trans_id !== Number(existing.trans_id)))) {
          if (window.showToast) window.showToast('تحقق من طلب الحفظ السابق قبل إنشاء طلب جديد.', 'error');
          return;
        }
      } catch (err) {
        if (window.showToast) window.showToast(err.message || 'تعذر حفظ معرف الطلب.', 'error');
        return;
      }
      const storeOpts = (selId) => ['<option value="">— اختر المخزن —</option>']
        .concat((lookups.operational_stores || []).map((s) => `<option value="${s.store_id}" ${selId === s.store_id ? 'selected' : ''}>${escapeHtml(s.store_path)}</option>`)).join('');
      const lkpOpts = (arr, selId, emptyLbl) => [`<option value="">${emptyLbl}</option>`]
        .concat((arr || []).map((x) => `<option value="${x.id}" ${selId === x.id ? 'selected' : ''}>${escapeHtml(x.name)}</option>`)).join('');
      const itemOpts = (lookups.items || []).map((i) => `<option value="${i.item_id}">${escapeHtml(i.item_code)} — ${escapeHtml(i.item_name)}</option>`).join('');
      const vehOpts = ['<option value="">— بدون مركبة —</option>']
        .concat((lookups.vehicles || []).map((v) => `<option value="${v.vehicle_id}" ${existing && existing.vehicle_id === v.vehicle_id ? 'selected' : ''}>${escapeHtml(v.unique_no)}${v.plate_no ? " — " + escapeHtml(v.plate_no) : ""} (${escapeHtml(v.vehicle_type)})</option>`)).join('');
      const today = (existing && existing.trans_date) || new Date().toISOString().slice(0, 10);
      const curType = (existing && existing.trans_type) || (['IN','OUT','TRANSFER'].includes(initialType)?initialType:'IN');
      const pendingAttachments = [];
      const requestId = recovery ? recovery.request_id : window.newPostingId();
      let submittedBody = null;
      let saving = false;
      let uncertain = Boolean(recovery);

      const { close } = openOpsModal(isEdit ? `تعديل السند ${escapeHtml(existing.trans_no)}` : 'إنشاء حركة مخزنية جديدة', `
        <form id="txForm">
          <!-- 3-Button Luminous Type Switcher (C# Parity: Ctrl+I / Ctrl+O / Ctrl+T) -->
          <div class="tx-type-switcher" role="group" aria-label="نوع الحركة المخزنية">
            <button type="button" class="tx-type-card tx-type-in ${curType === 'IN' ? 'active' : ''}" data-tt="IN">
              <strong>قبض (توريد)</strong><span>يزيد الرصيد · Ctrl+I</span>
            </button>
            <button type="button" class="tx-type-card tx-type-out ${curType === 'OUT' ? 'active' : ''}" data-tt="OUT">
              <strong>صرف (إخراج)</strong><span>ينقص الرصيد · Ctrl+O</span>
            </button>
            <button type="button" class="tx-type-card tx-type-tr ${curType === 'TRANSFER' ? 'active' : ''}" data-tt="TRANSFER">
              <strong>تحويل مخزني</strong><span>بين مخزنين · Ctrl+T</span>
            </button>
          </div>
          <select id="txType" style="display:none;">
            <option value="IN" ${curType === 'IN' ? 'selected' : ''}>IN</option>
            <option value="OUT" ${curType === 'OUT' ? 'selected' : ''}>OUT</option>
            <option value="TRANSFER" ${curType === 'TRANSFER' ? 'selected' : ''}>TRANSFER</option>
          </select>
          <div id="txSmartHint" class="tx-smart-hint"></div>

          <!-- 3 Internal Composer Tabs (C# Parity: Operation / Lines / Summary & Attachments) -->
          <div class="tabs-bar" id="txCompTabs" style="margin-bottom:14px;">
            <button type="button" class="tab-btn active" data-ctab="op">① بيانات العملية</button>
            <button type="button" class="tab-btn" data-ctab="lines">② سطور الأصناف (<span id="txTabLinesCnt">0</span>)</button>
            <button type="button" class="tab-btn" data-ctab="att">③ الملخص والمرفقات (<span id="txTabAttCnt">0</span>)</button>
          </div>

          <!-- TAB 1: OPERATION HEADER -->
          <div id="txTabOp" class="tx-comp-pane">
            <div class="form-grid-2">
              <div class="field"><label>تاريخ الحركة</label><input id="txDate" type="date" class="input mono" value="${today}" required></div>
              <div class="field"><label>مرجع الأمر / رقم المذكرة (اختياري)</label><input id="txOrdered" list="txOrderedList" class="input" value="${escapeHtml(existing ? existing.ordered_by : '')}" placeholder="مثال: مذكرة رقم 45 / لجنة المشتريات"><datalist id="txOrderedList">${(lookups.directors || []).concat(lookups.entities || []).map((x) => `<option value="${escapeHtml(x.name)}">`).join('')}</datalist></div>
              <div class="field" id="fromWrap"><label>من مخزن (المصدر)</label><select id="txFrom" class="select">${storeOpts(existing && existing.from_store_id)}</select></div>
              <div class="field" id="toWrap"><label>إلى مخزن (المستلم)</label><select id="txTo" class="select">${storeOpts(existing && existing.to_store_id)}</select></div>

              <div class="field"><label><span id="txDirectorLbl">الموجّه بأمر القبض</span> <button type="button" class="btn btn-sm qa-btn" data-kind="directors" data-sel="txDirector" style="padding:1px 7px;margin-inline-start:6px;" title="إضافة موجه سريع">+</button></label>
                <select id="txDirector" class="select">${lkpOpts(lookups.directors, existing && existing.director_id, '— اختر الموجّه —')}</select>
              </div>
              <div class="field"><label>الجهة المستفيدة <button type="button" class="btn btn-sm qa-btn" data-kind="entities" data-sel="txEntity" style="padding:1px 7px;margin-inline-start:6px;" title="إضافة جهة سريعة">+</button></label>
                <select id="txEntity" class="select">${lkpOpts(lookups.entities, existing && existing.directed_entity_id, '— اختر الجهة —')}</select>
              </div>
              <div class="field"><label>السائق <button type="button" class="btn btn-sm qa-btn" data-kind="drivers" data-sel="txDriver" style="padding:1px 7px;margin-inline-start:6px;" title="إضافة سائق سريع">+</button></label>
                <select id="txDriver" class="select">${lkpOpts(lookups.drivers, existing && existing.driver_id, '— اختر السائق —')}</select>
              </div>
              <div class="field"><label>القطاع <button type="button" class="btn btn-sm qa-btn" data-kind="sectors" data-sel="txSector" style="padding:1px 7px;margin-inline-start:6px;" title="إضافة قطاع سريع">+</button></label>
                <select id="txSector" class="select">${lkpOpts(lookups.sectors, existing && existing.sector_id, '— اختر القطاع —')}</select>
              </div>
              <div class="field"><label>المركبة (اختياري) <button type="button" id="qaVehBtn" class="btn btn-sm" style="padding:1px 7px;margin-inline-start:6px;" title="إضافة مركبة سريعة">+</button></label>
                <select id="txVeh" class="select">${vehOpts}</select>
              </div>
              <div class="field"><label>ملاحظات عامة</label><input id="txNotes" class="input" value="${escapeHtml(existing ? existing.notes : '')}" placeholder="ملاحظات إضافية..."></div>
            </div>

            <div style="display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin:6px 0 12px;padding:10px 12px;border-radius:12px;background:var(--bg-hover);border:1px solid var(--border);">
              <label style="display:flex;align-items:center;gap:8px;cursor:pointer;"><input id="txOil" type="checkbox" class="perm-check" ${existing && existing.is_oil_change ? 'checked' : ''}> زيوت — تفعيل عدادات تغيير زيت المركبة</label>
              <input id="txCurMeter" type="number" min="0" step="any" class="input mono" style="width:170px;display:${existing && existing.is_oil_change ? 'block' : 'none'};" value="${existing && existing.current_meter != null ? existing.current_meter : ''}" placeholder="العداد الحالي (كم)">
              <input id="txNextMeter" type="number" min="0" step="any" class="input mono" style="width:170px;display:${existing && existing.is_oil_change ? 'block' : 'none'};" value="${existing && existing.next_oil_change_meter != null ? existing.next_oil_change_meter : ''}" placeholder="التغيير القادم (كم)">
            </div>
            <div style="display:flex;justify-content:flex-end;">
              <button type="button" class="btn btn-sm tx-next-tab" data-go="lines">التالي: ② سطور الأصناف ←</button>
            </div>
          </div>

          <!-- TAB 2: ITEM LINES -->
          <div id="txTabLines" class="tx-comp-pane" style="display:none;">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
              <strong style="font-size:13.5px;">أصناف السند (اضغط <kbd>F2</kbd> للبحث السريع أو <kbd>Ctrl+L</kbd> لإضافة سطر)</strong>
              <div style="display:flex;gap:6px;flex-wrap:wrap;"><button type="button" id="scanTxLineBtn" class="btn btn-sm">📷 مسح صنف</button><button type="button" id="addLineBtn" class="btn btn-sm btn-primary">+ إضافة سطر صنف (Ctrl+L)</button></div>
            </div>
            <div id="txLinesWrap" style="display:flex;flex-direction:column;gap:8px;margin-bottom:14px;"></div>
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <button type="button" class="btn btn-sm tx-next-tab" data-go="op">→ السابق: ① البيانات</button>
              <button type="button" class="btn btn-sm tx-next-tab" data-go="att">التالي: ③ الملخص والمرفقات ←</button>
            </div>
          </div>

          <!-- TAB 3: SUMMARY & ATTACHMENTS BEFORE SAVE -->
          <div id="txTabAtt" class="tx-comp-pane" style="display:none;">
            <div id="txLiveSummaryCard" style="padding:12px 14px;border-radius:12px;background:var(--bg-hover);border:1px solid var(--border);margin-bottom:14px;"></div>
            <div style="padding:14px;border-radius:12px;border:1px dashed var(--border-strong, var(--border));background:rgba(15,23,42,0.35);margin-bottom:12px;">
              <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:10px;">
                <div>
                  <strong>مرفقات السند (PDF / صور / مستندات)</strong>
                  <div style="font-size:12px;color:var(--muted);">تُرفع المرفقات المحددة تلقائياً فور حفظ واعتماد السند (حتى 25 ميجابايت للملف)</div>
                </div>
                <label class="btn btn-sm btn-primary" style="cursor:pointer;">📎 اختيار ملفات لإرفاقها
                  <input id="txPreAttFiles" type="file" multiple style="display:none;">
                </label>
              </div>
              <div id="txPreAttList" style="display:flex;flex-direction:column;gap:6px;"></div>
            </div>
            <div style="display:flex;justify-content:flex-start;">
              <button type="button" class="btn btn-sm tx-next-tab" data-go="lines">→ السابق: ② سطور الأصناف</button>
            </div>
          </div>

          <!-- ALWAYS-VISIBLE STICKY ACTION FOOTER -->
          <div style="border-top:1px solid var(--border);margin-top:14px;padding-top:12px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
            <div id="txComposerSummary" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;"></div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" id="txSavePreviewBtn" class="btn">حفظ ومعاينة الفاتورة</button>
              <button type="submit" class="btn btn-primary">${isEdit ? 'حفظ تعديلات السند' : 'حفظ واعتماد الحركة (Ctrl+S)'}</button>
            </div>
          </div>
        </form>`, true, () => {
        if (saving) return false;
        if (!uncertain) return true;
        if (!window.openGlassConfirmModal) return false;
        return window.openGlassConfirmModal(
          'نتيجة الحفظ غير مؤكدة. لا تنشئ سنداً بديلاً قبل مراجعة السجل. هل تريد الإغلاق؟',
          'إغلاق دون إعادة الإرسال'
        ).then(allowed => {
          if (allowed && !saving) { load().catch(() => {}); return true; }
          return false;
        });
      });

      const switchCompTab = (tabKey) => {
        document.querySelectorAll('#txCompTabs .tab-btn').forEach((b) => b.classList.toggle('active', b.dataset.ctab === tabKey));
        document.getElementById('txTabOp').style.display = tabKey === 'op' ? 'block' : 'none';
        document.getElementById('txTabLines').style.display = tabKey === 'lines' ? 'block' : 'none';
        document.getElementById('txTabAtt').style.display = tabKey === 'att' ? 'block' : 'none';
        if (tabKey === 'att') updateSummary();
        if (window.fxSyncTabs) {
          requestAnimationFrame(() => window.fxSyncTabs());
        }
      };
      document.querySelectorAll('#txCompTabs .tab-btn').forEach((b) => b.addEventListener('click', () => switchCompTab(b.dataset.ctab)));
      document.querySelectorAll('.tx-next-tab').forEach((b) => b.addEventListener('click', () => switchCompTab(b.dataset.go)));

      const renderPreAtts = () => {
        const listEl = document.getElementById('txPreAttList');
        const cntEl = document.getElementById('txTabAttCnt');
        if (cntEl) cntEl.textContent = String(pendingAttachments.length);
        if (!listEl) return;
        listEl.innerHTML = pendingAttachments.map((f, idx) => `
          <div style="display:flex;justify-content:space-between;align-items:center;padding:6px 10px;border-radius:9px;background:var(--bg-hover);border:1px solid var(--border);font-size:12.5px;">
            <span class="mono">📎 ${escapeHtml(f.name)} (${Math.max(1, Math.round(f.size / 1024))} KB)</span>
            <button type="button" class="btn btn-sm btn-danger rm-pre-att" data-idx="${idx}" style="padding:2px 8px;">✕</button>
          </div>`).join('') || '<div style="font-size:12.5px;color:var(--muted);">لم يتم اختيار مرفقات بعد (اختياري).</div>';
        listEl.querySelectorAll('.rm-pre-att').forEach((b) => b.addEventListener('click', () => {
          pendingAttachments.splice(Number(b.dataset.idx), 1);
          renderPreAtts();
          updateSummary();
        }));
      };
      document.getElementById('txPreAttFiles').addEventListener('change', (e) => {
        const files = Array.from(e.target.files || []);
        for (const f of files) {
          if (f.size > 25 * 1024 * 1024) {
            if (window.showToast) window.showToast(`الملف ${f.name} يتجاوز الحد الأقصى (25 ميجابايت).`, 'error');
            continue;
          }
          pendingAttachments.push(f);
        }
        e.target.value = '';
        renderPreAtts();
        updateSummary();
      });
      renderPreAtts();

      const setTransType = (tt) => {
        document.getElementById('txType').value = tt;
        document.querySelectorAll('.tx-type-card').forEach((b) => b.classList.toggle('active', b.dataset.tt === tt));
        syncStores();
      if (window.fxSyncTabs) { requestAnimationFrame(() => window.fxSyncTabs()); setTimeout(() => window.fxSyncTabs(), 260); }
        updateSummary();
      };
      document.querySelectorAll('.tx-type-card').forEach((b) => b.addEventListener('click', () => setTransType(b.dataset.tt)));

      const syncStores = () => {
        const t = document.getElementById('txType').value;
        document.getElementById('fromWrap').style.display = (t === 'OUT' || t === 'TRANSFER') ? 'flex' : 'none';
        document.getElementById('toWrap').style.display = (t === 'IN' || t === 'TRANSFER') ? 'flex' : 'none';
        const dLbl = document.getElementById('txDirectorLbl');
        if (dLbl) dLbl.textContent = t === 'OUT' ? 'الموجّه بأمر الصرف' : t === 'TRANSFER' ? 'الموجّه بأمر التحويل' : 'الموجّه بأمر القبض';
        const mbox = (document.getElementById('txForm') && document.getElementById('txForm').closest('.modal-box')) || document.querySelector('.modal-backdrop.open .modal-box');
        if (mbox) mbox.setAttribute('data-accent', t === 'IN' ? 'in' : t === 'OUT' ? 'out' : 'transfer');
        const hintEl = document.getElementById('txSmartHint');
        if (hintEl) {
          hintEl.className = 'tx-smart-hint ' + (t === 'IN' ? 'tx-hint-in' : t === 'OUT' ? 'tx-hint-out' : 'tx-hint-tr');
          hintEl.textContent = t === 'IN'
            ? 'قبض: اختر مخزن الاستلام ثم أضف الأصناف لزيادة الرصيد.'
            : t === 'OUT'
              ? 'صرف: اختر مخزن المصدر وسيتم فحص الرصيد تلقائياً لمنع الرصيد السالب.'
              : 'تحويل: اختر مخزن المصدر والمخزن المستلم، ثم أضف الأصناف المراد تحويلها.';
        }
      };
      syncStores();
      document.getElementById('txOil').addEventListener('change', (e) => {
        document.getElementById('txCurMeter').style.display = e.target.checked ? 'block' : 'none';
        document.getElementById('txNextMeter').style.display = e.target.checked ? 'block' : 'none';
      });

      // Quick-Add buttons (+) for Directors, Entities, Drivers, Sectors
      document.querySelectorAll('.qa-btn').forEach((btn) => btn.addEventListener('click', async () => {
        const name = await window.openGlassPromptModal({
          title: 'إضافة سريعة',
          label: 'أدخل الاسم الجديد للإضافة السريعة:',
          placeholder: 'الاسم الكامل',
          minLength: 2,
          confirmText: 'إضافة واعتماد',
        });
        if (!name) return;
        try {
          const res = await apiFetch(`/api/ops/quick-add/${btn.dataset.kind}`, { method: 'POST', body: JSON.stringify({ name }) });
          const sel = document.getElementById(btn.dataset.sel);
          const opt = document.createElement('option');
          opt.value = String(res.item.id);
          opt.textContent = res.item.name;
          opt.selected = true;
          sel.appendChild(opt);
          lookups[btn.dataset.kind] = lookups[btn.dataset.kind] || [];
          lookups[btn.dataset.kind].push(res.item);
          if (window.showToast) window.showToast('تمت الإضافة السريعة بنجاح.');
        } catch (err) { if (window.showToast) window.showToast(err.message || 'تعذّرت الإضافة السريعة.', 'error'); }
      }));

      // Quick-Add Vehicle Modal (+) — C# 7-field Vehicle Quick-Add Parity
      const qaVehBtn = document.getElementById('qaVehBtn');
      if (qaVehBtn) qaVehBtn.addEventListener('click', () => {
        let vbd = document.getElementById('quickVehBackdrop');
        if (vbd) vbd.remove();
        vbd = document.createElement('div');
        vbd.id = 'quickVehBackdrop';
        vbd.className = 'modal-backdrop open';
        vbd.style.zIndex = '1650';
        vbd.innerHTML = `
          <div class="panel modal-box" style="max-width:520px;">
            <div class="section-head" style="margin-bottom:12px;">
              <h3>إضافة مركبة سريعة</h3>
              <button id="qvClose" type="button" class="btn btn-ghost btn-sm">✕</button>
            </div>
            <div id="qvErr" class="alert alert-error"></div>
            <form id="qvForm">
              <div class="form-grid-2">
                <div class="field"><label>الرقم المميز *</label><input name="unique_no" class="input mono" required placeholder="مثال: VEH-009"></div>
                <div class="field"><label>رقم اللوحة</label><input name="plate_no" class="input" placeholder="مثال: أ ب ج 4421"></div>
                <div class="field"><label>نوع المركبة</label><input name="vehicle_type" class="input" placeholder="بيك أب / صالون"></div>
                <div class="field"><label>الموديل</label><input name="model" class="input" placeholder="تويوتا هيلوكس"></div>
                <div class="field"><label>اللون</label><input name="color" class="input" placeholder="أبيض"></div>
                <div class="field"><label>سنة الصنع</label><input name="manufacture_year" type="number" min="1950" max="2100" class="input mono"></div>
              </div>
              <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:12px;">
                <button type="button" id="qvCan" class="btn">إلغاء</button>
                <button type="submit" class="btn btn-primary">حفظ واختيار المركبة</button>
              </div>
            </form>
          </div>`;
        document.body.appendChild(vbd);
        const closeQv = () => vbd.remove();
        document.getElementById('qvClose').addEventListener('click', closeQv);
        document.getElementById('qvCan').addEventListener('click', closeQv);
        vbd.addEventListener('click', (ev) => { if (ev.target === vbd) closeQv(); });
        document.getElementById('qvForm').addEventListener('submit', async (ev) => {
          ev.preventDefault();
          const fd = new FormData(ev.currentTarget);
          try {
            const res = await apiFetch('/api/master/vehicles', {
              method: 'POST',
              body: JSON.stringify({
                unique_no: fd.get('unique_no'),
                plate_no: fd.get('plate_no') || '',
                vehicle_type: fd.get('vehicle_type') || '',
                model: fd.get('model') || '',
                color: fd.get('color') || '',
                manufacture_year: fd.get('manufacture_year') ? Number(fd.get('manufacture_year')) : null,
                is_active: true,
              }),
            });
            const v = res.item;
            const sel = document.getElementById('txVeh');
            const opt = document.createElement('option');
            opt.value = String(v.vehicle_id);
            opt.textContent = `${v.unique_no} (${v.vehicle_type || v.plate_no || ''})`;
            opt.selected = true;
            sel.appendChild(opt);
            lookups.vehicles = lookups.vehicles || [];
            lookups.vehicles.push(v);
            if (window.showToast) window.showToast('تمت إضافة المركبة واختيارها بنجاح.');
            closeQv();
          } catch (err) {
            const eEl = document.getElementById('qvErr');
            eEl.textContent = err.message || 'تعذّر حفظ المركبة.';
            eEl.classList.add('show');
          }
        });
      });

      const linesWrap = document.getElementById('txLinesWrap');
      const populateUnitsForRow = (row, itemId, preselectedUnitId = null) => {
        const uList = (lookups.item_units_map && lookups.item_units_map[String(itemId)]) || lookups.units || [];
        const uSel = row.querySelector('.ln-unit');
        uSel.innerHTML = uList.map((u) => {
          const cf = u.conversion_factor ? ` (×${u.conversion_factor})` : '';
          return `<option value="${u.unit_id}" ${(preselectedUnitId ? u.unit_id === preselectedUnitId : u.is_default) ? 'selected' : ''}>${escapeHtml(u.unit_name)}${cf}</option>`;
        }).join('');
      };

      function updateSummary() {
        const rowsArr = Array.from(linesWrap.children);
        let totalBase = 0;
        rowsArr.forEach((r) => {
          const iid = Number(r.querySelector('.ln-item').value);
          const uid = Number(r.querySelector('.ln-unit').value);
          const q = Number(r.querySelector('.ln-qty').value) || 0;
          const uList = (lookups.item_units_map || {})[String(iid)] || [];
          const uObj = uList.find((x) => Number(x.unit_id) === uid);
          const f = uObj ? Number(uObj.conversion_factor || 1) : 1;
          totalBase += q * f;
        });
        const roundedBase = Math.round(totalBase * 1000) / 1000;
        const cntTab = document.getElementById('txTabLinesCnt');
        if (cntTab) cntTab.textContent = String(rowsArr.length);
        const sumEl = document.getElementById('txComposerSummary');
        if (sumEl) {
          sumEl.innerHTML = `<span class="pill pill-transfer">عدد الأصناف: ${rowsArr.length}</span><span class="pill pill-ok">إجمالي الأساسية: ${roundedBase}</span><span class="pill pill-phase">المرفقات: ${pendingAttachments.length}</span>`;
        }
        const card = document.getElementById('txLiveSummaryCard');
        if (card) {
          const tt = document.getElementById('txType').value;
          const ttAr = tt === 'IN' ? 'قبض (توريد)' : tt === 'OUT' ? 'صرف (إخراج)' : 'تحويل مخزني';
          const fromTxt = document.getElementById('txFrom')?.selectedOptions?.[0]?.textContent || '—';
          const toTxt = document.getElementById('txTo')?.selectedOptions?.[0]?.textContent || '—';
          const route = tt === 'IN' ? `إلى: ${toTxt}` : tt === 'OUT' ? `من: ${fromTxt}` : `${fromTxt} ← ${toTxt}`;
          card.innerHTML = `
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;font-size:13px;">
              <div><span style="color:var(--muted);">نوع الحركة:</span><br><strong>${ttAr}</strong></div>
              <div><span style="color:var(--muted);">المسار المخزني:</span><br><strong>${escapeHtml(route)}</strong></div>
              <div><span style="color:var(--muted);">عدد الأصناف:</span><br><strong class="mono">${rowsArr.length}</strong></div>
              <div><span style="color:var(--muted);">إجمالي الأساسية:</span><br><strong class="mono">${roundedBase}</strong></div>
            </div>`;
        }
      }

      const addLine = (prefill = null) => {
        const row = document.createElement('div');
        row.className = 'tx-line-row';
        row.style.cssText = 'display:grid;grid-template-columns:2.4fr 38px 1.2fr 0.8fr auto auto;gap:8px;align-items:center;';
        row.innerHTML = `
          <select class="select ln-item">${itemOpts}</select>
          <button type="button" class="btn btn-sm ln-find" title="بحث سريع F2" style="padding:7px 8px;">🔍</button>
          <select class="select ln-unit"></select>
          <input type="number" step="0.01" min="0.01" value="${prefill ? prefill.quantity : 1}" class="input mono ln-qty" required>
          <span class="pill pill-transfer ln-bal" style="min-width:82px;justify-content:center;">—</span>
          <button type="button" class="btn btn-sm btn-danger ln-del">✕</button>`;
        if (prefill) row.querySelector('.ln-item').value = String(prefill.item_id);

        const checkBal = async () => {
          const sid = document.getElementById('txFrom').value || document.getElementById('txTo').value;
          const iid = row.querySelector('.ln-item').value;
          if (!sid || !iid) return;
          try {
            const b = await apiFetch(`/api/ops/stock-balance?store_id=${sid}&item_id=${iid}`);
            const el = row.querySelector('.ln-bal');
            el.textContent = `رصيد: ${b.balance}`;
            el.className = 'pill ln-bal ' + (b.balance <= 0 ? 'pill-out' : 'pill-ok');
          } catch (_) {}
        };

        const itemSel = row.querySelector('.ln-item');
        populateUnitsForRow(row, Number(itemSel.value), prefill ? prefill.unit_id : null);
        itemSel.addEventListener('change', () => {
          populateUnitsForRow(row, Number(itemSel.value));
          checkBal();
          updateSummary();
        });
        row.querySelector('.ln-qty').addEventListener('input', updateSummary);
        row.querySelector('.ln-unit').addEventListener('change', updateSummary);
        row.querySelector('.ln-find').addEventListener('click', () => {
          openItemLookupPicker(document.getElementById('txFrom').value || document.getElementById('txTo').value, (pickedId) => {
            itemSel.value = String(pickedId);
            populateUnitsForRow(row, pickedId);
            const pickedUid = Number(row.querySelector('.ln-unit').value);
            const dup = Array.from(linesWrap.children).find((other) => other !== row && Number(other.querySelector('.ln-item').value) === Number(pickedId) && Number(other.querySelector('.ln-unit').value) === pickedUid);
            if (dup) {
              const dupQty = dup.querySelector('.ln-qty');
              const curQty = Number(row.querySelector('.ln-qty').value) || 1;
              dupQty.value = String((Number(dupQty.value) || 0) + curQty);
              row.remove();
              if (window.showToast) window.showToast('تم دمج الكمية مع السطر السابق.');
              updateSummary();
              return;
            }
            checkBal();
            updateSummary();
          });
        });
        row.querySelector('.ln-del').addEventListener('click', () => { row.remove(); updateSummary(); });
        linesWrap.appendChild(row);
        checkBal();
        updateSummary();
      };

      document.getElementById('addLineBtn').addEventListener('click', () => addLine(null));
      const scanTxBtn = document.getElementById('scanTxLineBtn');
      if (scanTxBtn && window.CameraScanner) {
        scanTxBtn.addEventListener('click', () => {
          const sid = document.getElementById('txFrom').value || document.getElementById('txTo').value || '';
          window.CameraScanner.openScannerModal({
            title: '📷 مسح باركود صنف لإضافته للسند',
            continuous: true,
            onCode: async (code) => {
              const res = await apiFetch(`/api/ops/items/by-code/${encodeURIComponent(code)}${sid ? '?store_id=' + sid : ''}`);
              const it = res.item;
              if (!lookups.items.some((x) => Number(x.item_id) === Number(it.item_id))) {
                lookups.items.push(it);
              }
              const existingRow = Array.from(linesWrap.children).find((r) => Number(r.querySelector('.ln-item').value) === Number(it.item_id));
              if (existingRow) {
                const qEl = existingRow.querySelector('.ln-qty');
                qEl.value = String((Number(qEl.value) || 0) + 1);
                updateSummary();
                return { text: `✅ تمت زيادة الكمية (+1): ${it.item_name} (${it.item_code})` };
              }
              addLine({ item_id: it.item_id, unit_id: it.unit_id, quantity: 1 });
              return { text: `✅ تمت إضافة الصنف: ${it.item_name} (${it.item_code})` };
            },
          });
        });
      }
      if (existing && existing.lines && existing.lines.length) {
        existing.lines.forEach((ln) => addLine(ln));
      } else {
        addLine(null);
      }

      const compKeyHandler = (e) => {
        const bdEl = document.getElementById('opsModalBackdrop');
        if (!bdEl || !bdEl.classList.contains('open') || !document.getElementById('txForm')) {
          document.removeEventListener('keydown', compKeyHandler);
          return;
        }
        if (e.key === 'F2') {
          e.preventDefault();
          switchCompTab('lines');
          const lastRow = linesWrap.lastElementChild;
          if (lastRow) lastRow.querySelector('.ln-find').click();
        } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'i') {
          e.preventDefault(); setTransType('IN');
        } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'o') {
          e.preventDefault(); setTransType('OUT');
        } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 't') {
          e.preventDefault(); setTransType('TRANSFER');
        } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'l') {
          e.preventDefault(); switchCompTab('lines'); addLine(null);
        } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
          e.preventDefault(); document.getElementById('txForm').requestSubmit();
        }
      };
      document.addEventListener('keydown', compKeyHandler);

      let openPreviewAfterSave = false;
      const spBtn = document.getElementById('txSavePreviewBtn');
      if (spBtn) spBtn.addEventListener('click', () => {
        openPreviewAfterSave = true;
        document.getElementById('txForm').requestSubmit();
      });

      const fileToBase64 = (file) => new Promise((resolve, reject) => {
        const rd = new FileReader();
        rd.onload = () => resolve(String(rd.result || '').split(',')[1] || '');
        rd.onerror = () => reject(new Error('تعذر قراءة الملف المرفق.'));
        rd.readAsDataURL(file);
      });

      document.getElementById('txForm').addEventListener('submit', async (e) => {
        e.preventDefault();
        const formEl = e.currentTarget;
        const alertEl = document.getElementById('opsModalAlert');
        alertEl.classList.remove('show');
        let lines;
        try {
          lines = Array.from(linesWrap.children).map((r) => ({
          item_id: Number(r.querySelector('.ln-item').value),
          unit_id: Number(r.querySelector('.ln-unit').value),
          quantity: window.ErpInputPro.requireFinancialDecimal(r.querySelector('.ln-qty'), 3, 0.001, 'الكمية'),
          }));
        } catch (err) {
          alertEl.textContent = err.message;
          alertEl.classList.add('show');
          return;
        }
        const bodyObj = {
          request_id: requestId,
          trans_type: document.getElementById('txType').value,
          trans_date: document.getElementById('txDate').value,
          from_store_id: document.getElementById('txFrom').value ? Number(document.getElementById('txFrom').value) : null,
          to_store_id: document.getElementById('txTo').value ? Number(document.getElementById('txTo').value) : null,
          director_id: document.getElementById('txDirector').value ? Number(document.getElementById('txDirector').value) : null,
          directed_entity_id: document.getElementById('txEntity').value ? Number(document.getElementById('txEntity').value) : null,
          driver_id: document.getElementById('txDriver').value ? Number(document.getElementById('txDriver').value) : null,
          sector_id: document.getElementById('txSector').value ? Number(document.getElementById('txSector').value) : null,
          ordered_by: document.getElementById('txOrdered').value.trim() || (document.getElementById('txDirector').value ? document.getElementById('txDirector').selectedOptions[0]?.textContent?.trim() || '' : ''),
          vehicle_id: document.getElementById('txVeh').value ? Number(document.getElementById('txVeh').value) : null,
          is_oil_change: document.getElementById('txOil').checked,
          current_meter: document.getElementById('txCurMeter').value ? Number(document.getElementById('txCurMeter').value) : null,
          next_oil_change_meter: document.getElementById('txNextMeter').value ? Number(document.getElementById('txNextMeter').value) : null,
          notes: document.getElementById('txNotes').value,
          lines,
        };
        const runSave = async () => {
          if (saving) return;
          const body = JSON.stringify(bodyObj);
          if (submittedBody !== null && submittedBody !== body) {
            alertEl.textContent = 'نتيجة الحفظ السابق غير مؤكدة. أعد المدخلات كما كانت قبل إعادة الطلب.';
            alertEl.classList.add('show');
            return;
          }
          submittedBody = body;
          saving = true;
          const endpoint = isEdit ? `/api/ops/transactions/${existing.trans_id}` : '/api/ops/transactions';
          const statusUrl = `/api/ops/transaction-requests/${requestId}?operation=${operation}`;
          let savedId = null;
          let attachmentWarning = false;
          let recoveredStatus = false;
          try {
            rememberPending({request_id:requestId, operation, trans_id:isEdit ? Number(existing.trans_id) : null});
            try {
              const savedRes = await apiFetch(endpoint, { method: isEdit ? 'PUT' : 'POST', body: submittedBody });
              savedId = savedRes.item && savedRes.item.trans_id;
              if (!savedId) throw new Error('لم يصل رقم السند.');
            } catch (err) {
              // The same request identity and payload remain frozen after an
              // uncertain response. Never issue a new financial request here.
              if (err.httpStatus === 400 && !uncertain) {
                clearPending(requestId);
                submittedBody = null;
                throw err;
              }
              uncertain = true;
              try {
                const result = await apiFetch(statusUrl);
                if (result.status === 'COMMITTED') { savedId = result.trans_id; recoveredStatus = true; }
              } catch (_) { /* keep uncertain state */ }
              if (!savedId) throw new Error('نتيجة الحفظ غير مؤكدة. أعد الحفظ بنفس المدخلات للتحقق دون تكرار السند.');
            }
            uncertain = false;
            clearPending(requestId);
            // Attachment delivery is separate from the committed financial
            // document. On uncertain upload, inspect the saved detail instead
            // of replaying the movement or uploading the whole batch again.
            if (recovery && recoveredStatus && pendingAttachments.length) attachmentWarning = true;
            for (const f of (recovery && recoveredStatus ? [] : pendingAttachments.slice())) {
              try {
                const b64 = await fileToBase64(f);
                await apiFetch(`/api/ops/transactions/${savedId}/attachments`, {
                  method: 'POST', body: JSON.stringify({ file_name: f.name, content_base64: b64 }),
                });
              } catch (_) { attachmentWarning = true; break; }
            }
            document.removeEventListener('keydown', compKeyHandler);
            saving = false;
            close();
            if (window.showToast) window.showToast(attachmentWarning
              ? 'تم حفظ السند. تحقق من المرفقات في تفاصيله قبل إعادة رفع أي ملف.'
              : recoveredStatus ? 'تم العثور على السند المعتمد سابقاً. راجع تفاصيله.' : 'تم حفظ واعتماد السند بنجاح.', attachmentWarning ? 'error' : 'success');
            try { await load(); } catch (_) { if (window.showToast) window.showToast('تم حفظ السند، تعذر تحديث القائمة.', 'error'); }
            if ((openPreviewAfterSave || attachmentWarning || recoveredStatus) && savedId) {
              openPreviewAfterSave = false;
              try { await openDetail(savedId); } catch (_) { if (window.showToast) window.showToast('افتح السند المحفوظ من القائمة.', 'error'); }
            }
          } catch (err) {
            openPreviewAfterSave = false;
            alertEl.textContent = err.message;
            alertEl.classList.add('show');
          } finally {
            saving = false;
          }
        };
        if (window.withSubmitLock) await window.withSubmitLock(formEl, runSave);
        else await runSave();
      });
    }

    async function openDetail(transId) {
      const [res, nav] = await Promise.all([
        apiFetch(`/api/ops/transactions/${transId}`),
        apiFetch(`/api/ops/transactions/${transId}/nav`),
      ]);
      const tx = res.item;
      openOpsModal(`تفاصيل السند ${escapeHtml(tx.trans_no)}`, `
        <div class="toolbar">
          <div class="toolbar-group">
            <button id="navFirst" class="btn btn-sm" ${!nav.first_id || nav.first_id === transId ? 'disabled' : ''}>⏮ الأول</button>
            <button id="navPrev" class="btn btn-sm" ${!nav.prev_id ? 'disabled' : ''}>◀ السابق</button>
            <button id="navNext" class="btn btn-sm" ${!nav.next_id ? 'disabled' : ''}>التالي ▶</button>
            <button id="navLast" class="btn btn-sm" ${!nav.last_id || nav.last_id === transId ? 'disabled' : ''}>الأخير ⏭</button>
          </div>
          <div class="toolbar-group">
            ${(!tx.is_cancelled && item.can_edit) ? '<button id="detEditBtn" class="btn btn-sm btn-gold">✎ تعديل السند</button>' : ''}
            <button id="detArchiveBtn" type="button" class="btn btn-sm btn-teal" title="ترحيل السند مباشرة إلى الأرشيف الإلكتروني">📁 ترحيل للأرشيف</button>
            ${item.can_print ? '<button id="printTxBtn" class="btn btn-primary">طباعة سند A4</button>' : ''}
          </div>
        </div>
        <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:16px;font-size:13.5px;">
          <div><strong>النوع:</strong> <span class="pill pill-transfer">${escapeHtml(tx.trans_type_ar)}</span></div>
          <div><strong>التاريخ:</strong> <span class="mono">${escapeHtml(tx.trans_date)}</span></div>
          <div><strong>الحالة:</strong> ${tx.is_cancelled ? `<span class="pill pill-out">ملغى: ${escapeHtml(tx.cancel_reason)}</span>` : '<span class="pill pill-ok">معتمد</span>'}</div>
          <div><strong>من مخزن:</strong> ${escapeHtml(tx.from_store || '—')}</div>
          <div><strong>إلى مخزن:</strong> ${escapeHtml(tx.to_store || '—')}</div>
          <div><strong>الموجه / الجهة:</strong> ${escapeHtml(tx.ordered_by || '—')}</div>
        </div>
        <div class="table-wrap" style="margin-bottom:18px;">
          <table>
            <thead><tr><th>كود الصنف</th><th>اسم الصنف</th><th>الوحدة</th><th>الكمية</th><th>بالوحدة الأساسية</th></tr></thead>
            <tbody>
              ${(tx.lines || []).map((l) => `<tr><td class="mono">${escapeHtml(l.item_code)}</td><td>${escapeHtml(l.item_name)}</td><td>${escapeHtml(l.unit_name)}</td><td class="mono">${l.quantity}</td><td class="mono">${l.base_quantity}</td></tr>`).join('')}
            </tbody>
          </table>
        </div>
        <div style="border-top:1px solid var(--border);padding-top:14px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
            <strong>المرفقات (${(tx.attachments || []).length})</strong>
            ${item.can_edit ? '<label class="btn btn-sm" style="cursor:pointer;">+ إرفاق ملف<input id="attFile" type="file" style="display:none;"></label>' : ''}
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            ${(tx.attachments || []).map((a) => `<a class="btn btn-sm" href="/api/ops/attachments/${a.attachment_id}" target="_blank">📎 ${escapeHtml(a.file_name)}</a>`).join('') || '<span style="color:var(--muted);font-size:13px;">لا توجد مرفقات</span>'}
          </div>
        </div>`);

      if (nav.first_id && nav.first_id !== transId) document.getElementById('navFirst').addEventListener('click', () => openDetail(nav.first_id));
      if (nav.prev_id) document.getElementById('navPrev').addEventListener('click', () => openDetail(nav.prev_id));
      if (nav.next_id) document.getElementById('navNext').addEventListener('click', () => openDetail(nav.next_id));
      if (nav.last_id && nav.last_id !== transId) document.getElementById('navLast').addEventListener('click', () => openDetail(nav.last_id));

      const eBtn = document.getElementById('detEditBtn');
      if (eBtn) eBtn.addEventListener('click', () => openComposer(tx));
      const arcBtn = document.getElementById('detArchiveBtn');
      if (arcBtn) {
        arcBtn.addEventListener('click', async () => {
          arcBtn.disabled = true;
          try {
            const resA = await apiFetch(`/api/ops/transactions/${transId}/archive-to-dms`, { method: 'POST' });
            if (window.showToast) window.showToast(resA.message || 'تم ترحيل السند إلى الأرشيف بنجاح');
          } finally {
            arcBtn.disabled = false;
          }
        });
      }
      const pBtn = document.getElementById('printTxBtn');
      if (pBtn) pBtn.addEventListener('click', () => printTransactionA4(tx, escapeHtml, apiFetch));
      const fIn = document.getElementById('attFile');
      if (fIn) fIn.addEventListener('change', async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = async () => {
          const b64 = String(reader.result).split(',')[1];
          await apiFetch(`/api/ops/transactions/${transId}/attachments`, {
            method: 'POST', body: JSON.stringify({ file_name: file.name, content_base64: b64 }),
          });
          openDetail(transId);
          load();
        };
        reader.readAsDataURL(file);
      });
    }

    await load();
    if (ctx.record?.type === 'transaction' && container.isConnected) {
      await openDetail(ctx.record.id);
    }else if(item.can_add===true&&container.isConnected&&container.querySelector('#newTxBtn:not(:disabled)')&&['ANY','IN','OUT','TRANSFER'].includes(ctx.record?.quickNewTxType)){
      openComposer(null,null,ctx.record.quickNewTxType);
    }
  }

  async function renderAnnualInventory(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;

    async function load() {
      const data = await apiFetch('/api/ops/annual-inventory');
      const rows = data.items || [];
      const stores = data.operational_stores || [];

      const __fSnap = window.captureInputFocus ? window.captureInputFocus() : null;
      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar">
            <span class="pill pill-transfer">جلسات الجرد السنوي: ${rows.length}</span>
            ${item.can_add ? '<button id="newInvBtn" class="btn btn-primary">+ بدء جلسة جرد سنوي</button>' : ''}
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>رقم الجلسة</th><th>السنة</th><th>المخزن</th><th>التاريخ</th><th>الأصناف</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((r) => `
                  <tr>
                    <td class="mono">${escapeHtml(r.inventory_no)}</td>
                    <td class="mono">${r.inventory_year}</td>
                    <td>${escapeHtml(r.store_path)}</td>
                    <td class="mono">${escapeHtml(r.inventory_date)}</td>
                    <td class="mono">${r.lines_count}</td>
                    <td><span class="pill ${r.status === 'APPROVED' ? 'pill-ok' : r.status === 'CANCELLED' ? 'pill-out' : 'pill-warn'}">${escapeHtml(r.status_ar)}</span></td>
                    <td><button class="btn btn-sm open-inv" data-id="${r.inventory_id}">فتح وإدخال الجرد</button></td>
                  </tr>`).join('') || '<tr><td colspan="7" style="text-align:center;color:var(--muted);">لم يتم إنشاء جلسات جرد بعد</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>`;

      const newBtn = document.getElementById('newInvBtn');
      if (newBtn) newBtn.addEventListener('click', () => {
        const sOpts = stores.map((s) => `<option value="${s.store_id}">${escapeHtml(s.store_path)}</option>`).join('');
        const today = new Date().toISOString().slice(0, 10);
        const { close } = openOpsModal('بدء جلسة جرد سنوي جديدة', `
          <form id="invCreateForm">
            <div class="form-grid-2">
              <div class="field"><label>سنة الجرد</label><input id="invYear" type="number" min="2000" max="2100" class="input mono" value="${new Date().getFullYear()}" required></div>
              <div class="field"><label>تاريخ الجرد</label><input id="invDate" type="date" class="input mono" value="${today}" required></div>
            </div>
            <div class="field"><label>المخزن المستهدف</label><select id="invStore" class="select">${sOpts}</select></div>
            <div class="field"><label>ملاحظات اللجنة</label><input id="invNotes" class="input" placeholder="مثال: جرد نهاية العام المالي"></div>
            <div style="display:flex;justify-content:flex-end;"><button type="submit" class="btn btn-primary">إنشاء الجلسة وجلب الأرصدة</button></div>
          </form>`, false);
        document.getElementById('invCreateForm').addEventListener('submit', async (e) => {
          e.preventDefault();
          const formEl = e.currentTarget;
          await (window.withSubmitLock ? window.withSubmitLock(formEl, async () => {
            const res = await apiFetch('/api/ops/annual-inventory', {
              method: 'POST',
              body: JSON.stringify({
                inventory_year: Number(document.getElementById('invYear').value),
                store_id: Number(document.getElementById('invStore').value),
                inventory_date: document.getElementById('invDate').value,
                notes: document.getElementById('invNotes').value,
              }),
            });
            close();
            await load();
            openSession(res.item.inventory_id);
          }) : Promise.resolve());
        });
      });

      container.querySelectorAll('.open-inv').forEach((b) => b.addEventListener('click', () => openSession(Number(b.dataset.id))));
    }

    async function openSession(invId) {
      const __fSnap = window.captureInputFocus ? window.captureInputFocus() : null;
      const res = await apiFetch(`/api/ops/annual-inventory/${invId}`);
      const ses = res.item;
      const editable = ['IN_PROGRESS','DRAFT','IN_REVIEW','REVIEW'].includes(ses.status);

      // Keep drafts local to this session. Only acknowledged writes affect progress.
      const edits = new Map(), saving = new Set();
      let acting = false;
      const pending = () => {
        if (!acting && !edits.size && !saving.size) return false;
        window.showToast?.('احفظ تعديلات الجرد وانتظر اكتمال الحفظ أولاً.', 'error');
        return true;
      };
      openOpsModal(`جلسة الجرد ${escapeHtml(ses.inventory_no)} — ${escapeHtml(ses.store_path)}`, `
        <div class="toolbar">
          <div class="toolbar-group">
            <span class="pill pill-transfer">${escapeHtml(ses.status_ar)}</span>
            <span class="pill pill-ok">مطابق: ${ses.summary.matched}</span>
            <span class="pill pill-in">زيادة: ${ses.summary.surplus}</span>
            <span class="pill pill-out">عجز: ${ses.summary.shortage}</span>
          </div>
          <div class="toolbar-group">
            ${(editable && !['IN_REVIEW','REVIEW'].includes(ses.status) && item.can_edit) ? '<button id="invReviewBtn" class="btn btn-sm">إرسال للمراجعة</button>' : ''}
            ${(editable && item.can_edit) ? '<button id="invApproveBtn" class="btn btn-sm btn-primary">اعتماد وإغلاق (تسوية آلية)</button>' : ''}
            ${(editable && item.can_delete) ? '<button id="invCancelBtn" class="btn btn-sm btn-danger">إلغاء الجلسة</button>' : ''}
          </div>
        </div>
        <div class="toolbar" style="margin-bottom:10px;">
          <div class="toolbar-group">
            ${(editable && item.can_edit) ? '<button type="button" id="scanInvCamBtn" class="btn btn-sm btn-primary">📷 جرد بالكاميرا</button>' : ''}
            <input id="invLineSearch" class="input" style="width:220px;" placeholder="بحث بالصنف أو الكود...">
            <select id="invLineFilter" class="select" style="width:170px;">
              <option value="ALL">كل الأصناف (${(ses.lines || []).length})</option>
              <option value="UNCOUNTED">لم يُجرد بعد</option>
              <option value="COUNTED">تم جرده</option>
              <option value="DIFF">يوجد فرق (زيادة/عجز)</option>
            </select>
          </div>
          <span id="invProgressPill" class="pill pill-phase">تم جرد ${(ses.lines || []).filter((l) => l.counted_quantity !== null && l.counted_quantity !== undefined).length} من ${(ses.lines || []).length}</span>
        </div>
        <div class="table-wrap" id="invLinesWrap"></div>
        <div id="invLinesPager"></div>
        ${editable&&item.can_edit?'<div id="invLotPanel" role="status">جاري فحص التشغيلات المفعلة...</div>':''}`, true, () => {
        if (acting || saving.size) return !pending();
        return !edits.size || window.openGlassConfirmModal('إغلاق الجرد وتجاهل الكميات غير المحفوظة؟');
      });

      const panel = document.getElementById('invLinesWrap');
      const byId = new Map((ses.lines || []).map(line => [Number(line.inventory_line_id), line]));
      async function saveCount(lid, val) {
        if (acting || saving.has(lid) || !panel.isConnected) return false;
        const line = byId.get(lid);
        saving.add(lid);
        panel.querySelectorAll(`[data-lid="${lid}"]`).forEach(el => { el.disabled = true; });
        try {
          await apiFetch(`/api/ops/annual-inventory/lines/${lid}`, {
            method: 'PUT', body: JSON.stringify({ counted_quantity: val, notes: line.notes ?? '' })
          });
          line.counted_quantity = val;
          line.variance = Number((val - line.system_quantity).toFixed(3));
          edits.delete(lid);
          if (!panel.isConnected) return true;
          const prog = document.getElementById('invProgressPill');
          if (prog) prog.textContent = `تم جرد ${ses.lines.filter(l => l.counted_quantity != null).length} من ${ses.lines.length}`;
          window.showToast?.('تم حفظ كمية الجرد بنجاح');
          return true;
        } catch (err) {
          window.showToast?.(String(err.message || 'تعذر حفظ كمية الجرد.'), 'error');
          return false;
        } finally {
          saving.delete(lid);
          renderInvLines();
        }
      }

      let invPage = 1;
      let invSize = window.PagerPro ? window.PagerPro.getSavedSize('moit_ps_inv', 30) : 30;
      let invSearch = '';
      let invFilter = 'ALL';

      function renderInvLines() {
        if (!panel.isConnected) return;
        const allLines = ses.lines || [];
        const q = invSearch.trim().toLowerCase();
        const filtered = allLines.filter((l) => {
          const isCounted = l.counted_quantity !== null && l.counted_quantity !== undefined;
          const diff = isCounted ? Number((l.counted_quantity - l.system_quantity).toFixed(3)) : null;
          if (invFilter === 'UNCOUNTED' && isCounted) return false;
          if (invFilter === 'COUNTED' && !isCounted) return false;
          if (invFilter === 'DIFF' && (!isCounted || diff === 0)) return false;
          if (q && !String(l.item_code || '').toLowerCase().includes(q) && !String(l.item_name || '').toLowerCase().includes(q)) return false;
          return true;
        });
        const total = filtered.length;
        const totalPages = Math.max(1, Math.ceil(total / invSize));
        if (invPage > totalPages) invPage = totalPages;
        const slice = filtered.slice((invPage - 1) * invSize, invPage * invSize);

        const wrap = document.getElementById('invLinesWrap');
        if (!wrap) return;
        wrap.innerHTML = `<table>
          <thead><tr><th>الكود</th><th>الصنف</th><th>الرصيد الدفتري</th><th>الجرد الفعلي</th><th>الفرق</th><th>حفظ</th></tr></thead>
          <tbody>
            ${slice.map((l) => `
              <tr>
                <td class="mono">${escapeHtml(l.item_code)}</td>
                <td>${escapeHtml(l.item_name)}</td>
                <td>
                  <div class="mono">${l.system_quantity}</div>
                  ${l.system_breakdown ? `<div style="font-size:11px;color:#2DD4BF;margin-top:2px;">${escapeHtml(l.system_breakdown)}</div>` : ''}
                </td>
                <td>
                  <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                    <input type="number" step="0.001" min="0" class="input mono cnt-in" data-lid="${l.inventory_line_id}" value="${escapeHtml(String(edits.get(Number(l.inventory_line_id)) ?? l.counted_quantity ?? ''))}" style="width:105px;" ${editable && item.can_edit ? '' : 'disabled'}>
                    ${(editable && item.can_edit && (l.units || []).length > 1) ? `<button type="button" class="btn btn-sm calc-unit-ln" data-lid="${l.inventory_line_id}" title="حاسبة العد بالوحدات المركّبة">🧮 عدّ بالوحدات</button>` : ''}
                  </div>
                </td>
                <td class="mono">${l.counted_quantity === null || l.counted_quantity === undefined ? '—' : ((l.counted_quantity - l.system_quantity) > 0 ? '+' + (l.counted_quantity - l.system_quantity).toFixed(3) : (l.counted_quantity - l.system_quantity).toFixed(3))}</td>
                <td>${editable && item.can_edit ? `<button class="btn btn-sm btn-primary save-ln" data-lid="${l.inventory_line_id}">حفظ</button>` : '—'}</td>
              </tr>`).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--muted);">لا توجد أصناف مطابقة للفلتر</td></tr>'}
          </tbody></table>`;

        wrap.querySelectorAll('[data-lid]').forEach(el => {
          if (saving.has(Number(el.dataset.lid))) el.disabled = true;
        });
        wrap.querySelectorAll('.cnt-in').forEach(input => input.addEventListener('input', () => {
          const lid = Number(input.dataset.lid);
          if (!input.validity.badInput && input.value === String(byId.get(lid).counted_quantity ?? '')) edits.delete(lid);
          else edits.set(lid, input.value);
        }));
        wrap.querySelectorAll('.save-ln').forEach((b) => b.addEventListener('click', async () => {
          const lid = Number(b.dataset.lid);
          const inp = wrap.querySelector(`.cnt-in[data-lid="${lid}"]`);
          const val = window.ErpInputPro.parseFinancialDecimal(inp.value, 3, 0);
          if (val === null) {
            if (window.showToast) window.showToast('يرجى إدخال كمية فعلية صحيحة (0 أو أكبر).', 'error');
            return;
          }
          await saveCount(lid, val);
        }));

        wrap.querySelectorAll('.calc-unit-ln').forEach((btn) => btn.addEventListener('click', () => {
          const lid = Number(btn.dataset.lid);
          const targetLine = (ses.lines || []).find((x) => x.inventory_line_id === lid);
          if (!targetLine || pending()) return;
          const sortedUnits = [...(targetLine.units || [])].sort((a, b) => Number(b.conversion_factor || 1) - Number(a.conversion_factor || 1));
          const baseUnit = sortedUnits[sortedUnits.length - 1] || { unit_name: targetLine.unit_name || '' };
          const bd = document.createElement('div');
          bd.className = 'modal-backdrop open';
          bd.className = 'modal-backdrop erp-glass-backdrop open';
          bd.innerHTML = `
            <div class="panel modal-box erp-glass-modal" style="--erp-modal-w:460px;">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
                <h3 style="margin:0;font-size:15.5px;color:#F0FDFA;">🧮 حاسبة العدّ بالوحدات — ${escapeHtml(targetLine.item_name)}</h3>
                <button type="button" class="btn btn-sm uc-close">✕</button>
              </div>
              <div style="font-size:12px;color:#94A3B8;margin-bottom:12px;">أدخل عدد كل وحدة على الرف؛ سيحسب النظام الإجمالي تلقائياً بالوحدة الصغرى (${escapeHtml(baseUnit.unit_name || '')}).</div>
              <div class="uc-rows" style="display:grid;gap:10px;margin-bottom:14px;">
                ${sortedUnits.map((u, idx) => `
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;background:rgba(15,39,52,0.7);padding:8px 12px;border-radius:10px;border:1px solid rgba(45,212,191,0.18);">
                    <div>
                      <div style="font-weight:700;font-size:13px;color:#F0FDFA;">${escapeHtml(u.unit_name)}</div>
                      <div style="font-size:11px;color:#94A3B8;">معامل التحويل: × ${u.conversion_factor}</div>
                    </div>
                    <input type="number" min="0" step="${Number(u.conversion_factor) === 1 ? '0.001' : '1'}" value="0" class="input mono uc-inp" data-cf="${u.conversion_factor}" data-idx="${idx}" style="width:110px;text-align:center;">
                  </div>`).join('')}
              </div>
              <div style="background:rgba(6,78,59,0.35);border:1px solid rgba(16,185,129,0.45);border-radius:12px;padding:10px 14px;display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
                <span style="font-size:13px;color:#A7F3D0;">الإجمالي بالوحدة الصغرى:</span>
                <strong class="mono uc-total" style="font-size:18px;color:#34D399;">0 ${escapeHtml(baseUnit.unit_name || '')}</strong>
              </div>
              <div style="display:flex;justify-content:flex-end;gap:8px;">
                <button type="button" class="btn uc-close">إلغاء</button>
                <button type="button" class="btn btn-primary uc-apply">✅ تطبيق وحفظ الجرد</button>
              </div>
            </div>`;
          document.body.appendChild(bd);
          // Multiply DECIMAL(18,3) counts and DECIMAL(18,6) factors exactly.
          const scaled = (text, places) => {
            const [whole, fraction = ''] = text.split('.');
            return BigInt(whole + fraction.padEnd(places, '0'));
          };
          const computeTotal = () => {
            const output = bd.querySelector('.uc-total');
            output.textContent = 'تحقق من الكميات ودقة التحويل';
            let sum = 0n;
            for (const el of bd.querySelectorAll('.uc-inp')) {
              const count = window.ErpInputPro.parseFinancialDecimal(el.value, 3, 0);
              const factor = window.ErpInputPro.parseFinancialDecimal(el.dataset.cf, 6, 0);
              if (count === null || !factor) return null;
              sum += scaled(el.value, 3) * scaled(el.dataset.cf, 6);
            }
            // A fractional thousandth cannot be submitted as an exact stock count.
            if (sum % 1000000n !== 0n) return null;
            const digits = String(sum / 1000000n).padStart(4, '0');
            const val = window.ErpInputPro.parseFinancialDecimal(
              digits.slice(0, -3) + '.' + digits.slice(-3), 3, 0);
            if (val !== null) output.textContent = `${val} ${baseUnit.unit_name || ''}`;
            return val;
          };
          bd.querySelectorAll('.uc-inp').forEach((el) => el.addEventListener('input', computeTotal));
          bd.querySelectorAll('.uc-close').forEach((el) => el.addEventListener('click', () => bd.remove()));
          bd.addEventListener('click', (e) => { if (e.target === bd) bd.remove(); });
          bd.querySelector('.uc-apply').addEventListener('click', async () => {
            if (pending()) return;
            const totalBase = computeTotal();
            if (totalBase === null) {
              window.showToast?.('أدخل كميات صحيحة دون فراغ أو قيمة سالبة وبدقة لا تتجاوز ثلاث منازل.', 'error');
              return;
            }
            const apply = bd.querySelector('.uc-apply');
            apply.disabled = true;
            if (await saveCount(lid, totalBase)) bd.remove();
            else apply.disabled = false;
          });
        }));

        if (window.PagerPro) {
          window.PagerPro.render(document.getElementById('invLinesPager'), {
            page: invPage, pageSize: invSize, totalCount: total, totalPages,
            pageSizes: [20, 30, 50, 100], storageKey: 'moit_ps_inv',
            onChange: (p, ps) => { invPage = p; invSize = ps; renderInvLines(); },
          });
        }
      }

      const invSearchEl = document.getElementById('invLineSearch');
      const debInv = window.PagerPro ? window.PagerPro.debounce((v) => { invSearch = v; invPage = 1; renderInvLines(); }, 250) : ((v) => { invSearch = v; invPage = 1; renderInvLines(); });
      if (invSearchEl) window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(invSearchEl, debInv) : invSearchEl.addEventListener('input', (e) => debInv(e.target.value));
      const scanInvBtn = document.getElementById('scanInvCamBtn');
      if (scanInvBtn && window.CameraScanner) {
        const refreshInvProgress = () => {
          const prog = document.getElementById('invProgressPill');
          if (prog) prog.textContent = `تم جرد ${(ses.lines || []).filter((l) => l.counted_quantity !== null && l.counted_quantity !== undefined).length} من ${(ses.lines || []).length}`;
          renderInvLines();
        };
        scanInvBtn.addEventListener('click', () => {
          if (pending()) return;
          window.CameraScanner.openScannerModal({
            title: `📷 الجرد السريع بالكاميرا — ${escapeHtml(ses.inventory_no || '')}`,
            continuous: true,
            showModeToggle: true,
            onCode: async (code, ctx) => {
              let payload = { item_code: code, delta: 1 };
              if (ctx && ctx.mode === 'manual_qty') {
                const qtyStr = await window.openGlassPromptModal({
                  title: `إدخال الكمية الفعلية — ${code}`,
                  label: 'أدخل العدد الفعلي المجرود لهذا الصنف:',
                  placeholder: 'مثال: 25',
                  confirmText: 'حفظ العدد',
                });
                if (qtyStr === null) return { text: 'تم إلغاء الإدخال اليدوي.' };
                const qty = window.ErpInputPro.parseFinancialDecimal(qtyStr, 3, 0);
                if (qty === null) throw new Error('كمية الجرد غير صالحة أو تتجاوز الدقة المسموحة.');
                payload = { item_code: code, set_qty: qty };
              }
              const r = await apiFetch(`/api/ops/inventory/${ses.inventory_id}/scan-increment`, {
                method: 'POST',
                body: JSON.stringify(payload),
              });
              const ln = r.line;
              const targetLn = (ses.lines || []).find((x) => Number(x.item_id) === Number(ln.item_id));
              if (targetLn) { targetLn.counted_quantity = ln.counted_quantity; targetLn.variance = ln.variance; }
              refreshInvProgress();
              return {
                recordHistory: payload.delta === 1,
                label: `${ln.item_name} (الفعلي: ${ln.counted_quantity})`,
                text: `✅ ${ln.item_name} — الدفتري: ${ln.system_quantity} · الفعلي: ${ln.counted_quantity} · الفرق: ${ln.variance}`,
              };
            },
            onUndo: async (code) => {
              const r = await apiFetch(`/api/ops/inventory/${ses.inventory_id}/scan-increment`, {
                method: 'POST',
                body: JSON.stringify({ item_code: code, delta: -1 }),
              });
              const ln = r.line;
              const targetLn = (ses.lines || []).find((x) => Number(x.item_id) === Number(ln.item_id));
              if (targetLn) { targetLn.counted_quantity = ln.counted_quantity; targetLn.variance = ln.variance; }
              refreshInvProgress();
              if (window.showToast) window.showToast(`تم التراجع (-1) عن ${ln.item_name} — الفعلي الآن: ${ln.counted_quantity}`);
            },
          });
        });
      }
      if (__fSnap && window.restoreInputFocus) window.restoreInputFocus(__fSnap);
      const invFiltEl = document.getElementById('invLineFilter');
      if (invFiltEl) invFiltEl.addEventListener('change', (e) => { invFilter = e.target.value; invPage = 1; renderInvLines(); });
      renderInvLines();

      const lotPanel=document.getElementById('invLotPanel');
      let lotTemplate=null,lotReady=!lotPanel;
      if(lotPanel){
        const approve=document.getElementById('invApproveBtn');
        if(approve)approve.disabled=true;
        try{
          lotTemplate=await apiFetch(`/api/ops/annual-inventory/${invId}/lot-template`);
          if(!lotPanel.isConnected)return;
          if(!lotTemplate.items.length){lotPanel.textContent='';}
          else{
            lotPanel.innerHTML='<h4>الجرد الفعلي للتشغيلات</h4><p>أدخل الكميات الفعلية، ولا تُنسخ الأرصدة الدفترية تلقائياً. سجل صفراً صريحاً للتشغيل المفقود.</p><label>مرجع الجرد <input id="invLotEvidence" class="input" maxlength="200"></label><div class="table-wrap"><table><thead><tr><th>الصنف</th><th>التشغيل</th><th>الصلاحية</th><th>الدفتري</th><th>الفعلي (أساسي)</th><th></th></tr></thead><tbody id="invLotRows"></tbody></table></div><button type="button" id="invLotAdd" class="btn btn-sm">إضافة تشغيل فعلي جديد</button>';
            const tbody=lotPanel.querySelector('#invLotRows');
            function addRow(existing){
              if(tbody.children.length>=1000)return;
              const tr=document.createElement('tr');
              tr.innerHTML='<td><select class="input" aria-label="الصنف"></select></td><td><input class="input" maxlength="100" aria-label="التشغيل"></td><td><input type="date" class="input" aria-label="الصلاحية"></td><td class="mono"></td><td><input class="input mono" maxlength="20" inputmode="decimal" aria-label="الكمية الفعلية"></td><td><button type="button" class="btn btn-sm">حذف</button></td>';
              const [select,code,expiry,qty]=tr.querySelectorAll('select,input');
              lotTemplate.items.forEach(i=>select.add(new Option(i.item_name+' — '+i.item_code,i.item_id)));
              if(existing){
                select.value=existing.item_id;code.value=existing.batch_code??'';expiry.value=existing.expiry_date??'';
                select.disabled=code.disabled=expiry.disabled=true;
                tr.children[3].textContent=existing.recorded_quantity;
                tr.querySelector('button').disabled=true;
              }else{
                tr.children[3].textContent='—';tr.querySelector('button').onclick=()=>tr.remove();
              }
              qty.value='';tbody.appendChild(tr);
            }
            lotTemplate.rows.forEach(addRow);
            lotPanel.querySelector('#invLotAdd').onclick=()=>addRow(null);
          }
          lotReady=true;if(approve)approve.disabled=false;
        }catch(err){if(lotPanel.isConnected)lotPanel.textContent='تعذر التحقق من التشغيلات؛ لا يمكن الاعتماد. '+String(err.message||'');}
      }
      const bindAction = (btnId, act, msg) => {
        const el = document.getElementById(btnId);
        if (el) el.addEventListener('click', async () => {
          if(el.disabled || pending())return;
          const body={notes:'تنفيذ من واجهة الويب'};
          if(act==='approve'){
            if(!lotReady)return;
            if(lotTemplate?.items.length){
              body.lot_evidence=lotPanel.querySelector('#invLotEvidence').value.trim();
              body.lot_counts=Array.from(lotPanel.querySelectorAll('#invLotRows tr')).map(tr=>{
                const [item,code,expiry,qty]=tr.querySelectorAll('select,input');
                return {item_id:Number(item.value),batch_code:code.value.trim()||null,expiry_date:expiry.value||null,quantity:qty.value.trim()};
              });
              if(!body.lot_evidence||body.lot_counts.some(r=>!/^\d{1,14}(\.\d{1,3})?$/.test(r.quantity)||(!r.batch_code&&r.expiry_date))){
                window.showToast?.('أكمل مرجع الجرد والكميات الفعلية لكل تشغيل.');return;
              }
            }
          }
          if (!(await window.openGlassConfirmModal(msg))||!el.isConnected||pending()) return;
          acting=true;
          panel.inert=true;
          el.disabled=true;
          try{
            await apiFetch(`/api/ops/annual-inventory/${invId}/${act}`, { method: 'POST', body: JSON.stringify(body) });
            await openSession(invId);
            load();
          }catch(err){window.showToast?.(String(err.message||'تعذر تنفيذ الإجراء.'));}
          finally{acting=false;panel.inert=false;if(el.isConnected)el.disabled=false;}
        });
      };
      bindAction('invReviewBtn', 'review', 'إرسال جلسة الجرد للمراجعة؟');
      bindAction('invApproveBtn', 'approve', 'اعتماد وإغلاق الجرد وتوليد سندات التسوية الآلية؟');
      bindAction('invCancelBtn', 'cancel', 'إلغاء جلسة الجرد؟');
    }

    await load();
  }

  window.OpsUI = {
    async render(item, container, ctx) {
      if (item.screen_name === 'Transactions') return renderTransactions(item, container, ctx);
      if (item.screen_name === 'AnnualInventory') return renderAnnualInventory(item, container, ctx);
    },
  };
})();
