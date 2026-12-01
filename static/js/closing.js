/**
 * ERP Phase 7 — Sovereign Luminous Glass FX Revaluation (IAS 21) & Fiscal Year-End Closing UI (v13.6)
 * Screen: FiscalClosing
 * Zero native dialogs, full RTL, RBAC-gated, live preview & history tables.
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

  function openConfirmModal(title, messageHtml, onConfirm) {
    return window.GlassModalPro.askConfirm({ title, messageHtml, tone: 'danger', onConfirm });
  }

  async function renderFiscalClosing(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let tab = 'fx';
    let fxPreview = null;
    let yearPreview = null;

    const [curRes, fyRes] = await Promise.all([
      apiFetch('/api/accounting/currencies'),
      apiFetch('/api/accounting/fiscal-years'),
    ]);
    const foreignCurs = (curRes.items || []).filter((c) => !c.is_base && c.is_active);
    const fiscalYears = fyRes.items || [];

    let selCurId = foreignCurs.length ? String(foreignCurs[0].currency_id) : '';
    let fxDate = todayIso();
    let fxRate = foreignCurs.length ? String(foreignCurs[0].latest_rate ?? foreignCurs[0].current_rate ?? 1) : '1';
    let autoReverse = true;
    let selFyId = fiscalYears.length ? String(fiscalYears[0].fiscal_year_id) : '';

    async function load() {
      const [fxHist, yrHist] = await Promise.all([
        apiFetch('/api/closing/fx-reval/history'),
        apiFetch('/api/closing/year-end/history'),
      ]);

      let contentHtml = '';
      if (tab === 'fx') {
        contentHtml = `
          <div class="toolbar" style="margin-bottom:14px;">
            <div class="toolbar-group" style="flex-wrap:wrap;">
              <select id="fxCurSel" class="select" style="width:190px;">
                ${foreignCurs.map((c) => `<option value="${c.currency_id}" data-rate="${c.latest_rate ?? c.current_rate ?? 1}" ${String(c.currency_id) === selCurId ? 'selected' : ''}>${escapeHtml(c.currency_code)} — ${escapeHtml(c.currency_name)}</option>`).join('') || '<option value="">لا توجد عملات أجنبية</option>'}
              </select>
              <input id="fxDateInp" type="date" class="input mono" style="width:148px;" value="${escapeHtml(fxDate)}">
              <input id="fxRateInp" type="number" step="0.000001" min="0.000001" class="input mono" style="width:130px;" placeholder="سعر الإقفال" value="${escapeHtml(fxRate)}">
              <label style="display:inline-flex;align-items:center;gap:6px;font-size:12.5px;padding:0 6px;">
                <input type="checkbox" id="fxAutoRevChk" ${autoReverse ? 'checked' : ''}> قيد عكسي تلقائي اليوم التالي (IAS 21.23)
              </label>
              <button type="button" id="fxPrevBtn" class="btn btn-primary">🔍 معاينة الفروق</button>
              ${(item.can_add && fxPreview && fxPreview.has_adjustments) ? '<button type="button" id="fxExecBtn" class="btn btn-danger">✅ ترحيل قيد فروق العملة</button>' : ''}
            </div>
          </div>

          ${fxPreview ? `
            <div class="erp-preflight-list" style="margin-bottom:10px;">
              <span class="pill pill-ok">✓ تقييم البنود النقدية فقط (استثناء المخزون والأصول الثابتة وفق IAS 21.23)</span>
              ${autoReverse ? `<span class="pill pill-transfer">🔁 قيد عكسي تلقائي بتاريخ: ${escapeHtml(fxPreview.next_day_reverse_date || '')}</span>` : ''}
            </div>
            <div class="kpi-grid" style="margin-bottom:14px;">
              <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">القيمة الدفترية (أساسي)</div><div class="kpi-value mono">${fmtNum(fxPreview.total_book_base)}</div></div>
              <div class="panel kpi-card" style="--kpi-accent:var(--violet);"><div class="kpi-label">القيمة بعد التقييم</div><div class="kpi-value mono">${fmtNum(fxPreview.total_revalued_base)}</div></div>
              <div class="panel kpi-card" style="--kpi-accent:${fxPreview.total_gain_loss_base >= 0 ? 'var(--emerald)' : 'var(--rose)'};"><div class="kpi-label">صافي ربح / (خسارة) التقييم</div><div class="kpi-value mono">${fmtNum(fxPreview.total_gain_loss_base)}</div></div>
            </div>
            <div class="table-wrap" style="margin-bottom:18px;">
              <table>
                <thead><tr><th>الكود</th><th>الحساب النقدي</th><th>صافي الأجنبي</th><th>القيمة الدفترية</th><th>القيمة المعاد تقييمها</th><th>الربح / الخسارة</th></tr></thead>
                <tbody>
                  ${(fxPreview.items || []).map((r) => `
                    <tr>
                      <td class="mono">${escapeHtml(r.account_code)}</td>
                      <td>${escapeHtml(r.account_name)}</td>
                      <td class="mono">${fmtNum(r.net_foreign)}</td>
                      <td class="mono">${fmtNum(r.book_value_base)}</td>
                      <td class="mono">${fmtNum(r.revalued_base)}</td>
                      <td class="mono" style="font-weight:700;color:${r.gain_loss_base >= 0 ? 'var(--emerald)' : 'var(--rose)'};">${fmtNum(r.gain_loss_base)}</td>
                    </tr>`).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:16px;">لا توجد فروق تقييم مستحقة بهذا السعر.</td></tr>'}
                </tbody>
              </table>
            </div>` : ''}

          <h4 style="margin:14px 0 8px 0;">سجل عمليات إعادة تقييم العملات</h4>
          <div class="table-wrap">
            <table>
              <thead><tr><th>رقم العملية</th><th>التاريخ</th><th>العملة</th><th>سعر الإقفال</th><th>صافي الفرق (أساسي)</th><th>القيد العكسي التلقائي</th><th>ملاحظات</th></tr></thead>
              <tbody>
                ${(fxHist.items || []).map((h) => `
                  <tr>
                    <td class="mono" style="font-weight:700;">${escapeHtml(h.run_no)}</td>
                    <td class="mono">${escapeHtml(h.reval_date)}</td>
                    <td class="mono">${escapeHtml(h.currency_code)}</td>
                    <td class="mono">${Number(h.closing_rate).toFixed(4)}</td>
                    <td class="mono" style="font-weight:700;color:${h.gain_loss_base >= 0 ? 'var(--emerald)' : 'var(--rose)'};">${fmtNum(h.gain_loss_base)}</td>
                    <td class="mono" style="font-size:12px;">${h.auto_reverse_journal_no ? `${escapeHtml(h.auto_reverse_journal_no)} (${escapeHtml(h.auto_reverse_date || '')})` : '—'}</td>
                    <td>${escapeHtml(h.notes || '—')}</td>
                  </tr>`).join('') || '<tr><td colspan="7" style="text-align:center;color:var(--muted);padding:16px;">لا توجد عمليات إعادة تقييم سابقة.</td></tr>'}
              </tbody>
            </table>
          </div>`;
      } else {
        contentHtml = `
          <div class="toolbar" style="margin-bottom:14px;">
            <div class="toolbar-group" style="flex-wrap:wrap;">
              <select id="yrFySel" class="select" style="width:220px;">
                ${fiscalYears.map((y) => `<option value="${y.fiscal_year_id}" ${String(y.fiscal_year_id) === selFyId ? 'selected' : ''}>${escapeHtml(y.year_name)} (${y.is_closed ? 'مقفلة' : 'مفتوحة'})</option>`).join('')}
              </select>
              <button type="button" id="yrPrevBtn" class="btn btn-primary">🔍 معاينة الإقفال السنوي</button>
              ${(item.can_add && yearPreview && yearPreview.can_close) ? '<button type="button" id="yrExecBtn" class="btn btn-danger">🔒 تنفيذ الإقفال النهائي للسنة</button>' : ''}
            </div>
          </div>

          ${yearPreview ? `
            <div class="erp-preflight-list">
              <span class="pill ${yearPreview.trial_balance_balanced ? 'pill-ok' : 'pill-out'}">${yearPreview.trial_balance_balanced ? '✓ ميزان المراجعة متوازن' : '✕ لا يمكن الإقفال السنوي قبل تسوية فرق ميزان المراجعة'}</span>
              <span class="pill ${yearPreview.is_already_closed ? 'pill-out' : 'pill-in'}">${yearPreview.is_already_closed ? '🔒 السنة مقفلة بالفعل' : '✓ السنة مفتوحة وجاهزة للإقفال'}</span>
            </div>
            <div class="kpi-grid" style="margin-bottom:14px;">
              <div class="panel kpi-card" style="--kpi-accent:var(--emerald);"><div class="kpi-label">إجمالي الإيرادات للإقفال</div><div class="kpi-value mono">${fmtNum(yearPreview.total_revenue_base)}</div></div>
              <div class="panel kpi-card" style="--kpi-accent:var(--rose);"><div class="kpi-label">إجمالي المصروفات للإقفال</div><div class="kpi-value mono">${fmtNum(yearPreview.total_expense_base)}</div></div>
              <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">صافي النتيجة المرحّلة للأرباح المحتجزة (3103)</div><div class="kpi-value mono">${fmtNum(yearPreview.net_income_base)}</div></div>
            </div>` : ''}

          <h4 style="margin:14px 0 8px 0;">سجل الإقفالات السنوية المعتمدة</h4>
          <div class="table-wrap">
            <table>
              <thead><tr><th>السنة المالية</th><th>تاريخ الإقفال</th><th>إجمالي الإيرادات</th><th>إجمالي المصروفات</th><th>صافي النتيجة المرحّلة</th><th>ملاحظات</th></tr></thead>
              <tbody>
                ${(yrHist.items || []).map((h) => `
                  <tr>
                    <td style="font-weight:700;">${escapeHtml(h.year_name)}</td>
                    <td class="mono">${escapeHtml(h.closing_date)}</td>
                    <td class="mono">${fmtNum(h.total_revenue_base)}</td>
                    <td class="mono">${fmtNum(h.total_expense_base)}</td>
                    <td class="mono" style="font-weight:800;color:${h.net_income_base >= 0 ? 'var(--emerald)' : 'var(--rose)'};">${fmtNum(h.net_income_base)}</td>
                    <td>${escapeHtml(h.notes || '—')}</td>
                  </tr>`).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:16px;">لا توجد إقفالات سنوية منفّذة بعد.</td></tr>'}
              </tbody>
            </table>
          </div>`;
      }

      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar" style="margin-bottom:14px;">
            <div class="erp-subtabs">
              <button type="button" id="clsTabFx" class="erp-subtab ${tab === 'fx' ? 'active' : ''}">💱 إعادة تقييم العملات (IAS 21)</button>
              <button type="button" id="clsTabYr" class="erp-subtab ${tab === 'year' ? 'active' : ''}">🔒 الإقفال السنوي وترحيل الأرباح المحتجزة</button>
            </div>
          </div>
          ${contentHtml}
        </div>`;

      if (window.ErpFxPro) window.ErpFxPro.enhanceCards(container);
      document.getElementById('clsTabFx').addEventListener('click', () => { tab = 'fx'; load(); });
      document.getElementById('clsTabYr').addEventListener('click', () => { tab = 'year'; load(); });

      if (tab === 'fx') {
        const curSel = document.getElementById('fxCurSel');
        curSel.addEventListener('change', () => {
          selCurId = curSel.value;
          const opt = curSel.options[curSel.selectedIndex];
          if (opt) { fxRate = opt.getAttribute('data-rate') || '1'; document.getElementById('fxRateInp').value = fxRate; }
        });
        const fxAutoChk = document.getElementById('fxAutoRevChk');
        if (fxAutoChk) fxAutoChk.addEventListener('change', () => { autoReverse = Boolean(fxAutoChk.checked); });
        document.getElementById('fxPrevBtn').addEventListener('click', async () => {
          selCurId = curSel.value;
          fxDate = document.getElementById('fxDateInp').value;
          fxRate = document.getElementById('fxRateInp').value;
          try {
            fxPreview = await apiFetch(`/api/closing/fx-reval/preview?currency_id=${selCurId}&reval_date=${encodeURIComponent(fxDate)}&closing_rate=${encodeURIComponent(fxRate)}`);
            load();
          } catch (err) { toast(arErr(err, 'تعذّرت المعاينة.'), 'error'); }
        });
        const exBtn = document.getElementById('fxExecBtn');
        if (exBtn) {
          exBtn.addEventListener('click', () => {
            openConfirmModal('ترحيل قيد إعادة تقييم العملة', `سيتم ترحيل قيد محاسبي آلي بصافي فرق <strong>${fmtNum(fxPreview.total_gain_loss_base)}</strong> في حساب أرباح/خسائر فروق العملة.`, async () => {
              await apiFetch('/api/closing/fx-reval/execute', {
                method: 'POST',
                body: JSON.stringify({ currency_id: Number(selCurId), reval_date: fxDate, closing_rate: Number(fxRate), notes: 'إعادة تقييم آلية', auto_reverse: autoReverse }),
              });
              toast('تم ترحيل قيد إعادة تقييم العملة بنجاح.', 'success');
              if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم ترحيل قيد إعادة التقييم ✓');
              fxPreview = null;
              load();
            });
          });
        }
      } else {
        document.getElementById('yrPrevBtn').addEventListener('click', async () => {
          selFyId = document.getElementById('yrFySel').value;
          try {
            yearPreview = await apiFetch(`/api/closing/year-end/preview?fiscal_year_id=${selFyId}`);
            load();
          } catch (err) { toast(arErr(err, 'تعذّرت معاينة الإقفال.'), 'error'); }
        });
        const yrExec = document.getElementById('yrExecBtn');
        if (yrExec) {
          yrExec.addEventListener('click', () => {
            openConfirmModal('تأكيد الإقفال السنوي النهائي', `سيتم تصفير جميع حسابات الإيرادات والمصروفات وترحيل صافي النتيجة (<strong>${fmtNum(yearPreview.net_income_base)}</strong>) إلى حساب الأرباح المحتجزة (3103) وقفل جميع فترات السنة المالية نهائياً.`, async () => {
              await apiFetch('/api/closing/year-end/execute', {
                method: 'POST',
                body: JSON.stringify({ fiscal_year_id: Number(selFyId), notes: 'إقفال سنوي نهائي معتمد' }),
              });
              toast('تم إقفال السنة المالية وترحيل الأرباح المحتجزة بنجاح.', 'success');
              if (window.ErpFxPro) window.ErpFxPro.stampSeal('تم الإقفال السنوي المعتمد ✓');
              yearPreview = null;
              load();
            });
          });
        }
      }
    }

    await load();
  }

  window.FiscalClosingUI = {
    canHandle(screenName) {
      return screenName === 'FiscalClosing';
    },
    async render(item, container, ctx) {
      if (item.screen_name === 'FiscalClosing') await renderFiscalClosing(item, container, ctx);
    },
  };
})();
