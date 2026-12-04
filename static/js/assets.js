/**
 * v19.0 Phase 4 — Fixed Assets Register, Monthly Depreciation & Disposal UI (IAS 16)
 * Screen: FixedAssets
 */
(function () {
  'use strict';

  function fmtNum(v) {
    return Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function statusBadge(st) {
    const map = {
      ACTIVE: ['نشط', 'badge-success'],
      FULLY_DEPRECIATED: ['مهلك بالكامل', 'badge-info'],
      DISPOSED: ['مستبعد', 'badge-muted'],
    };
    const [lbl, cls] = map[st] || [st || '—', 'badge-muted'];
    return `<span class="badge ${cls}">${lbl}</span>`;
  }

  async function renderFixedAssets(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    const now = new Date();
    const defYm = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
    const defDate = now.toISOString().slice(0, 10);

    container.innerHTML = `
      <div class="glass-card" id="fixedAssetsRoot" style="padding:18px;margin-bottom:16px;">
        <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;justify-content:space-between;margin-bottom:16px;">
          <div>
            <h3 style="margin:0 0 4px 0;font-size:18px;">سجل الأصول الثابتة والإهلاك الشهري (IAS 16)</h3>
            <div style="font-size:12.5px;color:var(--muted);">إدارة الأصول الثابتة، تشغيل الإهلاك الشهري بالقسط الثابت (مع منع التكرار)، واستبعاد الأصول بقيود متوازنة</div>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end;">
            <div>
              <label style="display:block;font-size:11.5px;color:var(--muted);margin-bottom:4px;">فترة الإهلاك (YYYY-MM)</label>
              <input id="faPeriodYm" type="month" class="input" value="${defYm}" style="min-width:140px;">
            </div>
            <button id="faRunDeprBtn" class="btn btn-primary" type="button">تشغيل إهلاك الشهر</button>
            <button id="faToggleAddBtn" class="btn btn-secondary" type="button">+ إضافة أصل ثابت</button>
          </div>
        </div>

        <div id="faAddFormBox" style="display:none;padding:14px;border-radius:10px;background:var(--surface-soft, rgba(148,163,184,0.06));margin-bottom:16px;">
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-bottom:10px;">
            <div><label style="font-size:11.5px;color:var(--muted);">اسم الأصل</label><input id="faName" class="input" type="text" placeholder="مثال: ثلاجة عرض مركزية"></div>
            <div><label style="font-size:11.5px;color:var(--muted);">الفئة</label><input id="faCat" class="input" type="text" value="معدات وأجهزة"></div>
            <div><label style="font-size:11.5px;color:var(--muted);">تاريخ الشراء</label><input id="faPDate" class="input" type="date" value="${defDate}"></div>
            <div><label style="font-size:11.5px;color:var(--muted);">تكلفة الاقتناء</label><input id="faCost" class="input" type="number" step="0.01" min="0" placeholder="0.00"></div>
            <div><label style="font-size:11.5px;color:var(--muted);">القيمة التخريدية</label><input id="faSalvage" class="input" type="number" step="0.01" min="0" value="0"></div>
            <div><label style="font-size:11.5px;color:var(--muted);">العمر الإنتاجي (أشهر)</label><input id="faLife" class="input" type="number" min="1" max="1200" value="60"></div>
          </div>
          <button id="faSaveAssetBtn" class="btn btn-primary" type="button">حفظ الأصل في السجل</button>
        </div>

        <div id="faContentBody"><div style="padding:20px;text-align:center;color:var(--muted);">جاري تحميل سجل الأصول الثابتة...</div></div>
      </div>
    `;

    async function loadData() {
      const body = document.getElementById('faContentBody');
      try {
        const res = await apiFetch('/api/assets');
        const items = res.items || [];
        const s = res.summary || {};

        const rowsHtml = items.length
          ? items.map((a) => `
              <tr>
                <td class="mono" style="font-weight:700;">${escapeHtml(a.asset_code)}</td>
                <td>${escapeHtml(a.asset_name)}</td>
                <td>${escapeHtml(a.category_name)}</td>
                <td class="mono">${escapeHtml(a.purchase_date)}</td>
                <td class="mono">${fmtNum(a.acquisition_cost_base)}</td>
                <td class="mono">${fmtNum(a.accumulated_depr_base)}</td>
                <td class="mono" style="font-weight:700;">${fmtNum(a.net_book_value_base)}</td>
                <td class="mono">${a.useful_life_months} شهر</td>
                <td>${statusBadge(a.status)}</td>
              </tr>
            `).join('')
          : `<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:16px;">لا توجد أصول ثابتة مسجّلة حتى الآن.</td></tr>`;

        body.innerHTML = `
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin-bottom:18px;">
            <div class="glass-card" style="padding:14px;">
              <div style="font-size:12px;color:var(--muted);">إجمالي تكلفة الأصول (1201)</div>
              <div class="mono" style="font-size:20px;font-weight:800;margin-top:6px;">${fmtNum(s.total_acquisition_cost_base)}</div>
            </div>
            <div class="glass-card" style="padding:14px;">
              <div style="font-size:12px;color:var(--muted);">مجمع الإهلاك (1202)</div>
              <div class="mono" style="font-size:20px;font-weight:800;margin-top:6px;">${fmtNum(s.total_accumulated_depr_base)}</div>
            </div>
            <div class="glass-card" style="padding:14px;">
              <div style="font-size:12px;color:var(--muted);">صافي القيمة الدفترية (NBV)</div>
              <div class="mono" style="font-size:20px;font-weight:800;margin-top:6px;">${fmtNum(s.total_net_book_value_base)}</div>
            </div>
            <div class="glass-card" style="padding:14px;">
              <div style="font-size:12px;color:var(--muted);">الأصول النشطة / الإجمالي</div>
              <div class="mono" style="font-size:20px;font-weight:800;margin-top:6px;">${s.active_assets_count || 0} / ${s.total_assets_count || 0}</div>
            </div>
          </div>

          <div style="overflow-x:auto;">
            <table class="table" style="width:100%;">
              <thead>
                <tr>
                  <th>الرمز</th><th>اسم الأصل</th><th>الفئة</th><th>تاريخ الشراء</th>
                  <th>التكلفة</th><th>مجمع الإهلاك</th><th>القيمة الدفترية</th><th>العمر</th><th>الحالة</th>
                </tr>
              </thead>
              <tbody>${rowsHtml}</tbody>
            </table>
          </div>
        `;
      } catch (err) {
        body.innerHTML = `<div style="padding:16px;color:var(--danger, #ef4444);">تعذّر تحميل سجل الأصول: ${escapeHtml(err.message || String(err))}</div>`;
      }
    }

    document.getElementById('faToggleAddBtn').addEventListener('click', () => {
      const box = document.getElementById('faAddFormBox');
      box.style.display = box.style.display === 'none' ? 'block' : 'none';
    });

    document.getElementById('faSaveAssetBtn').addEventListener('click', async () => {
      try {
        await apiFetch('/api/assets', {
          method: 'POST',
          body: JSON.stringify({
            asset_name: document.getElementById('faName').value.trim(),
            category_name: document.getElementById('faCat').value.trim() || 'عام',
            purchase_date: document.getElementById('faPDate').value,
            acquisition_cost_base: Number(document.getElementById('faCost').value || 0),
            salvage_value_base: Number(document.getElementById('faSalvage').value || 0),
            useful_life_months: Number(document.getElementById('faLife').value || 60),
          }),
        });
        if (window.showToast) window.showToast('تم تسجيل الأصل الثابت بنجاح.', 'success');
        document.getElementById('faAddFormBox').style.display = 'none';
        await loadData();
      } catch (err) {
        if (window.showToast) window.showToast(err.message || 'تعذّر حفظ الأصل.', 'error');
      }
    });

    const deprButton = document.getElementById('faRunDeprBtn');
    deprButton.addEventListener('click', async () => {
      if (deprButton.disabled) return;
      deprButton.disabled = true;
      try {
      const ym = document.getElementById('faPeriodYm').value || defYm;
      const ok = window.GlassModalPro && window.GlassModalPro.askConfirm
        ? await window.GlassModalPro.askConfirm({
            title: `تأكيد تشغيل إهلاك الفترة (${ym})`,
            message: 'سيتم ترحيل قيود الإهلاك الشهري للأصول النشطة المستحقة فقط (ولن يُكرر إهلاك أي أصل سبق إهلاكه في نفس الشهر).',
            confirmText: 'تشغيل الإهلاك',
            cancelText: 'إلغاء',
          })
        : false;
      if (ok !== true || !deprButton.isConnected) return;
        const res = await apiFetch('/api/assets/depreciate', {
          method: 'POST',
          body: JSON.stringify({ period_ym: ym }),
        });
        if (window.showToast) {
          window.showToast(`تم ترحيل الإهلاك لـ ${res.posted_count} أصل بإجمالي ${fmtNum(res.total_depreciation_base)} (تم تخطي ${res.skipped_already_run}).`, 'success');
        }
        await loadData();
      } catch (err) {
        if (window.showToast) window.showToast(err.message || 'تعذّر تشغيل الإهلاك.', 'error');
      } finally {
        deprButton.disabled = false;
      }
    });

    await loadData();
  }

  window.FixedAssetsUI = {
    canHandle(screenName) {
      return screenName === 'FixedAssets';
    },
    async render(item, container, ctx) {
      if (item.screen_name === 'FixedAssets') {
        await renderFixedAssets(item, container, ctx);
      }
    },
  };
})();
