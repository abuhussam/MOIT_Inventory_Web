/**
 * ERP v19.0 Phase 1 — Organization Settings & Feature Policy Engine UI
 * Screen: OrganizationSettings
 * Zero native dialogs, 5-theme Sovereign Luminous Glass compatible, RTL, Preset Diff preview, Optimistic Revision.
 */
(() => {
  'use strict';

  function toast(msg, type) {
    if (window.showToast) window.showToast(msg, type || 'success');
  }

  function arErr(err, fallback) {
    const m = (err && err.message) ? String(err.message).trim() : '';
    if (!m || /^[A-Za-z0-9_ :.,()/-]+$/.test(m)) return fallback || 'حدث خطأ أثناء حفظ إعدادات المنشأة.';
    return m;
  }

  function fmtVal(v) {
    if (v === true) return 'مفعّل';
    if (v === false) return 'معطّل';
    if (v === 'BLOCK') return 'منع صارم';
    if (v === 'WARN') return 'تحذير';
    if (v === 'ALLOW') return 'سماح';
    if (v === 'DISABLED') return 'معطّلة';
    if (v === 'EXCLUSIVE') return 'غير شاملة للسعر';
    if (v === 'INCLUSIVE') return 'شاملة للسعر';
    if (v === '80MM') return 'حراري 80mm';
    return String(v ?? '—');
  }

  async function renderOrganizationSettings(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let state = null;

    async function load() {
      const res = await apiFetch('/api/policies/effective');
      state = res;
      window.ERP_POLICIES = res;

      const vals = res.values || {};
      const reg = res.registry || {};
      const presets = res.presets || {};
      const canEdit = Boolean(item.can_edit);

      const renderField = (key) => {
        const spec = reg[key];
        if (!spec) return '';
        const val = vals[key];
        const disabledAttr = (!canEdit || !spec.available) ? 'disabled' : '';
        const unavailBadge = !spec.available
          ? `<div style="font-size:11.5px;color:#F59E0B;margin-top:4px;">⚠️ ${escapeHtml(spec.unsupported_note_ar || 'غير متاح حالياً')}</div>`
          : '';

        if (spec.type === 'bool') {
          return `
            <label class="policy-toggle-row" style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;padding:10px 12px;border-radius:10px;border:1px solid var(--border, rgba(148,163,184,0.2));background:rgba(148,163,184,0.06);">
              <div>
                <div style="font-weight:600;font-size:13.5px;">${escapeHtml(spec.label_ar)}</div>
                ${unavailBadge}
              </div>
              <input type="checkbox" name="${key}" ${val ? 'checked' : ''} ${disabledAttr} style="width:18px;height:18px;margin-top:2px;flex-shrink:0;">
            </label>`;
        }
        if (spec.type === 'enum') {
          const supported = new Set(spec.supported_values || spec.allowed || []);
          const opts = (spec.allowed || []).map((opt) => {
            const isSup = supported.has(opt);
            return `<option value="${escapeHtml(opt)}" ${String(val) === opt ? 'selected' : ''} ${!isSup ? 'disabled' : ''}>${escapeHtml(fmtVal(opt))}${!isSup ? ' (غير متاح حالياً)' : ''}</option>`;
          }).join('');
          return `
            <div class="field">
              <label>${escapeHtml(spec.label_ar)}</label>
              <select name="${key}" class="select" ${disabledAttr}>${opts}</select>
              ${spec.unsupported_note_ar ? `<div style="font-size:11.5px;color:var(--muted);margin-top:4px;">${escapeHtml(spec.unsupported_note_ar)}</div>` : ''}
            </div>`;
        }
        if (spec.type === 'decimal') {
          return `
            <div class="field">
              <label>${escapeHtml(spec.label_ar)}</label>
              <input name="${key}" type="number" step="0.01" min="0" class="input mono" value="${escapeHtml(val)}" ${disabledAttr}>
            </div>`;
        }
        return `
          <div class="field">
            <label>${escapeHtml(spec.label_ar)}</label>
            <input name="${key}" type="text" class="input" value="${escapeHtml(val || '')}" ${disabledAttr}>
          </div>`;
      };

      const dailyBoolKeys = ['mod_pos', 'mod_multi_currency', 'mod_returns', 'mod_vat', 'mod_cheques', 'mod_dms_archive', 'block_sale_below_cost', 'allow_pos_price_edit'];
      const dailyInputKeys = ['allow_negative_stock', 'max_cashier_discount_pct', 'vat_mode', 'default_vat_rate', 'print_paper_size'];
      const brandingKeys = ['org_display_name', 'org_phone', 'org_address', 'org_tax_no', 'invoice_footer_note'];
      const advKeys = ['mod_fixed_assets', 'mod_cost_centers', 'mod_oil_reports', 'mod_maker_checker', 'maker_checker_threshold', 'unknown_cost_sale_policy', 'track_expiry_batch'];

      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar" style="flex-wrap:wrap;gap:10px;margin-bottom:16px;">
            <span class="pill pill-ok">القالب النشط: ${escapeHtml(presets[res.active_preset]?.name_ar || res.active_preset || 'مخصص')}</span>
            <span class="pill pill-transfer mono">المراجعة: #${res.revision}</span>
            ${canEdit ? `
              <div style="display:inline-flex;gap:8px;flex-wrap:wrap;">
                <button type="button" class="btn btn-sm apply-preset-btn" data-code="SUPERMARKET">🛒 قالب سوبر ماركت</button>
                <button type="button" class="btn btn-sm apply-preset-btn" data-code="TRADING_SME">🏪 قالب شركة صغيرة/متوسطة</button>
                <button type="button" class="btn btn-sm apply-preset-btn" data-code="MEDIUM_CORP">🏢 قالب شركة متعددة الفروع</button>
              </div>` : ''}
          </div>

          <form id="orgPoliciesForm">
            <h4 style="margin:0 0 10px 0;">1. الإعدادات اليومية والوحدات النشطة</h4>
            <div class="form-grid-2" style="gap:10px;margin-bottom:16px;">
              ${dailyBoolKeys.map(renderField).join('')}
            </div>

            <div class="form-grid-2" style="gap:12px;margin-bottom:18px;">
              ${dailyInputKeys.map(renderField).join('')}
            </div>

            <h4 style="margin:14px 0 10px 0;">2. هوية المنشأة وترويسة الطباعة</h4>
            <div class="form-grid-2" style="gap:12px;margin-bottom:18px;">
              ${brandingKeys.map(renderField).join('')}
            </div>

            <details style="margin-top:12px;padding:12px 14px;border-radius:12px;border:1px solid var(--border, rgba(148,163,184,0.22));background:rgba(148,163,184,0.04);">
              <summary style="cursor:pointer;font-weight:700;font-size:14px;">⚙️ خيارات متقدمة للمدير (اختياري)</summary>
              <div class="form-grid-2" style="gap:12px;margin-top:14px;">
                ${advKeys.map(renderField).join('')}
              </div>
            </details>

            ${canEdit ? `
              <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:18px;">
                <button type="button" id="reloadPoliciesBtn" class="btn">تحديث القيم</button>
                <button type="submit" class="btn btn-primary">💾 حفظ إعدادات المنشأة</button>
              </div>` : ''}
          </form>
        </div>`;

      const reloadBtn = container.querySelector('#reloadPoliciesBtn');
      if (reloadBtn) reloadBtn.addEventListener('click', load);

      container.querySelectorAll('.apply-preset-btn').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const code = btn.dataset.code;
          try {
            const diff = await apiFetch(`/api/policies/preset-diff/${code}`);
            const rowsHtml = (diff.changes || []).map((c) => `
              <tr>
                <td>${escapeHtml(c.label_ar)}</td>
                <td class="mono">${escapeHtml(fmtVal(c.current_value))}</td>
                <td class="mono" style="font-weight:700;color:var(--emerald);">${escapeHtml(fmtVal(c.new_value))}</td>
              </tr>`).join('') || '<tr><td colspan="3" style="text-align:center;">القيم الحالية مطابقة بالفعل لهذا القالب.</td></tr>';

            window.GlassModalPro.askConfirm({
              title: `معاينة تطبيق: ${escapeHtml(diff.preset_name_ar)}`,
              messageHtml: `
                <p style="margin:0 0 10px 0;">سيتم تعديل <strong>${diff.changes_count}</strong> إعداداً كالتالي (يمكنك تعديل أي مفتاح فردي لاحقاً):</p>
                <div class="table-wrap" style="max-height:220px;overflow-y:auto;">
                  <table style="font-size:12px;">
                    <thead><tr><th>الإعداد</th><th>الحالي</th><th>الجديد</th></tr></thead>
                    <tbody>${rowsHtml}</tbody>
                  </table>
                </div>`,
              tone: 'primary',
              onConfirm: async () => {
                const applied = await apiFetch(`/api/policies/apply-preset/${code}`, {
                  method: 'POST',
                  body: JSON.stringify({ expected_revision: state.revision }),
                });
                window.ERP_POLICIES = applied.policies;
                window.dispatchEvent(new CustomEvent('erp:policies-updated', { detail: applied.policies }));
                toast(`تم تطبيق قالب «${diff.preset_name_ar}» وحفظه بنجاح.`, 'success');
                load();
              },
            });
          } catch (err) {
            toast(arErr(err, 'تعذرت معاينة القالب.'), 'error');
          }
        });
      });

      const form = container.querySelector('#orgPoliciesForm');
      if (form && canEdit) {
        form.addEventListener('submit', async (ev) => {
          ev.preventDefault();
          const payload = {};
          Object.keys(reg).forEach((k) => {
            const spec = reg[k];
            if (!spec.available) return;
            const el = form.querySelector(`[name="${k}"]`);
            if (!el) return;
            if (spec.type === 'bool') payload[k] = Boolean(el.checked);
            else if (spec.type === 'decimal') payload[k] = Number(el.value || 0);
            else payload[k] = el.value;
          });
          try {
            const saved = await apiFetch('/api/policies', {
              method: 'PUT',
              body: JSON.stringify({ values: payload, expected_revision: state.revision }),
            });
            window.ERP_POLICIES = saved;
            window.dispatchEvent(new CustomEvent('erp:policies-updated', { detail: saved }));
            toast('تم حفظ إعدادات المنشأة وتطبيقها فوراً بنجاح.', 'success');
            load();
          } catch (err) {
            toast(arErr(err, 'تعذر حفظ إعدادات المنشأة.'), 'error');
          }
        });
      }
    }

    await load();
  }

  window.OrganizationSettingsUI = {
    canHandle(screenName) {
      return screenName === 'OrganizationSettings';
    },
    async render(item, container, ctx) {
      if (item.screen_name === 'OrganizationSettings') {
        await renderOrganizationSettings(item, container, ctx);
      }
    },
  };
})();
