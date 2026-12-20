/**
 * ERP Phase 2 — Sovereign Luminous Glass General Ledger & Account Ledger UI (v13.1)
 * Screens: GeneralJournal, AccountLedger
 * Zero native dialogs, full RTL, RBAC-gated, live Double-Entry Balance Meter, BulkImportPro integrated.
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
    const n = Number(v || 0);
    return n.toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  }

  function todayIso() {
    const d = new Date();
    const mm = String(d.getMonth() + 1).padStart(2, '0');
    const dd = String(d.getDate()).padStart(2, '0');
    return `${d.getFullYear()}-${mm}-${dd}`;
  }

  function yearStartIso() {
    return `${new Date().getFullYear()}-01-01`;
  }

  function openModal(title, bodyHtml, onSubmit, widthPx = 760) {
    return window.GlassModalPro.open({ title, bodyHtml, onSubmit, widthPx, errorFallback: 'تعذّر تنفيذ العملية.' });
  }

  async function downloadExcelFile(url, fallbackName) {
    const res = await fetch(url, { credentials: 'same-origin' });
    if (!res.ok) {
      let detail = 'تعذّر تصدير ملف Excel.';
      try {
        const j = await res.json();
        if (j && j.detail) detail = j.detail;
      } catch (_) {}
      throw new Error(detail);
    }
    const blob = await res.blob();
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = objUrl;
    a.download = fallbackName || 'account_ledger.xlsx';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      URL.revokeObjectURL(objUrl);
      a.remove();
    }, 1000);
  }

  function statusPill(st, stAr) {
    const cls = st === 'POSTED' ? 'pill-ok' : (st === 'REVERSED' ? 'pill-out' : 'pill-phase');
    return `<span class="pill ${cls}">${stAr || st}</span>`;
  }

  // ==========================================================
  // SHARED: VIEW JOURNAL DETAIL & REVERSAL MODAL
  // ==========================================================
  async function openJournalDetailModal(journalId, canReverse, ctx, onChanged) {
    const { apiFetch, escapeHtml } = ctx;
    const j = await apiFetch(`/api/gl/journals/${journalId}`);
    const linesHtml = (j.lines || []).map((ln) => `
      <tr>
        <td class="mono">${ln.line_no}</td>
        <td class="mono">${escapeHtml(ln.account_code)}</td>
        <td>${escapeHtml(ln.account_name)}</td>
        <td>${escapeHtml(ln.cost_center_name || '—')}</td>
        <td class="mono">${escapeHtml(ln.currency_code)} (${Number(ln.exchange_rate || 1).toFixed(4)})</td>
        <td class="mono">${fmtNum(ln.debit_base)}</td>
        <td class="mono">${fmtNum(ln.credit_base)}</td>
        <td>${escapeHtml(ln.line_notes || '—')}</td>
      </tr>`).join('');

    const body = `
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:14px;padding:12px;border-radius:12px;background:rgba(45,212,191,0.06);border:1px solid rgba(45,212,191,0.2);">
        <div><small style="color:var(--muted);">رقم القيد</small><div class="mono" style="font-weight:700;">${escapeHtml(j.journal_no)}</div></div>
        <div><small style="color:var(--muted);">التاريخ</small><div class="mono">${escapeHtml(j.journal_date)}</div></div>
        <div><small style="color:var(--muted);">الفرع</small><div>${escapeHtml(j.branch_name || '—')}</div></div>
        <div><small style="color:var(--muted);">المصدر</small><div class="mono">${escapeHtml(j.source_module || 'MANUAL')}</div></div>
        <div><small style="color:var(--muted);">الحالة</small><div>${statusPill(j.status, escapeHtml(j.status_ar))}</div></div>
      </div>
      <div class="erp-callout">
        <small style="color:var(--muted);">البيان العام:</small>
        <div style="margin-top:4px;font-weight:600;">${escapeHtml(j.description)}</div>
      </div>
      <div class="table-wrap" style="margin-bottom:14px;">
        <table>
          <thead>
            <tr>
              <th>#</th><th>كود الحساب</th><th>اسم الحساب</th><th>مركز التكلفة</th><th>العملة (السعر)</th><th>مدين (أساسي)</th><th>دائن (أساسي)</th><th>ملاحظة السطر</th>
            </tr>
          </thead>
          <tbody>${linesHtml}</tbody>
          <tfoot>
            <tr style="font-weight:800;background:rgba(45,212,191,0.08);">
              <td colspan="5" style="text-align:left;">الإجمالي المتوازن بالعملة الأساسية</td>
              <td class="mono">${fmtNum(j.total_debit_base)}</td>
              <td class="mono">${fmtNum(j.total_credit_base)}</td>
              <td></td>
            </tr>
          </tfoot>
        </table>
      </div>
      <div id="glReverseBox" style="display:none;margin-top:12px;padding:14px;border-radius:12px;background:rgba(244,63,94,0.08);border:1px solid rgba(244,63,94,0.35);">
        <h4 style="margin:0 0 10px 0;color:#FDA4AF;">إنشاء قيد عكسي (تعديل غير قابل للمسح وفق معيار التدقيق)</h4>
        <form id="glReverseForm">
          <div class="form-grid-2">
            <div class="field"><label>تاريخ القيد العكسي</label><input name="reverse_date" type="date" class="input mono" value="${escapeHtml(j.journal_date)}" required></div>
            <div class="field"><label>سبب العكس (إلزامي للتدقيق)</label><input name="reason" class="input" placeholder="مثال: تصحيح توجيه حساب أو تكرار إدخال" required></div>
          </div>
          <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:10px;">
            <button type="button" id="glCancelRevBtn" class="btn btn-sm">إلغاء</button>
            <button type="submit" class="btn btn-sm btn-danger">تأكيد وترحيل القيد العكسي</button>
          </div>
        </form>
      </div>
      <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px;">
        ${j.can_print === true ? '<button type="button" id="glPrintJvBtn" class="btn btn-primary">🖨️ طباعة A4 (QR)</button>' : ''}
        ${(canReverse && j.status === 'POSTED') ? '<button type="button" id="glShowRevBtn" class="btn btn-danger">↩️ عكس القيد (قيد عكسي)</button>' : ''}
        <button type="button" class="btn gl-m-close">إغلاق</button>
      </div>`;

    const { bd, close } = openModal(`تفاصيل قيد اليومية — ${escapeHtml(j.journal_no)}`, body, null, 920);
    const prJvBtn = bd.querySelector('#glPrintJvBtn');
    if (prJvBtn) prJvBtn.addEventListener('click', () => { if (window.ErpPrintPro) window.ErpPrintPro.printJournal(j); });
    const showRevBtn = bd.querySelector('#glShowRevBtn');
    const revBox = bd.querySelector('#glReverseBox');
    const cancelRevBtn = bd.querySelector('#glCancelRevBtn');
    const revForm = bd.querySelector('#glReverseForm');

    if (showRevBtn && revBox) {
      showRevBtn.addEventListener('click', () => {
        revBox.style.display = 'block';
        showRevBtn.style.display = 'none';
      });
    }
    if (cancelRevBtn && revBox && showRevBtn) {
      cancelRevBtn.addEventListener('click', () => {
        revBox.style.display = 'none';
        showRevBtn.style.display = 'inline-flex';
      });
    }
    if (revForm) {
      revForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
          const fd = new FormData(revForm);
          const resp = await apiFetch(`/api/gl/journals/${journalId}/reverse`, {
            method: 'POST',
            body: JSON.stringify({
              reverse_date: String(fd.get('reverse_date') || '').trim(),
              reason: String(fd.get('reason') || '').trim(),
            }),
          });
          toast(`تم عكس القيد بنجاح برقم ${resp.reversal ? resp.reversal.journal_no : ''}.`, 'success');
        if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم الحفظ والترحيل المحاسبي ✓');
          close();
          if (onChanged) onChanged();
        } catch (err) {
          toast(arErr(err, 'تعذّر عكس القيد.'), 'error');
        }
      });
    }
  }

  // ==========================================================
  // 1. GENERAL JOURNAL (قيود اليومية العامة)
  // ==========================================================
  async function renderGeneralJournal(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeSubTab = 'journals';
    let dateFrom = '';
    let dateTo = '';
    let statusFilter = '';
    let search = '';
    let page = 1;
    let pageSize = window.PagerPro?.getSavedSize('erp_pager_gl', 20) || 20;
    const FREQ_AR = { MONTHLY: 'شهري', QUARTERLY: 'ربع سنوي', YEARLY: 'سنوي', ON_DEMAND: 'عند الطلب' };

    async function openCreateJournalModal() {
      const requestId = window.newPostingId();
      const [acctsRes, cursRes, ccsRes, brRes] = await Promise.all([
        apiFetch('/api/accounting/accounts'),
        apiFetch('/api/accounting/currencies'),
        apiFetch('/api/accounting/cost-centers'),
        apiFetch('/api/accounting/branches'),
      ]);
      const postingAccounts = (acctsRes.items || []).filter((a) => a.is_posting && a.is_active);
      const currencies = (cursRes.items || []).filter((c) => c.is_active);
      const baseCur = currencies.find((c) => c.is_base) || currencies[0] || { currency_id: 1, currency_code: 'BASE', current_rate: 1 };
      const costCenters = (ccsRes.items || []).filter((c) => c.is_active);
      const branches = (brRes.items || []).filter((b) => b.is_active);

      const acctOpts = ['<option value="">— اختر حساباً طرفياً —</option>'].concat(
        postingAccounts.map((a) => `<option value="${a.account_id}" data-reqcc="${a.require_cost_center ? '1' : '0'}">${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}${a.require_cost_center ? ' *' : ''}</option>`)
      ).join('');
      const ccOpts = ['<option value="">— بدون —</option>'].concat(
        costCenters.map((c) => `<option value="${c.cost_center_id}">${escapeHtml(c.center_code)} — ${escapeHtml(c.center_name)}</option>`)
      ).join('');
      const curOpts = currencies.map((c) =>
        `<option value="${c.currency_id}" data-rate="${c.current_rate || 1}" data-base="${c.is_base ? '1' : '0'}" ${c.is_base ? 'selected' : ''}>${escapeHtml(c.currency_code)}</option>`
      ).join('');
      const brOpts = branches.map((b) =>
        `<option value="${b.branch_id}" ${b.is_main ? 'selected' : ''}>${escapeHtml(b.branch_code)} — ${escapeHtml(b.branch_name)}</option>`
      ).join('');

      const kbdHint = window.ErpInputPro ? window.ErpInputPro.kbdBarHtml([
        { key: 'Alt+N', label: 'إضافة سطر جديد' },
        { key: 'F2', label: 'اختيار الحساب' },
        { key: 'Ctrl+Enter', label: 'حفظ وترحيل القيد' },
      ]) : '';
      const body = `
        <form id="newJournalForm">
          ${kbdHint}
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-bottom:12px;">
            <div class="field"><label>تاريخ القيد</label><input name="journal_date" type="date" class="input mono" value="${todayIso()}" required></div>
            <div class="field"><label>الفرع</label><select name="branch_id" class="select">${brOpts}</select></div>
            <div class="field"><label>حالة الترحيل</label>
              <select name="status" class="select">
                <option value="POSTED" selected>مرحّل فوراً (POSTED)</option>
                <option value="DRAFT">مسودة (DRAFT)</option>
              </select>
            </div>
          </div>
          <div class="field" style="margin-bottom:12px;">
            <label>البيان العام للقيد</label>
            <input name="description" class="input" placeholder="مثال: إثبات مصروف كهرباء شهر يناير أو قيد افتتاحي" required>
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:8px;">
            <strong style="font-size:13.5px;">أسطر القيد المزدوج (مدين = دائن بالعملة الأساسية: ${escapeHtml(baseCur.currency_code)})</strong>
            <button type="button" id="glAddLineBtn" class="btn btn-sm">+ إضافة سطر</button>
          </div>
          <div class="table-wrap" style="margin-bottom:12px;">
            <table>
              <thead>
                <tr>
                  <th style="min-width:190px;">الحساب الطرفي</th>
                  <th style="min-width:130px;">مركز التكلفة</th>
                  <th style="min-width:85px;">العملة</th>
                  <th style="min-width:80px;">السعر</th>
                  <th style="min-width:95px;">مدين</th>
                  <th style="min-width:95px;">دائن</th>
                  <th style="min-width:130px;">ملاحظة</th>
                  <th></th>
                </tr>
              </thead>
              <tbody id="glLinesTbody"></tbody>
            </table>
          </div>
          <div id="glBalanceBar" style="display:flex;flex-wrap:wrap;gap:14px;align-items:center;justify-content:space-between;padding:12px 14px;border-radius:12px;background:rgba(45,212,191,0.08);border:1px solid rgba(45,212,191,0.28);margin-bottom:14px;">
            <div>إجمالي المدين: <strong id="glTotDr" class="mono">0.00</strong></div>
            <div>إجمالي الدائن: <strong id="glTotCr" class="mono">0.00</strong></div>
            <div>الفرق: <strong id="glTotDiff" class="mono">0.00</strong></div>
            <span id="glBalPill" class="pill pill-phase">بانتظار الإدخال</span>
          </div>
          <div style="display:flex;gap:10px;justify-content:flex-end;">
            <button type="button" class="btn gl-m-close">إلغاء</button>
            <button type="submit" id="glSubmitBtn" class="btn btn-primary">حفظ وترحيل القيد</button>
          </div>
        </form>`;

      const scaled = (n, p) => { const [a,b=''] = String(n).split('.'); return BigInt(a + b.padEnd(p,'0')); };
      const baseAmount = (amount, rate) => (scaled(amount,4) * scaled(rate,6) + 500000n) / 1000000n;
      const { bd } = openModal('إنشاء قيد يومية جديد (قيد مزدوج)', body, async (form, close) => {
        const fd = new FormData(form);
        const rows = Array.from(form.querySelectorAll('#glLinesTbody tr'));
        const lines = [];
        let totDrBase = 0n;
        let totCrBase = 0n;
        for (let idx = 0; idx < rows.length; idx += 1) {
          const tr = rows[idx];
          const accSel = tr.querySelector('.gl-ln-acc');
          const ccSel = tr.querySelector('.gl-ln-cc');
          const aid = Number(accSel.value || 0);
          const ccVal = ccSel.value;
          const cid = Number(tr.querySelector('.gl-ln-cur').value || baseCur.currency_id);
          const rateInput = tr.querySelector('.gl-ln-rate');
          const drInput = tr.querySelector('.gl-ln-dr');
          const crInput = tr.querySelector('.gl-ln-cr');
          const rate = rateInput.value.trim() === '' ? 1 : window.ErpInputPro.requireFinancialDecimal(rateInput, 6, 0.000001, 'سعر الصرف');
          const dr = drInput.value.trim() === '' ? 0 : window.ErpInputPro.requireFinancialDecimal(drInput, 4, 0, 'المدين');
          const cr = crInput.value.trim() === '' ? 0 : window.ErpInputPro.requireFinancialDecimal(crInput, 4, 0, 'الدائن');
          const notes = tr.querySelector('.gl-ln-notes').value.trim();
          if (!aid && dr === 0 && cr === 0) continue;
          if (!aid) {
            if (window.ErpInputPro) window.ErpInputPro.setFieldError(accSel, `يرجى اختيار الحساب للسطر (${idx + 1}).`);
            throw new Error(`يرجى اختيار الحساب للسطر (${idx + 1}).`);
          }
          const selOpt = accSel.options[accSel.selectedIndex];
          if (selOpt && selOpt.getAttribute('data-reqcc') === '1' && !ccVal) {
            const msg = `يرجى تحديد مركز التكلفة للسطر (${idx + 1}) لأن الحساب يتطلب مركز تكلفة.`;
            if (window.ErpInputPro) window.ErpInputPro.setFieldError(ccSel, msg);
            throw new Error(msg);
          }
          const effectiveRate = cid === baseCur.currency_id ? 1 : rate;
          totDrBase += baseAmount(dr,effectiveRate);
          totCrBase += baseAmount(cr,effectiveRate);
          lines.push({
            account_id: aid,
            cost_center_id: ccVal ? Number(ccVal) : null,
            currency_id: cid,
            exchange_rate: rate,
            debit_foreign: dr,
            credit_foreign: cr,
            line_notes: notes,
          });
        }
        if (lines.length < 2) {
          throw new Error('يجب إدخال سطرين على الأقل (طرف مدين وطرف دائن).');
        }
        if (totDrBase !== totCrBase) {
          const diff = totDrBase > totCrBase ? totDrBase - totCrBase : totCrBase - totDrBase;
          const text = diff.toString().padStart(5,'0');
          throw new Error(`لا يمكن ترحيل قيد غير متوازن — الفرق الحالي (${text.slice(0,-4)}.${text.slice(-4)}).`);
        }
        const resp = await apiFetch('/api/gl/journals', {
          method: 'POST',
          body: JSON.stringify({
            request_id: requestId,
            journal_date: String(fd.get('journal_date') || '').trim(),
            branch_id: fd.get('branch_id') ? Number(fd.get('branch_id')) : null,
            status: String(fd.get('status') || 'POSTED'),
            description: String(fd.get('description') || '').trim(),
            lines,
          }),
        });
        if (resp.pending_approval) {
          toast(`حُفظ القيد ${resp.journal.journal_no} كمسودة وأُرسل للاعتماد.`, 'info');
        } else {
          toast(`تم حفظ القيد ${resp.journal ? resp.journal.journal_no : ''} بنجاح.`, 'success');
        }
        close();
        load();
      }, 980);

      const tbody = bd.querySelector('#glLinesTbody');
      const recalc = () => {
        let dr = 0n, cr = 0n, valid = true;
        const read = (input, scale) => {
          if (input.validity.badInput) return null;
          return input.value === '' ? (scale === 4 ? 0 : 1)
            : window.ErpInputPro.parseFinancialDecimal(input.value, scale, scale === 4 ? 0 : 0.000001);
        };
        tbody.querySelectorAll('tr').forEach((tr) => {
          const rate = read(tr.querySelector('.gl-ln-rate'), 6);
          const debit = read(tr.querySelector('.gl-ln-dr'), 4);
          const credit = read(tr.querySelector('.gl-ln-cr'), 4);
          if (rate === null || debit === null || credit === null) { valid = false; return; }
          const cid = Number(tr.querySelector('.gl-ln-cur').value || baseCur.currency_id);
          const effective = cid === baseCur.currency_id ? 1 : rate;
          dr += baseAmount(debit, effective);
          cr += baseAmount(credit, effective);
        });
        const diff = dr >= cr ? dr - cr : cr - dr;
        const display = (amount) => {
          if (!valid) return '—';
          const digits = amount.toString().padStart(5, '0');
          return BigInt(digits.slice(0, -4)).toLocaleString('en-US') + '.' + digits.slice(-4);
        };
        bd.querySelector('#glTotDr').textContent = display(dr);
        bd.querySelector('#glTotCr').textContent = display(cr);
        bd.querySelector('#glTotDiff').textContent = display(diff);
        const pill = bd.querySelector('#glBalPill');
        if (!valid) {
          pill.className = 'pill pill-out';
          pill.textContent = 'تحقق من المبالغ وسعر الصرف';
        } else if (dr > 0n && diff === 0n) {
          pill.className = 'pill pill-ok';
          pill.textContent = 'متوازن ✓';
        } else if (dr === 0n && cr === 0n) {
          pill.className = 'pill pill-phase';
          pill.textContent = 'بانتظار الإدخال';
        } else {
          pill.className = 'pill pill-out';
          pill.textContent = `غير متوازن (فرق ${display(diff)})`;
        }
      };

      const addLineRow = () => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
          <td><select class="select gl-ln-acc" style="min-width:185px;">${acctOpts}</select></td>
          <td><select class="select gl-ln-cc" style="min-width:125px;">${ccOpts}</select></td>
          <td><select class="select gl-ln-cur" style="min-width:80px;">${curOpts}</select></td>
          <td><input type="number" step="0.000001" min="0.000001" class="input mono gl-ln-rate" value="1" style="width:82px;"></td>
          <td><input type="number" step="0.0001" min="0" class="input mono gl-ln-dr" value="0" style="width:95px;"></td>
          <td><input type="number" step="0.0001" min="0" class="input mono gl-ln-cr" value="0" style="width:95px;"></td>
          <td><input type="text" class="input gl-ln-notes" placeholder="بيان السطر..." style="min-width:120px;"></td>
          <td><button type="button" class="btn btn-sm btn-danger gl-rm-ln" title="حذف السطر">✕</button></td>`;
        const accSel = tr.querySelector('.gl-ln-acc');
        const ccSel = tr.querySelector('.gl-ln-cc');
        const syncCcWarn = () => {
          const opt = accSel.options[accSel.selectedIndex];
          const req = opt && opt.getAttribute('data-reqcc') === '1';
          if (window.ErpInputPro) {
            if (req && !ccSel.value) window.ErpInputPro.setFieldWarn(ccSel, 'هذا الحساب يتطلب تحديد مركز تكلفة');
            else window.ErpInputPro.clearFieldWarn(ccSel);
          }
        };
        accSel.addEventListener('change', syncCcWarn);
        ccSel.addEventListener('change', syncCcWarn);
        const curSel = tr.querySelector('.gl-ln-cur');
        const rateInp = tr.querySelector('.gl-ln-rate');
        const drInp = tr.querySelector('.gl-ln-dr');
        const crInp = tr.querySelector('.gl-ln-cr');
        curSel.addEventListener('change', () => {
          const opt = curSel.options[curSel.selectedIndex];
          rateInp.value = opt ? (opt.getAttribute('data-rate') || '1') : '1';
          recalc();
        });
        drInp.addEventListener('input', () => { if (Number(drInp.value) > 0) crInp.value = '0'; recalc(); });
        crInp.addEventListener('input', () => { if (Number(crInp.value) > 0) drInp.value = '0'; recalc(); });
        rateInp.addEventListener('input', recalc);
        tr.querySelector('.gl-rm-ln').addEventListener('click', () => {
          if (tbody.querySelectorAll('tr').length <= 2) {
            toast('يجب إبقاء سطرين على الأقل في قيد اليومية.', 'error');
            return;
          }
          tr.remove();
          recalc();
        });
        tbody.appendChild(tr);
      };

      addLineRow();
      addLineRow();
      bd.querySelector('#glAddLineBtn').addEventListener('click', addLineRow);
      if (window.ErpInputPro) {
        window.ErpInputPro.bindShortcuts(bd, {
          onAltN: () => addLineRow(),
          onF2: () => {
            const sels = tbody.querySelectorAll('.gl-ln-acc');
            if (sels.length) sels[sels.length - 1].focus();
          },
        });
      }
    }

    async function openCreateRecurringModal() {
      const acctsRes = await apiFetch('/api/accounting/accounts');
      const postingAccounts = (acctsRes.items || []).filter((a) => a.is_posting && a.is_active);
      const acctOpts = ['<option value="">— اختر حساباً طرفياً —</option>'].concat(
        postingAccounts.map((a) => `<option value="${a.account_id}">${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`)
      ).join('');
      const { bd } = openModal('إنشاء قالب قيد متكرر جديد (رواتب · إيجار · إهلاك)', `
        <form id="newRecTmplForm">
          <div class="form-grid-2" style="margin-bottom:10px;">
            <div class="field"><label>كود القالب (مثل REC-RENT)</label><input name="template_code" class="input mono" required placeholder="REC-RENT"></div>
            <div class="field"><label>اسم القالب</label><input name="template_name" class="input" required placeholder="قيد الإيجار الشهري"></div>
            <div class="field"><label>دورية التكرار</label>
              <select name="frequency" class="select">
                <option value="MONTHLY">شهري (MONTHLY)</option>
                <option value="QUARTERLY">ربع سنوي (QUARTERLY)</option>
                <option value="YEARLY">سنوي (YEARLY)</option>
                <option value="ON_DEMAND">عند الطلب (ON_DEMAND)</option>
              </select>
            </div>
            <div class="field"><label>الوصف</label><input name="description" class="input" placeholder="شرح القيد المتكرر"></div>
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
            <strong>أسطر القالب (متوازن: مدين = دائن)</strong>
            <button type="button" id="rtAddLnBtn" class="btn btn-sm">+ سطر</button>
          </div>
          <div class="table-wrap" style="margin-bottom:10px;">
            <table>
              <thead><tr><th>الحساب</th><th>مدين</th><th>دائن</th><th>بيان السطر</th><th></th></tr></thead>
              <tbody id="rtLinesBody"></tbody>
            </table>
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:12px;">
            <button type="button" class="btn gl-m-close">إلغاء</button>
            <button type="submit" class="btn btn-primary">حفظ القالب</button>
          </div>
        </form>`, async (form, close) => {
        const fd = new FormData(form);
        const lines = [];
        form.querySelectorAll('#rtLinesBody tr').forEach((tr) => {
          const aid = Number(tr.querySelector('.rt-acc').value || 0);
          const dr = Number(tr.querySelector('.rt-dr').value || 0);
          const cr = Number(tr.querySelector('.rt-cr').value || 0);
          if (aid && (dr > 0 || cr > 0)) {
            lines.push({ account_id: aid, debit_amount: dr, credit_amount: cr, line_notes: tr.querySelector('.rt-note').value.trim() });
          }
        });
        await apiFetch('/api/groups/recurring-templates', {
          method: 'POST',
          body: JSON.stringify({
            template_code: String(fd.get('template_code') || '').trim().toUpperCase(),
            template_name: String(fd.get('template_name') || '').trim(),
            frequency: String(fd.get('frequency') || 'MONTHLY'),
            description: String(fd.get('description') || '').trim(),
            lines,
          }),
        });
        toast('تم حفظ قالب القيد المتكرر بنجاح.', 'success');
        if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم حفظ القالب المتكرر ✓');
        close();
        load();
      }, 820);

      const tbody = bd.querySelector('#rtLinesBody');
      const addRow = () => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
          <td><select class="select rt-acc" style="min-width:210px;">${acctOpts}</select></td>
          <td><input type="number" step="0.01" min="0" class="input mono rt-dr" value="0" style="width:105px;"></td>
          <td><input type="number" step="0.01" min="0" class="input mono rt-cr" value="0" style="width:105px;"></td>
          <td><input type="text" class="input rt-note" placeholder="بيان..."></td>
          <td><button type="button" class="btn btn-sm btn-danger rt-rm">✕</button></td>`;
        tr.querySelector('.rt-rm').addEventListener('click', () => { if (tbody.children.length > 2) tr.remove(); });
        tbody.appendChild(tr);
      };
      addRow(); addRow();
      bd.querySelector('#rtAddLnBtn').addEventListener('click', addRow);
    }

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'glSearch');
      const [tmplRes] = await Promise.all([
        apiFetch('/api/groups/recurring-templates').catch(() => ({ items: [] })),
      ]);
      const templates = tmplRes.items || [];
      const subTabsHtml = `
        <div class="erp-subtabs" role="tablist">
          <button type="button" class="erp-subtab ${activeSubTab === 'journals' ? 'active' : ''}" data-subtab="journals">📒 سجل القيود اليومية</button>
          <button type="button" class="erp-subtab ${activeSubTab === 'templates' ? 'active' : ''}" data-subtab="templates">🔁 قوالب القيود المتكررة (${templates.length})</button>
        </div>`;

      if (activeSubTab === 'templates') {
        container.innerHTML = `
          ${subTabsHtml}
          <div class="panel section-card">
            <div class="toolbar">
              <div class="toolbar-group"><span style="font-weight:700;color:var(--text);">قوالب القيود المحاسبية المتكررة (توليد فوري بضغطة زر)</span></div>
              <div class="toolbar-group">
                ${item.can_add ? '<button id="addRecTmplBtn" type="button" class="btn btn-primary">+ قالب قيد متكرر جديد</button>' : ''}
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>الكود</th><th>اسم القالب</th><th>الدورية</th><th>عدد الأسطر</th><th>إجمالي القيد المتوازن</th><th>إجراء</th></tr></thead>
                <tbody>
                  ${templates.map((t) => {
                    const tot = (t.lines || []).reduce((s, l) => s + Number(l.debit_amount || 0), 0);
                    return `
                      <tr>
                        <td class="mono" style="font-weight:700;">${escapeHtml(t.template_code)}</td>
                        <td style="font-weight:700;">${escapeHtml(t.template_name)}</td>
                        <td><span class="pill pill-transfer">${escapeHtml(FREQ_AR[t.frequency] || t.frequency)}</span></td>
                        <td class="mono">${(t.lines || []).length}</td>
                        <td class="mono" style="font-weight:700;color:var(--emerald);">${fmtNum(tot)}</td>
                        <td>${item.can_add ? `<button type="button" class="btn btn-sm btn-primary exec-rec-tmpl-btn" data-id="${t.template_id}">⚡ توليد قيد فوري</button>` : '—'}</td>
                      </tr>`;
                  }).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:24px;">لا توجد قوالب قيود متكررة بعد — أضف قالب الرواتب أو الإيجار لتوليده شهرياً بضغطة زر.</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>`;

        container.querySelectorAll('.erp-subtab').forEach((b) => b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); }));
        const addRtBtn = document.getElementById('addRecTmplBtn');
        if (addRtBtn) addRtBtn.addEventListener('click', openCreateRecurringModal);
        container.querySelectorAll('.exec-rec-tmpl-btn').forEach((btn) => {
          btn.addEventListener('click', () => {
            const tmpl = templates.find((x) => Number(x.template_id) === Number(btn.dataset.id));
            if (!tmpl) return;
            openModal(`⚡ توليد قيد فوري من القالب — ${escapeHtml(tmpl.template_name)}`, `
              <form>
                <div class="form-grid-2">
                  <div class="field"><label>تاريخ القيد</label><input name="journal_date" type="date" class="input mono" value="${todayIso()}" required></div>
                  <div class="field"><label>حالة الترحيل</label><select name="status" class="select"><option value="POSTED" selected>ترحيل فوري (POSTED)</option><option value="DRAFT">مسودة (DRAFT)</option></select></div>
                </div>
                <div class="field" style="margin-top:8px;"><label>البيان العام (اختياري)</label><input name="description" class="input" value="${escapeHtml('قيد متكرر — ' + tmpl.template_name)}"></div>
                <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;">
                  <button type="button" class="btn gl-m-close">إلغاء</button>
                  <button type="submit" class="btn btn-primary">توليد وترحيل القيد الآن</button>
                </div>
              </form>`, async (form, close) => {
              const fd = new FormData(form);
              const resp = await apiFetch(`/api/groups/recurring-templates/${tmpl.template_id}/execute`, {
                method: 'POST',
                body: JSON.stringify({
                  journal_date: String(fd.get('journal_date') || todayIso()),
                  status: String(fd.get('status') || 'POSTED'),
                  description: String(fd.get('description') || '').trim() || null,
                }),
              });
              toast(resp.journal?.status === 'POSTED'
                ? `تم توليد وترحيل القيد ${resp.journal.journal_no} بنجاح.`
                : `حُفظ القيد ${resp.journal?.journal_no || ''} كمسودة.`, 'success');
              if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم توليد القيد المتكرر ✓');
              close();
              activeSubTab = 'journals';
              load();
            }, 580);
          });
        });
        return;
      }

      const qs = new URLSearchParams({
        date_from: dateFrom,
        date_to: dateTo,
        status_filter: statusFilter,
        search,
        page: String(page),
        page_size: String(pageSize),
      });
      const data = await apiFetch(`/api/gl/journals?${qs.toString()}`);
      const rows = data.items || [];
      if (currentSearch && !currentSearch()) return;
      const _snap = window.captureInputFocus ? window.captureInputFocus() : null;

      container.innerHTML = `
        ${subTabsHtml}
        <div class="panel section-card">
          <div class="toolbar">
            <div class="toolbar-group" style="flex-wrap:wrap;">
              <input id="glSearch" class="input" style="width:210px;" placeholder="بحث برقم القيد أو البيان..." value="${escapeHtml(search)}">
              <input id="glDateFrom" type="date" class="input mono" style="width:148px;" value="${escapeHtml(dateFrom)}" title="من تاريخ">
              <input id="glDateTo" type="date" class="input mono" style="width:148px;" value="${escapeHtml(dateTo)}" title="إلى تاريخ">
              <select id="glStatusFlt" class="select" style="width:140px;">
                <option value="">كل الحالات (${data.total_count || 0})</option>
                <option value="POSTED" ${statusFilter === 'POSTED' ? 'selected' : ''}>مرحّل</option>
                <option value="DRAFT" ${statusFilter === 'DRAFT' ? 'selected' : ''}>مسودة</option>
                <option value="REVERSED" ${statusFilter === 'REVERSED' ? 'selected' : ''}>معكوس</option>
              </select>
            </div>
            <div class="toolbar-group">
              ${item.can_add ? '<button id="impJournalsBtn" type="button" class="btn">📤 استيراد قيود Excel</button><button id="addJournalBtn" type="button" class="btn btn-primary">+ قيد يومية جديد</button>' : ''}
            </div>
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>رقم القيد</th>
                  <th>التاريخ</th>
                  <th>الفرع</th>
                  <th>البيان</th>
                  <th>المصدر</th>
                  <th>إجمالي المدين</th>
                  <th>إجمالي الدائن</th>
                  <th>الحالة</th>
                  <th>إجراءات</th>
                </tr>
              </thead>
              <tbody>
                ${rows.map((r) => `
                  <tr>
                    <td class="mono" style="font-weight:700;">${escapeHtml(r.journal_no)}</td>
                    <td class="mono">${escapeHtml(r.journal_date)}</td>
                    <td>${escapeHtml(r.branch_name || '—')}</td>
                    <td>${escapeHtml(r.description)}</td>
                    <td class="mono">${escapeHtml(r.source_module)}</td>
                    <td class="mono">${fmtNum(r.total_debit_base)}</td>
                    <td class="mono">${fmtNum(r.total_credit_base)}</td>
                    <td>${statusPill(r.status, escapeHtml(r.status_ar))}</td>
                    <td class="action-btns">
                      <button type="button" class="btn btn-sm gl-view-btn" data-id="${r.journal_id}">👁️ عرض${(item.can_delete && r.status === 'POSTED') ? ' / عكس' : ''}</button>
                    </td>
                  </tr>`).join('') || '<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:24px;">لا توجد قيود يومية مسجلة حتى الآن — ابدأ بإنشاء قيد جديد أو استيراد قيود من Excel.</td></tr>'}
              </tbody>
            </table>
          </div>
          <div id="glPagerMount" style="margin-top:12px;"></div>
        </div>`;

      container.querySelectorAll('.erp-subtab').forEach((b) => b.addEventListener('click', () => { activeSubTab = b.dataset.subtab; load(); }));
      const sEl = document.getElementById('glSearch');
      const runS = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; page = 1; load(); }, 280) : ((v) => { search = v; page = 1; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(sEl, runS) : sEl.addEventListener('input', (e) => runS(e.target.value));
      document.getElementById('glDateFrom').addEventListener('change', (e) => { dateFrom = e.target.value; page = 1; load(); });
      document.getElementById('glDateTo').addEventListener('change', (e) => { dateTo = e.target.value; page = 1; load(); });
      document.getElementById('glStatusFlt').addEventListener('change', (e) => { statusFilter = e.target.value; page = 1; load(); });
      if (_snap && window.restoreInputFocus) window.restoreInputFocus(_snap);

      if (window.PagerPro) {
        window.PagerPro.render(document.getElementById('glPagerMount'), {
          page: data.page || 1,
          pageSize,
          totalPages: data.total_pages || 1,
          totalCount: data.total_count || 0,
          storageKey: 'erp_pager_gl',
          onChange: (p, size) => { page = p; pageSize = size; load(); },
        });
      }

      const addBtn = document.getElementById('addJournalBtn');
      if (addBtn) addBtn.addEventListener('click', openCreateJournalModal);
      const impBtn = document.getElementById('impJournalsBtn');
      if (impBtn) {
        impBtn.addEventListener('click', () => {
          if (window.BulkImportPro) window.BulkImportPro.open({ entity: 'journals', canEdit: !!item.can_edit, onCommitted: () => load() });
        });
      }
      container.querySelectorAll('.gl-view-btn').forEach((btn) => {
        btn.addEventListener('click', () => openJournalDetailModal(Number(btn.dataset.id), item.can_delete, ctx, load));
      });
    }

    await load();
  }

  // ==========================================================
  // 2. ACCOUNT LEDGER (كشف حساب الأستاذ العام)
  // ==========================================================
  async function renderAccountLedger(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    const [acctsRes, brRes, ccsRes] = await Promise.all([
      apiFetch('/api/accounting/accounts'),
      apiFetch('/api/accounting/branches'),
      apiFetch('/api/accounting/cost-centers'),
    ]);
    const postingAccounts = (acctsRes.items || []).filter((a) => a.is_posting);
    const branches = brRes.items || [];
    const costCenters = ccsRes.items || [];

    let selectedAccId = postingAccounts.length ? String(postingAccounts[0].account_id) : '';
    let dateFrom = yearStartIso();
    let dateTo = todayIso();
    let branchId = '';
    let costCenterId = '';

    async function loadLedger() {
      let ledger = null;
      if (selectedAccId) {
        const qs = new URLSearchParams({
          account_id: selectedAccId,
          date_from: dateFrom,
          date_to: dateTo,
        });
        if (branchId) qs.set('branch_id', branchId);
        if (costCenterId) qs.set('cost_center_id', costCenterId);
        try {
          ledger = await apiFetch(`/api/gl/ledger?${qs.toString()}`);
        } catch (err) {
          toast(arErr(err, 'تعذّر تحميل كشف الحساب.'), 'error');
        }
      }

      const accOpts = postingAccounts.map((a) =>
        `<option value="${a.account_id}" ${String(a.account_id) === selectedAccId ? 'selected' : ''}>${escapeHtml(a.account_code)} — ${escapeHtml(a.account_name)}</option>`
      ).join('');
      const brOpts = ['<option value="">كل الفروع</option>'].concat(
        branches.map((b) => `<option value="${b.branch_id}" ${String(b.branch_id) === branchId ? 'selected' : ''}>${escapeHtml(b.branch_name)}</option>`)
      ).join('');
      const ccOpts = ['<option value="">كل مراكز التكلفة</option>'].concat(
        costCenters.map((c) => `<option value="${c.cost_center_id}" ${String(c.cost_center_id) === costCenterId ? 'selected' : ''}>${escapeHtml(c.center_name)}</option>`)
      ).join('');

      const rows = ledger ? (ledger.rows || []) : [];

      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar" style="margin-bottom:16px;">
            <div class="toolbar-group" style="flex-wrap:wrap;">
              <select id="ldgAccSel" class="select" style="min-width:240px;">${accOpts}</select>
              <input id="ldgFrom" type="date" class="input mono" style="width:148px;" value="${escapeHtml(dateFrom)}">
              <input id="ldgTo" type="date" class="input mono" style="width:148px;" value="${escapeHtml(dateTo)}">
              <select id="ldgBrSel" class="select" style="width:155px;">${brOpts}</select>
              <select id="ldgCcSel" class="select" style="width:165px;">${ccOpts}</select>
              <button id="ldgRunBtn" type="button" class="btn btn-primary">🔍 عرض الكشف</button>
            </div>
            <div class="toolbar-group">
              ${(item.can_print && selectedAccId) ? '<button id="ldgPrintBtn" type="button" class="btn btn-primary">🖨️ طباعة A4 (QR)</button><button id="ldgExportBtn" type="button" class="btn">📊 تصدير Excel</button>' : ''}
            </div>
          </div>

          ${ledger ? `
            <div class="kpi-grid" style="margin-bottom:16px;">
              <div class="panel kpi-card" style="--kpi-accent:var(--violet);">
                <div class="kpi-label">الرصيد الافتتاحي (ما قبل ${escapeHtml(ledger.date_from)})</div>
                <div class="kpi-value mono">${fmtNum(ledger.opening_balance)}</div>
                <div class="kpi-sub">طبيعة الحساب: ${ledger.account.account_nature === 'DEBIT' ? 'مدين' : 'دائن'}</div>
              </div>
              <div class="panel kpi-card" style="--kpi-accent:var(--emerald);">
                <div class="kpi-label">إجمالي الحركة المدينة</div>
                <div class="kpi-value mono">${fmtNum(ledger.total_debit)}</div>
                <div class="kpi-sub">خلال الفترة المحددة</div>
              </div>
              <div class="panel kpi-card" style="--kpi-accent:var(--rose);">
                <div class="kpi-label">إجمالي الحركة الدائنة</div>
                <div class="kpi-value mono">${fmtNum(ledger.total_credit)}</div>
                <div class="kpi-sub">خلال الفترة المحددة</div>
              </div>
              <div class="panel kpi-card" style="--kpi-accent:var(--primary);">
                <div class="kpi-label">الرصيد الختامي</div>
                <div class="kpi-value mono">${fmtNum(ledger.closing_balance)}</div>
                <div class="kpi-sub">حتى تاريخ ${escapeHtml(ledger.date_to)}</div>
              </div>
            </div>
          ` : ''}

          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>التاريخ</th>
                  <th>رقم القيد</th>
                  <th>البيان</th>
                  <th>مدين</th>
                  <th>دائن</th>
                  <th>الرصيد التراكمي</th>
                </tr>
              </thead>
              <tbody>
                ${ledger ? `
                  <tr style="background:rgba(139,92,246,0.08);font-weight:700;">
                    <td class="mono">${escapeHtml(ledger.date_from)}</td>
                    <td class="mono">—</td>
                    <td>رصيد افتتاحي منقول</td>
                    <td class="mono">—</td>
                    <td class="mono">—</td>
                    <td class="mono">${fmtNum(ledger.opening_balance)}</td>
                  </tr>` : ''}
                ${rows.map((r) => `
                  <tr>
                    <td class="mono">${escapeHtml(r.journal_date)}</td>
                    <td class="mono"><button type="button" class="btn btn-sm btn-ghost ldg-open-jv" data-id="${r.journal_id}" style="padding:2px 6px;">${escapeHtml(r.journal_no)}</button></td>
                    <td>${escapeHtml(r.description)}</td>
                    <td class="mono">${fmtNum(r.debit_base)}</td>
                    <td class="mono">${fmtNum(r.credit_base)}</td>
                    <td class="mono" style="font-weight:700;">${fmtNum(r.running_balance)}</td>
                  </tr>`).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:20px;">لا توجد حركات مرحلة لهذا الحساب خلال الفترة المحددة.</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>`;

      if (window.ErpFxPro) window.ErpFxPro.enhanceCards(container);
      document.getElementById('ldgRunBtn').addEventListener('click', () => {
        selectedAccId = document.getElementById('ldgAccSel').value;
        dateFrom = document.getElementById('ldgFrom').value;
        dateTo = document.getElementById('ldgTo').value;
        branchId = document.getElementById('ldgBrSel').value;
        costCenterId = document.getElementById('ldgCcSel').value;
        loadLedger();
      });

      const ldgPrBtn = document.getElementById('ldgPrintBtn');
      if (ldgPrBtn) ldgPrBtn.addEventListener('click', () => { if (ledger && window.ErpPrintPro) window.ErpPrintPro.printLedger(ledger); });
      const expBtn = document.getElementById('ldgExportBtn');
      if (expBtn) {
        expBtn.addEventListener('click', async () => {
          try {
            const qs = new URLSearchParams({
              account_id: selectedAccId,
              date_from: dateFrom,
              date_to: dateTo,
            });
            if (branchId) qs.set('branch_id', branchId);
            if (costCenterId) qs.set('cost_center_id', costCenterId);
            const accObj = postingAccounts.find((a) => String(a.account_id) === selectedAccId);
            await downloadExcelFile(`/api/gl/ledger/export-excel?${qs.toString()}`, `Ledger_${accObj ? accObj.account_code : 'account'}.xlsx`);
            toast('تم تصدير كشف الحساب إلى Excel بنجاح.', 'success');
          } catch (err) {
            toast(arErr(err, 'تعذّر تصدير الملف.'), 'error');
          }
        });
      }

      container.querySelectorAll('.ldg-open-jv').forEach((btn) => {
        btn.addEventListener('click', () => openJournalDetailModal(Number(btn.dataset.id), false, ctx, loadLedger));
      });
    }

    await loadLedger();
  }

  // ==========================================================
  // PUBLIC EXPORT
  // ==========================================================
  const HANDLERS = {
    GeneralJournal: renderGeneralJournal,
    AccountLedger: renderAccountLedger,
  };

  window.GeneralLedgerUI = {
    canHandle(screenName) {
      return Boolean(HANDLERS[screenName]);
    },
    async render(item, container, ctx) {
      const fn = HANDLERS[item.screen_name];
      if (fn) await fn(item, container, ctx);
    },
  };
})();
