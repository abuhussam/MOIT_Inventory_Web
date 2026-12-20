/**
 * ERP Phase 3 — Sovereign Luminous Glass Treasury, Vouchers & Post-Dated Cheques UI (v13.2)
 * Screens: TreasurySetup, TreasuryVouchers, ChequesRegister
 * Zero native dialogs, full RTL, RBAC-gated, live GL balances & automatic double-entry integration.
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

  function openModal(title, bodyHtml, onSubmit, widthPx = 700) {
    return window.GlassModalPro.open({ title, bodyHtml, onSubmit, widthPx, errorFallback: 'تعذّر حفظ البيانات.' });
  }

  function chequePill(st, stAr) {
    const cls = st === 'CLEARED' ? 'pill-ok' : (st === 'BOUNCED' || st === 'CANCELLED' ? 'pill-out' : 'pill-transfer');
    return `<span class="pill ${cls}">${stAr || st}</span>`;
  }

  // ==========================================================
  // 1. TREASURY SETUP (الصناديق النقدية والحسابات البنكية)
  // ==========================================================
  async function renderTreasurySetup(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let tab = 'boxes';

    async function load() {
      const [sum, boxesRes, banksRes, brRes, curRes] = await Promise.all([
        apiFetch('/api/treasury/summary'),
        apiFetch('/api/treasury/cash-boxes?include_inactive=true'),
        apiFetch('/api/treasury/bank-accounts?include_inactive=true'),
        apiFetch('/api/accounting/branches'),
        apiFetch('/api/accounting/currencies'),
      ]);
      const boxes = boxesRes.items || [];
      const banks = banksRes.items || [];
      const branches = brRes.items || [];
      const currencies = curRes.items || [];

      const brOpts = (sel) => branches.map((b) => `<option value="${b.branch_id}" ${b.branch_id === sel ? 'selected' : ''}>${escapeHtml(b.branch_name)}</option>`).join('');
      const curOpts = (sel) => currencies.map((c) => `<option value="${c.currency_id}" ${(sel ? c.currency_id === sel : c.is_base) ? 'selected' : ''}>${escapeHtml(c.currency_code)} — ${escapeHtml(c.currency_name)}</option>`).join('');

      container.innerHTML = `
        <div class="kpi-grid" style="margin-bottom:16px;">
          <div class="panel kpi-card" style="--kpi-accent:var(--emerald);">
            <div class="kpi-label">إجمالي أرصدة الصناديق</div>
            <div class="kpi-value mono">${fmtNum(sum.total_cash_base)}</div>
            <div class="kpi-sub">${sum.cash_boxes_count} صندوق نقدي نشط</div>
          </div>
          <div class="panel kpi-card" style="--kpi-accent:var(--primary);">
            <div class="kpi-label">إجمالي أرصدة البنوك</div>
            <div class="kpi-value mono">${fmtNum(sum.total_bank_base)}</div>
            <div class="kpi-sub">${sum.bank_accounts_count} حساب بنكي نشط</div>
          </div>
          <div class="panel kpi-card" style="--kpi-accent:var(--amber);">
            <div class="kpi-label">شيكات واردة تحت التحصيل</div>
            <div class="kpi-value mono">${fmtNum(sum.pending_incoming_amount)}</div>
            <div class="kpi-sub">${sum.pending_incoming_count} شيك قيد الانتظار</div>
          </div>
          <div class="panel kpi-card" style="--kpi-accent:var(--violet);">
            <div class="kpi-label">شيكات مستحقة خلال 7 أيام</div>
            <div class="kpi-value mono">${sum.due_soon_count}</div>
            <div class="kpi-sub">محصّلة: ${sum.cleared_count} · مرتجعة: ${sum.bounced_count}</div>
          </div>
        </div>

        <div class="panel section-card">
          <div class="toolbar">
            <div class="erp-subtabs">
              <button type="button" id="trsTabBoxes" class="erp-subtab ${tab === 'boxes' ? 'active' : ''}">💵 الصناديق النقدية (${boxes.length})</button>
              <button type="button" id="trsTabBanks" class="erp-subtab ${tab === 'banks' ? 'active' : ''}">🏦 الحسابات البنكية (${banks.length})</button>
            </div>
            <div class="toolbar-group">
              ${item.can_add ? `<button type="button" id="trsAddBtn" class="btn btn-primary">${tab === 'boxes' ? '+ صندوق نقدي جديد' : '+ حساب بنكي جديد'}</button>` : ''}
            </div>
          </div>

          ${tab === 'boxes' ? `
            <div class="table-wrap">
              <table>
                <thead><tr><th>الكود</th><th>اسم الصندوق</th><th>الفرع</th><th>الحساب المحاسبي</th><th>العملة</th><th>الرصيد الحي (أساسي)</th><th>الحالة</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${boxes.map((b) => `
                    <tr>
                      <td class="mono">${escapeHtml(b.box_code)}</td>
                      <td style="font-weight:700;">${escapeHtml(b.box_name)}</td>
                      <td>${escapeHtml(b.branch_name)}</td>
                      <td class="mono">${escapeHtml(b.account_code)} — ${escapeHtml(b.account_name)}</td>
                      <td class="mono">${escapeHtml(b.currency_code)}</td>
                      <td class="mono" style="font-weight:700;color:var(--emerald);">${fmtNum(b.balance_base)}</td>
                      <td><span class="pill ${b.is_active ? 'pill-ok' : 'pill-out'}">${b.is_active ? 'نشط' : 'موقوف'}</span></td>
                      <td>${item.can_edit ? `<button type="button" class="btn btn-sm edit-box-btn" data-id="${b.cash_box_id}">تعديل</button>` : ''}</td>
                    </tr>`).join('')}
                </tbody>
              </table>
            </div>` : `
            <div class="table-wrap">
              <table>
                <thead><tr><th>الكود</th><th>اسم البنك</th><th>رقم الحساب / IBAN</th><th>الفرع</th><th>الحساب المحاسبي</th><th>الرصيد الحي (أساسي)</th><th>الحالة</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${banks.map((b) => `
                    <tr>
                      <td class="mono">${escapeHtml(b.bank_code)}</td>
                      <td style="font-weight:700;">${escapeHtml(b.bank_name)}</td>
                      <td class="mono">${escapeHtml(b.account_number || '—')}${b.iban ? '<br><small style="color:var(--muted);">' + escapeHtml(b.iban) + '</small>' : ''}</td>
                      <td>${escapeHtml(b.branch_name)}</td>
                      <td class="mono">${escapeHtml(b.account_code)} — ${escapeHtml(b.account_name)}</td>
                      <td class="mono" style="font-weight:700;color:var(--primary);">${fmtNum(b.balance_base)}</td>
                      <td><span class="pill ${b.is_active ? 'pill-ok' : 'pill-out'}">${b.is_active ? 'نشط' : 'موقوف'}</span></td>
                      <td>${item.can_edit ? `<button type="button" class="btn btn-sm edit-bank-btn" data-id="${b.bank_account_id}">تعديل</button>` : ''}</td>
                    </tr>`).join('')}
                </tbody>
              </table>
            </div>`}
        </div>`;

      if (window.ErpFxPro) window.ErpFxPro.enhanceCards(container);
      document.getElementById('trsTabBoxes').addEventListener('click', () => { tab = 'boxes'; load(); });
      document.getElementById('trsTabBanks').addEventListener('click', () => { tab = 'banks'; load(); });

      const showBoxForm = (existing = null) => {
        openModal(existing ? 'تعديل صندوق نقدي' : 'إضافة صندوق نقدي جديد (يُنشأ له حساب فرعي تلقائياً تحت 1101)', `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>كود الصندوق (تلقائي إذا تُرك فارغاً)</label><input name="box_code" class="input mono" value="${escapeHtml(existing ? existing.box_code : '')}" ${existing ? 'disabled' : ''}></div>
              <div class="field"><label>اسم الصندوق</label><input name="box_name" class="input" value="${escapeHtml(existing ? existing.box_name : '')}" required></div>
              <div class="field"><label>الفرع</label><select name="branch_id" class="select">${brOpts(existing ? existing.branch_id : null)}</select></div>
              <div class="field"><label>العملة</label><select name="currency_id" class="select" ${existing ? 'disabled' : ''}>${curOpts(existing ? existing.currency_id : null)}</select></div>
            </div>
            ${existing ? `<div class="field" style="margin-top:8px;"><label><input type="checkbox" name="is_active" ${existing.is_active ? 'checked' : ''}> الصندوق نشط</label></div>` : ''}
            <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
              <button type="button" class="btn trs-m-close">إلغاء</button>
              <button type="submit" class="btn btn-primary">حفظ الصندوق</button>
            </div>
          </form>`, async (form, close) => {
          const fd = new FormData(form);
          const payload = {
            box_code: String(fd.get('box_code') || '').trim() || null,
            box_name: String(fd.get('box_name') || '').trim(),
            branch_id: Number(fd.get('branch_id')),
            currency_id: fd.get('currency_id') ? Number(fd.get('currency_id')) : null,
            is_active: existing ? Boolean(fd.get('is_active')) : true,
          };
          if (existing) {
            await apiFetch(`/api/treasury/cash-boxes/${existing.cash_box_id}`, { method: 'PUT', body: JSON.stringify(payload) });
            toast('تم تحديث بيانات الصندوق.', 'success');
        if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم ترحيل السند المالي ✓');
          } else {
            await apiFetch('/api/treasury/cash-boxes', { method: 'POST', body: JSON.stringify(payload) });
            toast('تم إنشاء الصندوق وربطه آلياً بشجرة الحسابات.', 'success');
          }
          close();
          load();
        });
      };

      const showBankForm = (existing = null) => {
        openModal(existing ? 'تعديل حساب بنكي' : 'إضافة حساب بنكي جديد (يُنشأ له حساب فرعي تلقائياً تحت 1102)', `
          <form>
            <div class="form-grid-2">
              <div class="field"><label>كود البنك (تلقائي إذا تُرك فارغاً)</label><input name="bank_code" class="input mono" value="${escapeHtml(existing ? existing.bank_code : '')}" ${existing ? 'disabled' : ''}></div>
              <div class="field"><label>اسم البنك</label><input name="bank_name" class="input" value="${escapeHtml(existing ? existing.bank_name : '')}" required></div>
              <div class="field"><label>رقم الحساب</label><input name="account_number" class="input mono" value="${escapeHtml(existing ? existing.account_number : '')}"></div>
              <div class="field"><label>رقم الآيبان (IBAN)</label><input name="iban" class="input mono" value="${escapeHtml(existing ? existing.iban : '')}"></div>
              <div class="field"><label>الفرع</label><select name="branch_id" class="select">${brOpts(existing ? existing.branch_id : null)}</select></div>
              <div class="field"><label>العملة</label><select name="currency_id" class="select" ${existing ? 'disabled' : ''}>${curOpts(existing ? existing.currency_id : null)}</select></div>
            </div>
            ${existing ? `<div class="field" style="margin-top:8px;"><label><input type="checkbox" name="is_active" ${existing.is_active ? 'checked' : ''}> الحساب البنكي نشط</label></div>` : ''}
            <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
              <button type="button" class="btn trs-m-close">إلغاء</button>
              <button type="submit" class="btn btn-primary">حفظ الحساب البنكي</button>
            </div>
          </form>`, async (form, close) => {
          const fd = new FormData(form);
          const payload = {
            bank_code: String(fd.get('bank_code') || '').trim() || null,
            bank_name: String(fd.get('bank_name') || '').trim(),
            account_number: String(fd.get('account_number') || '').trim(),
            iban: String(fd.get('iban') || '').trim(),
            branch_id: Number(fd.get('branch_id')),
            currency_id: fd.get('currency_id') ? Number(fd.get('currency_id')) : null,
            is_active: existing ? Boolean(fd.get('is_active')) : true,
          };
          if (existing) {
            await apiFetch(`/api/treasury/bank-accounts/${existing.bank_account_id}`, { method: 'PUT', body: JSON.stringify(payload) });
            toast('تم تحديث بيانات الحساب البنكي.', 'success');
          } else {
            await apiFetch('/api/treasury/bank-accounts', { method: 'POST', body: JSON.stringify(payload) });
            toast('تم إنشاء الحساب البنكي وربطه آلياً بشجرة الحسابات.', 'success');
          }
          close();
          load();
        });
      };

      const addBtn = document.getElementById('trsAddBtn');
      if (addBtn) addBtn.addEventListener('click', () => (tab === 'boxes' ? showBoxForm(null) : showBankForm(null)));
      container.querySelectorAll('.edit-box-btn').forEach((b) => b.addEventListener('click', () => showBoxForm(boxes.find((x) => x.cash_box_id === Number(b.dataset.id)))));
      container.querySelectorAll('.edit-bank-btn').forEach((b) => b.addEventListener('click', () => showBankForm(banks.find((x) => x.bank_account_id === Number(b.dataset.id)))));
    }

    await load();
  }

  // ==========================================================
  // 2. TREASURY VOUCHERS (سندات القبض والصرف)
  // ==========================================================
  async function renderTreasuryVouchers(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let vtype = '';
    let method = '';
    let statusFilter = '';
    let search = '';
    let page = 1;
    let pageSize = window.PagerPro?.getSavedSize('erp_pager_vouchers', 20) || 20;

    async function openCreateVoucherModal(defaultType) {
      const requestId = window.newPostingId();
      const [boxesRes, banksRes, acctsRes, cursRes, ccsRes, brRes] = await Promise.all([
        apiFetch('/api/treasury/cash-boxes'),
        apiFetch('/api/treasury/bank-accounts'),
        apiFetch('/api/accounting/accounts'),
        apiFetch('/api/accounting/currencies'),
        apiFetch('/api/accounting/cost-centers'),
        apiFetch('/api/accounting/branches'),
      ]);
      const boxes = boxesRes.items || [];
      const banks = banksRes.items || [];
      const postingAccounts = (acctsRes.items || []).filter((a) => a.is_posting && a.is_active);
      const currencies = (cursRes.items || []).filter((c) => c.is_active);
      const ccs = (ccsRes.items || []).filter((c) => c.is_active);
      const branches = (brRes.items || []).filter((b) => b.is_active);

      const isReceipt = defaultType === 'RECEIPT';
      const body = `
        <form id="newVoucherForm">
          <div class="form-grid-2">
            <div class="field"><label>تاريخ السند</label><input name="voucher_date" type="date" class="input mono" value="${todayIso()}" required></div>
            <div class="field"><label>طريقة الدفع / التحصيل</label>
              <select name="payment_method" id="vchMethodSel" class="select">
                <option value="CASH">💵 نقدي (صندوق)</option>
                <option value="BANK">🏦 تحويل بنكي</option>
                <option value="CHEQUE">📝 شيك مؤجل (يُسجّل في محفظة الشيكات)</option>
              </select>
            </div>
            <div class="field" id="vchBoxWrap"><label>الصندوق النقدي</label>
              <select name="cash_box_id" class="select">${boxes.map((b) => `<option value="${b.cash_box_id}">${escapeHtml(b.box_code)} — ${escapeHtml(b.box_name)}</option>`).join('')}</select>
            </div>
            <div class="field" id="vchBankWrap" style="display:none;"><label>الحساب البنكي</label>
              <select name="bank_account_id" class="select">${banks.map((b) => `<option value="${b.bank_account_id}">${escapeHtml(b.bank_code)} — ${escapeHtml(b.bank_name)}</option>`).join('')}</select>
            </div>
            <div class="field"><label>الحساب المقابل (${isReceipt ? 'الدائن — مصدر القبض' : 'المدين — جهة الصرف/المصروف'})</label>
              <select name="counter_account_id" class="select" required>
                <option value="">— اختر حساباً طرفياً —</option>
                ${postingAccounts.map((a) => `<option value="${a.account_id}">${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}${a.require_cost_center ? ' *' : ''}</option>`).join('')}
              </select>
            </div>
            <div class="field"><label>مركز التكلفة (اختياري / إلزامي للمصروفات)</label>
              <select name="cost_center_id" class="select">
                <option value="">— بدون —</option>
                ${ccs.map((c) => `<option value="${c.cost_center_id}">${escapeHtml(c.center_code)} — ${escapeHtml(c.center_name)}</option>`).join('')}
              </select>
            </div>
            <div class="field"><label>العملة</label>
              <select name="currency_id" id="vchCurSel" class="select">
                ${currencies.map((c) => `<option value="${c.currency_id}" data-rate="${c.latest_rate ?? c.current_rate ?? 1}" ${c.is_base ? 'selected' : ''}>${escapeHtml(c.currency_code)} — ${escapeHtml(c.currency_name)}</option>`).join('')}
              </select>
            </div>
            <div class="field"><label>سعر الصرف</label><input name="exchange_rate" id="vchRateInp" type="number" step="0.000001" min="0.000001" class="input mono" value="1" required></div>
            <div class="field"><label>المبلغ</label><input name="amount_foreign" id="vchAmtInp" type="text" inputmode="decimal" class="input mono" placeholder="0.00" required></div>
            <div class="field"><label>الفرع</label>
              <select name="branch_id" class="select">${branches.map((b) => `<option value="${b.branch_id}" ${b.is_main ? 'selected' : ''}>${escapeHtml(b.branch_name)}</option>`).join('')}</select>
            </div>
            <div class="field"><label>${isReceipt ? 'استلمنا من (اسم الدافع)' : 'صُرف إلى (المستفيد)'}</label><input name="party_name" class="input" placeholder="الاسم أو الجهة"></div>
            <div class="field"><label>البيان العام</label><input name="description" class="input" placeholder="شرح الغرض من السند..." required></div>
          </div>

          <div id="vchAllocBox" style="display:none;margin-top:12px;padding:12px;border-radius:12px;background:rgba(15,118,110,0.08);border:1px solid rgba(15,118,110,0.28);">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;">
              <strong style="font-size:13px;">🧾 تسوية الفواتير الآجلة المفتوحة (حساب آلي لفروق الصرف المحققة — IAS 21.28)</strong>
              <span id="vchFxPreviewBadge" class="pill pill-transfer" style="font-size:11.5px;">فرق الصرف: 0.00</span>
            </div>
            <div id="vchAllocRows" class="table-wrap" style="max-height:190px;overflow-y:auto;"></div>
          </div>

          <div id="vchTafqeetBox" class="erp-tafqeet-box" style="margin-top:10px;">💬 أدخل المبلغ لعرض التفقيط العربي تلقائياً</div>
          ${window.ErpInputPro ? window.ErpInputPro.kbdBarHtml([{ key: 'Ctrl+Enter', label: 'حفظ وترحيل السند' }, { key: 'Esc', label: 'إغلاق' }]) : ''}
          <div id="vchChequeFields" style="display:none;margin-top:12px;padding:12px;border-radius:12px;background:rgba(245,158,11,0.08);border:1px solid rgba(245,158,11,0.3);">
            <strong style="display:block;margin-bottom:8px;color:#FCD34D;">بيانات الشيك المؤجل (PDC)</strong>
            <div class="form-grid-2">
              <div class="field"><label>رقم الشيك</label><input name="cheque_no" class="input mono" placeholder="مثال: CHQ-904512"></div>
              <div class="field"><label>تاريخ الاستحقاق</label><input name="cheque_due_date" type="date" class="input mono" value="${todayIso()}"></div>
              <div class="field"><label>البنك المسحوب عليه</label><input name="cheque_bank_name" class="input" placeholder="اسم البنك المصدر للشيك"></div>
            </div>
          </div>

          <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px;">
            <button type="button" class="btn trs-m-close">إلغاء</button>
            <button type="submit" class="btn btn-primary">${isReceipt ? 'حفظ وترحيل سند القبض' : 'حفظ وترحيل سند الصرف'}</button>
          </div>
        </form>`;

      const { bd } = openModal(isReceipt ? 'إنشاء سند قبض جديد (ترحيل آلي للأستاذ العام)' : 'إنشاء سند صرف جديد (ترحيل آلي للأستاذ العام)', body, async (form, close) => {
        const fd = new FormData(form);
        const m = String(fd.get('payment_method') || 'CASH');
        const amtVal = window.ErpInputPro.requireFinancialDecimal(form.querySelector('#vchAmtInp'), 4, 0.0001, 'مبلغ السند');
        if (!Number.isFinite(amtVal) || amtVal <= 0) {
          if (window.ErpInputPro) window.ErpInputPro.setFieldError(form.querySelector('#vchAmtInp'), 'يجب إدخال مبلغ أكبر من صفر.');
          throw new Error('يجب إدخال مبلغ أكبر من صفر.');
        }
        if (m === 'CHEQUE') {
          const chqNo = String(fd.get('cheque_no') || '').trim();
          const chqDue = String(fd.get('cheque_due_date') || '').trim();
          if (!chqNo) {
            if (window.ErpInputPro) window.ErpInputPro.setFieldError(form.querySelector('[name="cheque_no"]'), 'رقم الشيك إلزامي عند اختيار الدفع بشيك مؤجل.');
            throw new Error('رقم الشيك إلزامي عند اختيار الدفع بشيك مؤجل.');
          }
          if (!chqDue) {
            if (window.ErpInputPro) window.ErpInputPro.setFieldError(form.querySelector('[name="cheque_due_date"]'), 'تاريخ استحقاق الشيك إلزامي عند اختيار الدفع بشيك مؤجل.');
            throw new Error('تاريخ استحقاق الشيك إلزامي عند اختيار الدفع بشيك مؤجل.');
          }
        }
        const resp = await apiFetch('/api/treasury/vouchers', {
          method: 'POST',
          body: JSON.stringify({
            request_id: requestId,
            party_id: Number(Array.from(form.querySelectorAll('.vch-alloc-inp')).find(inp => Number(inp.value) > 0)?.dataset.party) || null,
            voucher_type: defaultType,
            payment_method: m,
            voucher_date: String(fd.get('voucher_date') || ''),
            branch_id: Number(fd.get('branch_id')),
            cash_box_id: m === 'CASH' ? Number(fd.get('cash_box_id')) : null,
            bank_account_id: m === 'BANK' ? Number(fd.get('bank_account_id')) : null,
            counter_account_id: Number(fd.get('counter_account_id')),
            cost_center_id: fd.get('cost_center_id') ? Number(fd.get('cost_center_id')) : null,
            currency_id: Number(fd.get('currency_id')),
            exchange_rate: fd.get('exchange_rate') ? window.ErpInputPro.requireFinancialDecimal(form.querySelector('[name="exchange_rate"]'), 6, 0.000001, 'سعر الصرف') : 1,
            amount_foreign: amtVal,
            party_name: String(fd.get('party_name') || '').trim(),
            description: String(fd.get('description') || '').trim(),
            cheque_no: String(fd.get('cheque_no') || '').trim(),
            cheque_due_date: String(fd.get('cheque_due_date') || '').trim(),
            cheque_bank_name: String(fd.get('cheque_bank_name') || '').trim(),
            allocations: Array.from(form.querySelectorAll('.vch-alloc-inp'))
              .map((inp) => ({
                invoice_type: inp.dataset.itype,
                invoice_id: Number(inp.dataset.iid),
                allocated_foreign: inp.value.trim() === '' ? 0 : window.ErpInputPro.requireFinancialDecimal(inp, 4, 0, 'مبلغ التسوية'),
              }))
              .filter((a) => Number.isFinite(a.allocated_foreign) && a.allocated_foreign > 0),
          }),
        });
        const fxDiff = Number(resp.voucher?.realized_fx_diff_base || 0);
        const fxMsg = Math.abs(fxDiff) > 0.0001
          ? ` — فرق صرف محقق: ${fxDiff > 0 ? '+' : ''}${fxDiff.toLocaleString('en-US', { maximumFractionDigits: 2 })}`
          : '';
        if (resp.pending_approval || resp.voucher?.status === 'PENDING_APPROVAL') {
          toast(`أُرسل السند ${resp.voucher?.voucher_no || ''} للاعتماد. راجع حالته في قائمة السندات.`, 'info');
        } else if (resp.voucher?.status === 'POSTED' && resp.voucher.journal_id) {
          toast(`تم حفظ وترحيل السند ${resp.voucher.voucher_no} بقيد محاسبي متوازن${fxMsg}.`, 'success');
        } else {
          toast('راجع حالة السند في القائمة قبل إعادة الإرسال.', 'warning');
        }
        close();
        load();
      }, 820);

      const mSel = bd.querySelector('#vchMethodSel');
      const syncMethod = () => {
        const m = mSel.value;
        bd.querySelector('#vchBoxWrap').style.display = m === 'CASH' ? 'block' : 'none';
        bd.querySelector('#vchBankWrap').style.display = m === 'BANK' ? 'block' : 'none';
        bd.querySelector('#vchChequeFields').style.display = m === 'CHEQUE' ? 'block' : 'none';
      };
      mSel.addEventListener('change', syncMethod);
      syncMethod();

      const curSel = bd.querySelector('#vchCurSel');
      const amtInp = bd.querySelector('#vchAmtInp');
      const tafBox = bd.querySelector('#vchTafqeetBox');
      const syncTafqeet = () => {
        if (!tafBox || !window.ErpInputPro) return;
        const opt = curSel.options[curSel.selectedIndex];
        const curLbl = opt ? opt.textContent.split('—').pop().trim() : 'وحدة نقدية';
        const w = window.ErpInputPro.numberToArabicWords(amtInp.value, curLbl);
        tafBox.textContent = w ? `✍️ ${w}` : '💬 أدخل المبلغ لعرض التفقيط العربي تلقائياً';
      };
      const rateInp = bd.querySelector('#vchRateInp');
      const accSel = bd.querySelector('[name="counter_account_id"]');
      const allocBox = bd.querySelector('#vchAllocBox');
      const allocRows = bd.querySelector('#vchAllocRows');
      const fxBadge = bd.querySelector('#vchFxPreviewBadge');
      let openInvCache = [];

      const recalcFxPreview = () => {
        if (!fxBadge || !allocRows) return;
        const setRate = Number(rateInp?.value || 1);
        let totAlloc = 0;
        let totFx = 0;
        allocRows.querySelectorAll('.vch-alloc-inp').forEach((inp) => {
          const af = Number(inp.value || 0);
          if (!Number.isFinite(af) || af <= 0) return;
          const invRate = Number(inp.dataset.irate || 1);
          totAlloc += af;
          const diff = isReceipt ? (af * setRate - af * invRate) : (af * invRate - af * setRate);
          totFx += diff;
        });
        const roundedFx = Math.round(totFx * 100) / 100;
        if (Math.abs(roundedFx) < 0.01) {
          fxBadge.className = 'pill pill-transfer';
          fxBadge.textContent = `مخصص: ${totAlloc.toLocaleString('en-US', { maximumFractionDigits: 2 })} | فرق الصرف: 0.00`;
        } else if (roundedFx > 0) {
          fxBadge.className = 'pill pill-ok';
          fxBadge.textContent = `ربح صرف محقق (4202): +${roundedFx.toLocaleString('en-US', { maximumFractionDigits: 2 })}`;
        } else {
          fxBadge.className = 'pill pill-out';
          fxBadge.textContent = `خسارة صرف محققة (5204): ${roundedFx.toLocaleString('en-US', { maximumFractionDigits: 2 })}`;
        }
      };

      const loadOpenInvoices = async () => {
        if (!allocBox || !allocRows) return;
        const cid = Number(curSel?.value || 0);
        const aid = Number(accSel?.value || 0);
        if (!cid) { allocBox.style.display = 'none'; return; }
        try {
          const q = new URLSearchParams({ voucher_type: defaultType, currency_id: String(cid) });
          if (aid > 0) q.set('counter_account_id', String(aid));
          const res = await apiFetch(`/api/treasury/open-invoices?${q.toString()}`);
          openInvCache = res.items || [];
          if (!openInvCache.length) {
            allocBox.style.display = 'none';
            allocRows.innerHTML = '';
            return;
          }
          allocBox.style.display = 'block';
          allocRows.innerHTML = `
            <table style="font-size:12px;">
              <thead><tr><th>الفاتورة</th><th>الطرف</th><th>سعر الفاتورة</th><th>المتبقي</th><th>مبلغ التسوية</th></tr></thead>
              <tbody>
                ${openInvCache.map((inv) => `
                  <tr>
                    <td class="mono">${escapeHtml(inv.invoice_no)}</td>
                    <td>${escapeHtml(inv.party_name || '—')}</td>
                    <td class="mono">${inv.invoice_rate}</td>
                    <td class="mono">${Number(inv.remaining_foreign).toLocaleString('en-US', { maximumFractionDigits: 4 })} ${escapeHtml(inv.currency_code)}</td>
                    <td style="display:flex;gap:4px;align-items:center;">
                      <input type="number" step="0.0001" min="0" max="${inv.remaining_foreign}" class="input mono vch-alloc-inp"
                        style="width:110px;padding:4px 6px;font-size:12px;"
                        data-party="${inv.party_id}" data-itype="${escapeHtml(inv.invoice_type)}" data-iid="${inv.invoice_id}" data-irate="${inv.invoice_rate}" placeholder="0">
                      <button type="button" class="btn btn-sm vch-fill-rem" data-rem="${inv.remaining_foreign}" title="تعبئة كامل المتبقي">كامل</button>
                    </td>
                  </tr>`).join('')}
              </tbody>
            </table>`;
          allocRows.querySelectorAll('.vch-alloc-inp').forEach((inp) => inp.addEventListener('input', recalcFxPreview));
          allocRows.querySelectorAll('.vch-fill-rem').forEach((b) => b.addEventListener('click', () => {
            const inp = b.parentElement.querySelector('.vch-alloc-inp');
            if (inp) {
              inp.value = b.dataset.rem;
              if (amtInp && (!amtInp.value || Number(amtInp.value) < Number(b.dataset.rem))) {
                amtInp.value = b.dataset.rem;
                syncTafqeet();
              }
              recalcFxPreview();
            }
          }));
          recalcFxPreview();
        } catch (_e) {
          allocBox.style.display = 'none';
        }
      };

      curSel.addEventListener('change', () => {
        const opt = curSel.options[curSel.selectedIndex];
        if (rateInp) rateInp.value = opt ? (opt.getAttribute('data-rate') || '1') : '1';
        syncTafqeet();
        loadOpenInvoices();
      });
      if (accSel) accSel.addEventListener('change', loadOpenInvoices);
      if (rateInp) rateInp.addEventListener('input', recalcFxPreview);
      if (amtInp) amtInp.addEventListener('input', syncTafqeet);
      loadOpenInvoices();
    }

    function openCancelVoucherModal(v) {
      openModal(`إلغاء السند ${escapeHtml(v.voucher_no)} بقيد عكسي`, `
        <form>
          <p style="color:#FDA4AF;margin-top:0;">وفق معايير التدقيق المحاسبي لا يُحذف السند نهائياً، بل يُنشأ له قيد عكسي تلقائي يعيد الأرصدة كما كانت.</p>
          <div class="form-grid-2">
            <div class="field"><label>تاريخ الإلغاء</label><input name="cancel_date" type="date" class="input mono" value="${escapeHtml(v.voucher_date)}" required></div>
            <div class="field"><label>سبب الإلغاء</label><input name="reason" class="input" placeholder="مثال: تكرار سند أو خطأ في المبلغ" required></div>
          </div>
          <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:14px;">
            <button type="button" class="btn trs-m-close">تراجع</button>
            <button type="submit" class="btn btn-danger">تأكيد الإلغاء بالقيد العكسي</button>
          </div>
        </form>`, async (form, close) => {
        const fd = new FormData(form);
        await apiFetch(`/api/treasury/vouchers/${v.voucher_id}/cancel`, {
          method: 'POST',
          body: JSON.stringify({
            cancel_date: String(fd.get('cancel_date') || ''),
            reason: String(fd.get('reason') || '').trim(),
          }),
        });
        toast(`تم إلغاء السند ${v.voucher_no} بقيد عكسي بنجاح.`, 'success');
        close();
        load();
      }, 560);
    }

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'vchSearch');
      const qs = new URLSearchParams({
        voucher_type: vtype, payment_method: method, status_filter: statusFilter, search, page: String(page), page_size: String(pageSize),
      });
      const data = await apiFetch(`/api/treasury/vouchers?${qs.toString()}`);
      const rows = data.items || [];
      if (currentSearch && !currentSearch()) return;
      const _snap = window.captureInputFocus ? window.captureInputFocus() : null;

      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar">
            <div class="toolbar-group" style="flex-wrap:wrap;">
              <input id="vchSearch" class="input" style="width:200px;" placeholder="بحث برقم السند أو البيان أو الطرف..." value="${escapeHtml(search)}">
              <select id="vchTypeFlt" class="select" style="width:130px;">
                <option value="">كل السندات</option>
                <option value="RECEIPT" ${vtype === 'RECEIPT' ? 'selected' : ''}>سندات قبض</option>
                <option value="PAYMENT" ${vtype === 'PAYMENT' ? 'selected' : ''}>سندات صرف</option>
              </select>
              <select id="vchMethodFlt" class="select" style="width:130px;">
                <option value="">كل الطرق</option>
                <option value="CASH" ${method === 'CASH' ? 'selected' : ''}>نقدي</option>
                <option value="BANK" ${method === 'BANK' ? 'selected' : ''}>بنكي</option>
                <option value="CHEQUE" ${method === 'CHEQUE' ? 'selected' : ''}>شيك مؤجل</option>
              </select>
              <select id="vchStFlt" class="select" style="width:125px;">
                <option value="">كل الحالات</option>
                <option value="POSTED" ${statusFilter === 'POSTED' ? 'selected' : ''}>مرحّل</option>
                <option value="CANCELLED" ${statusFilter === 'CANCELLED' ? 'selected' : ''}>ملغى</option>
              </select>
            </div>
            <div class="toolbar-group">
              ${item.can_add ? '<button id="addRvBtn" type="button" class="btn btn-primary">+ سند قبض</button><button id="addPvBtn" type="button" class="btn btn-danger">+ سند صرف</button>' : ''}
            </div>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>رقم السند</th><th>النوع</th><th>الطريقة</th><th>التاريخ</th><th>الطرف</th><th>الحساب المقابل</th><th>المبلغ (أساسي)</th><th>الحالة</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((r) => `
                  <tr>
                    <td class="mono" style="font-weight:700;">${escapeHtml(r.voucher_no)}</td>
                    <td><span class="pill ${r.voucher_type === 'RECEIPT' ? 'pill-in' : 'pill-out'}">${escapeHtml(r.voucher_type_ar)}</span></td>
                    <td>${escapeHtml(r.payment_method_ar)}</td>
                    <td class="mono">${escapeHtml(r.voucher_date)}</td>
                    <td>${escapeHtml(r.party_name || '—')}</td>
                    <td>${escapeHtml(r.counter_account_code)} — ${escapeHtml(r.counter_account_name)}</td>
                    <td class="mono" style="font-weight:700;">${fmtNum(r.amount_base)}</td>
                    <td><span class="pill ${r.status === 'POSTED' ? 'pill-ok' : 'pill-out'}">${escapeHtml(r.status_ar)}</span></td>
                    <td class="action-btns">
                      ${item.can_print ? `<button type="button" class="btn btn-sm vch-print-btn" data-id="${r.voucher_id}" title="طباعة سند A4 بـ QR وتفقيط">🖨️ A4</button>` : ''}
                      ${(item.can_delete && r.status === 'POSTED') ? `<button type="button" class="btn btn-sm btn-danger vch-cancel-btn" data-id="${r.voucher_id}">↩️ إلغاء</button>` : ''}
                    </td>
                  </tr>`).join('') || '<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:24px;">لا توجد سندات قبض أو صرف مسجلة بعد.</td></tr>'}
              </tbody>
            </table>
          </div>
          <div id="vchPagerMount" style="margin-top:12px;"></div>
        </div>`;

      const sEl = document.getElementById('vchSearch');
      const runS = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; page = 1; load(); }, 280) : ((v) => { search = v; page = 1; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(sEl, runS) : sEl.addEventListener('input', (e) => runS(e.target.value));
      document.getElementById('vchTypeFlt').addEventListener('change', (e) => { vtype = e.target.value; page = 1; load(); });
      document.getElementById('vchMethodFlt').addEventListener('change', (e) => { method = e.target.value; page = 1; load(); });
      document.getElementById('vchStFlt').addEventListener('change', (e) => { statusFilter = e.target.value; page = 1; load(); });
      if (_snap && window.restoreInputFocus) window.restoreInputFocus(_snap);

      if (window.PagerPro) {
        window.PagerPro.render(document.getElementById('vchPagerMount'), {
          page: data.page || 1, pageSize, totalPages: data.total_pages || 1, totalCount: data.total_count || 0,
          storageKey: 'erp_pager_vouchers',
          onChange: (p, size) => { page = p; pageSize = size; load(); },
        });
      }

      const rvBtn = document.getElementById('addRvBtn');
      const pvBtn = document.getElementById('addPvBtn');
      if (rvBtn) rvBtn.addEventListener('click', () => openCreateVoucherModal('RECEIPT'));
      if (pvBtn) pvBtn.addEventListener('click', () => openCreateVoucherModal('PAYMENT'));
      container.querySelectorAll('.vch-print-btn').forEach((b) => {
        b.addEventListener('click', () => {
          const v = rows.find((x) => x.voucher_id === Number(b.dataset.id));
          if (v && window.ErpPrintPro) window.ErpPrintPro.printVoucher(v);
        });
      });
      container.querySelectorAll('.vch-cancel-btn').forEach((b) => {
        b.addEventListener('click', () => openCancelVoucherModal(rows.find((x) => x.voucher_id === Number(b.dataset.id))));
      });
    }

    await load();
  }

  // ==========================================================
  // 3. CHEQUES REGISTER (محفظة الشيكات المؤجلة)
  // ==========================================================
  async function renderChequesRegister(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let ctype = '';
    let statusFilter = '';
    let search = '';

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'chqSearch');
      const qs = new URLSearchParams({ cheque_type: ctype, status_filter: statusFilter, search });
      const [chqRes, banksRes] = await Promise.all([
        apiFetch(`/api/treasury/cheques?${qs.toString()}`),
        apiFetch('/api/treasury/bank-accounts'),
      ]);
      const rows = chqRes.items || [];
      const banks = banksRes.items || [];
      if (currentSearch && !currentSearch()) return;
      const _snap = window.captureInputFocus ? window.captureInputFocus() : null;

      const bankOpts = banks.map((b) => `<option value="${b.bank_account_id}">${escapeHtml(b.bank_code)} — ${escapeHtml(b.bank_name)}</option>`).join('');

      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar">
            <div class="toolbar-group" style="flex-wrap:wrap;">
              <input id="chqSearch" class="input" style="width:210px;" placeholder="بحث برقم الشيك أو الطرف أو البنك..." value="${escapeHtml(search)}">
              <select id="chqTypeFlt" class="select" style="width:155px;">
                <option value="">كل الشيكات (${rows.length})</option>
                <option value="INCOMING" ${ctype === 'INCOMING' ? 'selected' : ''}>واردة (برسم التحصيل)</option>
                <option value="OUTGOING" ${ctype === 'OUTGOING' ? 'selected' : ''}>صادرة (تحت السداد)</option>
              </select>
              <select id="chqStFlt" class="select" style="width:150px;">
                <option value="">كل الحالات</option>
                <option value="PENDING" ${statusFilter === 'PENDING' ? 'selected' : ''}>معلق / تحت التحصيل</option>
                <option value="CLEARED" ${statusFilter === 'CLEARED' ? 'selected' : ''}>محصّل / مصروف</option>
                <option value="BOUNCED" ${statusFilter === 'BOUNCED' ? 'selected' : ''}>مرتجع (مرفوض)</option>
                <option value="CANCELLED" ${statusFilter === 'CANCELLED' ? 'selected' : ''}>ملغى</option>
              </select>
            </div>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>رقم الشيك</th><th>النوع</th><th>البنك</th><th>الطرف</th><th>تاريخ الاستحقاق</th><th>المبلغ (أساسي)</th><th>الحالة</th><th>ملاحظات</th><th>إجراءات</th></tr></thead>
              <tbody>
                ${rows.map((c) => `
                  <tr>
                    <td class="mono" style="font-weight:700;">${escapeHtml(c.cheque_no)}</td>
                    <td><span class="pill ${c.cheque_type === 'INCOMING' ? 'pill-in' : 'pill-out'}">${escapeHtml(c.cheque_type_ar)}</span></td>
                    <td>${escapeHtml(c.bank_name || c.target_bank_name || '—')}</td>
                    <td>${escapeHtml(c.party_name || '—')}</td>
                    <td class="mono">${escapeHtml(c.due_date)}</td>
                    <td class="mono" style="font-weight:700;">${fmtNum(c.amount_base)}</td>
                    <td>${chequePill(c.status, escapeHtml(c.status_ar))}</td>
                    <td>${escapeHtml(c.status_notes || '—')}</td>
                    <td class="action-btns">
                      ${(item.can_edit && c.status === 'PENDING') ? `
                        <button type="button" class="btn btn-sm btn-primary chq-clear-btn" data-id="${c.cheque_id}">✅ تحصيل</button>
                        <button type="button" class="btn btn-sm btn-danger chq-bounce-btn" data-id="${c.cheque_id}">⛔ ارتجاع</button>
                      ` : '—'}
                    </td>
                  </tr>`).join('') || '<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:24px;">لا توجد شيكات مسجلة — أنشئ سند قبض أو صرف بطريقة الدفع (شيك مؤجل) ليظهر هنا تلقائياً.</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>`;

      const sEl = document.getElementById('chqSearch');
      const runS = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; load(); }, 280) : ((v) => { search = v; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(sEl, runS) : sEl.addEventListener('input', (e) => runS(e.target.value));
      document.getElementById('chqTypeFlt').addEventListener('change', (e) => { ctype = e.target.value; load(); });
      document.getElementById('chqStFlt').addEventListener('change', (e) => { statusFilter = e.target.value; load(); });
      if (_snap && window.restoreInputFocus) window.restoreInputFocus(_snap);

      container.querySelectorAll('.chq-clear-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          const chq = rows.find((x) => x.cheque_id === Number(btn.dataset.id));
          openModal(`تحصيل / صرف الشيك رقم ${escapeHtml(chq.cheque_no)}`, `
            <form>
              <div class="form-grid-2">
                <div class="field"><label>الحساب البنكي للتحصيل / الخصم</label><select name="bank_account_id" class="select" required>${bankOpts}</select></div>
                <div class="field"><label>تاريخ التحصيل الفعلي</label><input name="clear_date" type="date" class="input mono" value="${todayIso()}" required></div>
              </div>
              <div class="field" style="margin-top:8px;"><label>ملاحظات (اختياري)</label><input name="notes" class="input" placeholder="رقم إشعار البنك..."></div>
              <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:14px;">
                <button type="button" class="btn trs-m-close">إلغاء</button>
                <button type="submit" class="btn btn-primary">تأكيد التحصيل وترحيل القيد</button>
              </div>
            </form>`, async (form, close) => {
            const fd = new FormData(form);
            await apiFetch(`/api/treasury/cheques/${chq.cheque_id}/clear`, {
              method: 'POST',
              body: JSON.stringify({
                bank_account_id: Number(fd.get('bank_account_id')),
                clear_date: String(fd.get('clear_date') || ''),
                notes: String(fd.get('notes') || '').trim(),
              }),
            });
            toast(`تم تحصيل الشيك ${chq.cheque_no} وترحيل القيد البنكي.`, 'success');
            close();
            load();
          }, 560);
        });
      });

      container.querySelectorAll('.chq-bounce-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          const chq = rows.find((x) => x.cheque_id === Number(btn.dataset.id));
          openModal(`إثبات ارتجاع الشيك رقم ${escapeHtml(chq.cheque_no)}`, `
            <form>
              <div class="form-grid-2">
                <div class="field"><label>تاريخ الارتجاع</label><input name="bounce_date" type="date" class="input mono" value="${todayIso()}" required></div>
                <div class="field"><label>سبب الارتجاع (إلزامي)</label><input name="reason" class="input" placeholder="مثال: عدم كفاية الرصيد" required></div>
              </div>
              <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:14px;">
                <button type="button" class="btn trs-m-close">إلغاء</button>
                <button type="submit" class="btn btn-danger">تأكيد الارتجاع وعكس القيد</button>
              </div>
            </form>`, async (form, close) => {
            const fd = new FormData(form);
            await apiFetch(`/api/treasury/cheques/${chq.cheque_id}/bounce`, {
              method: 'POST',
              body: JSON.stringify({
                bounce_date: String(fd.get('bounce_date') || ''),
                reason: String(fd.get('reason') || '').trim(),
              }),
            });
            toast(`تم إثبات ارتجاع الشيك ${chq.cheque_no} وإعادة القيد على الحساب المقابل.`, 'success');
            close();
            load();
          }, 560);
        });
      });
    }

    await load();
  }

  const HANDLERS = {
    TreasurySetup: renderTreasurySetup,
    TreasuryVouchers: renderTreasuryVouchers,
    ChequesRegister: renderChequesRegister,
  };

  window.TreasuryUI = {
    canHandle(screenName) {
      return Boolean(HANDLERS[screenName]);
    },
    async render(item, container, ctx) {
      const fn = HANDLERS[item.screen_name];
      if (fn) await fn(item, container, ctx);
    },
  };
})();
