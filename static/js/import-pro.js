/**
 * Smart Bulk Import Studio (v12.0) — Sovereign Luminous Glass 3-Step Wizard
 * Supports: stores, categories, units, items, vehicles, directors, entities, drivers, sectors
 * Zero native dialogs, offline-first, mobile-safe (390px+), RBAC-aware.
 */
(function () {
  'use strict';

  const ENTITY_LABELS = {
    stores: 'شجرة المخازن',
    categories: 'شجرة التصنيفات',
    units: 'وحدات القياس',
    items: 'الأصناف والوحدات',
    vehicles: 'المركبات',
    directors: 'الموجّهون',
    entities: 'الجهات',
    drivers: 'السائقون',
    sectors: 'القطاعات',
    coa: 'شجرة الحسابات',
    cost_centers: 'مراكز التكلفة',
    journals: 'قيود اليومية والأرصدة الافتتاحية',
  };

  function esc(v) {
    if (window.escapeHtml) return window.escapeHtml(v == null ? '' : String(v));
    return String(v == null ? '' : v)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function toast(msg, type) {
    if (window.showToast) return window.showToast(msg, type || 'info');
  }

  function csrfToken() {
    const m = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }

  async function downloadBlobFromFetch(url, opts, fallbackName) {
    const res = await fetch(url, Object.assign({ credentials: 'same-origin' }, opts || {}));
    if (!res.ok) {
      let detail = 'تعذّر تنزيل الملف المطلوب.';
      try {
        const j = await res.json();
        if (j && j.detail) detail = j.detail;
      } catch (_) {}
      throw new Error(detail);
    }
    const blob = await res.blob();
    const a = document.createElement('a');
    const objUrl = URL.createObjectURL(blob);
    a.href = objUrl;
    a.download = fallbackName || 'export.xlsx';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      URL.revokeObjectURL(objUrl);
      a.remove();
    }, 1000);
  }

  function injectStyles() {
    if (document.getElementById('importProStyles')) return;
    const style = document.createElement('style');
    style.id = 'importProStyles';
    style.textContent = `
      .imp-backdrop {
        position: fixed; inset: 0; z-index: 1680;
        background: rgba(3, 12, 18, 0.78);
        backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
        display: flex; align-items: center; justify-content: center;
        padding: 8px; opacity: 1 !important;
      }
      .imp-modal {
        width: min(960px, calc(100vw - 16px));
        max-height: 92vh; overflow-y: auto;
        background: linear-gradient(155deg, rgba(10, 26, 36, 0.97), rgba(7, 19, 28, 0.98)) !important;
        color: #E6F4F1 !important;
        border: 1px solid rgba(45, 212, 191, 0.32);
        border-top: 2px solid #2DD4BF;
        border-radius: 18px;
        box-shadow: 0 24px 60px rgba(0, 0, 0, 0.65), 0 0 28px rgba(45, 212, 191, 0.14);
        padding: 18px 20px; direction: rtl; opacity: 1 !important;
      }
      .imp-head {
        display: flex; align-items: center; justify-content: space-between;
        gap: 10px; padding-bottom: 12px;
        border-bottom: 1px solid rgba(45, 212, 191, 0.18);
        margin-bottom: 14px;
      }
      .imp-title { font-size: 17px; font-weight: 800; color: #F0FDFA; margin: 0; }
      .imp-sub { font-size: 12px; color: #94A3B8; margin-top: 2px; }
      .imp-steps {
        display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px;
        margin-bottom: 16px;
      }
      .imp-step {
        background: rgba(15, 39, 52, 0.72); border: 1px solid rgba(148, 163, 184, 0.2);
        border-radius: 10px; padding: 8px 10px; font-size: 12px; color: #94A3B8;
        display: flex; align-items: center; gap: 8px;
      }
      .imp-step.active {
        border-color: rgba(45, 212, 191, 0.65); color: #F0FDFA;
        background: rgba(13, 74, 68, 0.45);
      }
      .imp-step.done {
        border-color: rgba(16, 185, 129, 0.55); color: #A7F3D0;
      }
      .imp-step-num {
        width: 22px; height: 22px; border-radius: 50%; flex-shrink: 0;
        display: inline-flex; align-items: center; justify-content: center;
        font-weight: 800; font-size: 11px; background: rgba(45, 212, 191, 0.18); color: #2DD4BF;
      }
      .imp-card {
        background: rgba(13, 33, 46, 0.78); border: 1px solid rgba(45, 212, 191, 0.18);
        border-radius: 14px; padding: 14px; margin-bottom: 14px;
      }
      .imp-dropzone {
        border: 2px dashed rgba(45, 212, 191, 0.42);
        border-radius: 14px; padding: 22px 16px; text-align: center;
        background: rgba(10, 38, 46, 0.48); cursor: pointer;
        transition: border-color 0.2s, background 0.2s;
      }
      .imp-dropzone:hover, .imp-dropzone.dragover {
        border-color: #2DD4BF; background: rgba(16, 78, 74, 0.38);
      }
      .imp-kpis {
        display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px;
        margin-bottom: 12px;
      }
      .imp-kpi {
        border-radius: 12px; padding: 10px 12px; text-align: center;
        border: 1px solid rgba(148, 163, 184, 0.2); background: rgba(15, 34, 46, 0.8);
      }
      .imp-kpi .v { font-size: 20px; font-weight: 800; font-family: monospace; }
      .imp-kpi .l { font-size: 11px; color: #CBD5E1; margin-top: 2px; }
      .imp-kpi.k-new { border-color: rgba(16, 185, 129, 0.5); }
      .imp-kpi.k-new .v { color: #34D399; }
      .imp-kpi.k-upd { border-color: rgba(245, 158, 11, 0.5); }
      .imp-kpi.k-upd .v { color: #FBBF24; }
      .imp-kpi.k-skp { border-color: rgba(148, 163, 184, 0.4); }
      .imp-kpi.k-skp .v { color: #CBD5E1; }
      .imp-kpi.k-err { border-color: rgba(239, 68, 68, 0.6); }
      .imp-kpi.k-err .v { color: #F87171; }
      .imp-table-wrap {
        max-height: 310px; overflow: auto; border-radius: 10px;
        border: 1px solid rgba(45, 212, 191, 0.2);
        background: rgba(7, 19, 28, 0.85);
      }
      .imp-table { width: 100%; border-collapse: collapse; font-size: 12px; }
      .imp-table th {
        position: sticky; top: 0; background: #0D2D3A; color: #E2F8F5;
        padding: 8px 10px; text-align: right; border-bottom: 1px solid rgba(45, 212, 191, 0.25);
        white-space: nowrap;
      }
      .imp-table td {
        padding: 7px 10px; border-bottom: 1px solid rgba(148, 163, 184, 0.12);
        color: #E2E8F0; vertical-align: middle;
      }
      .imp-row-NEW { background: rgba(16, 185, 129, 0.08); }
      .imp-row-UPDATE { background: rgba(245, 158, 11, 0.09); }
      .imp-row-SKIP { background: rgba(148, 163, 184, 0.06); }
      .imp-row-ERROR { background: rgba(239, 68, 68, 0.14); }
      .imp-badge {
        display: inline-block; padding: 2px 8px; border-radius: 999px;
        font-size: 11px; font-weight: 700; white-space: nowrap;
      }
      .imp-b-NEW { background: rgba(16, 185, 129, 0.22); color: #6EE7B7; }
      .imp-b-UPDATE { background: rgba(245, 158, 11, 0.22); color: #FCD34D; }
      .imp-b-SKIP { background: rgba(148, 163, 184, 0.22); color: #CBD5E1; }
      .imp-b-ERROR { background: rgba(239, 68, 68, 0.26); color: #FCA5A5; }
      .imp-actions {
        display: flex; flex-wrap: wrap; gap: 8px; justify-content: space-between;
        align-items: center; margin-top: 14px;
      }
      .imp-policy-row {
        display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-top: 10px;
      }
      .imp-radio-pill {
        display: inline-flex; align-items: center; gap: 6px; padding: 7px 12px;
        border-radius: 10px; border: 1px solid rgba(45, 212, 191, 0.28);
        background: rgba(15, 39, 52, 0.72); color: #E2E8F0; cursor: pointer; font-size: 12px;
      }
      .imp-radio-pill input { accent-color: #2DD4BF; }
      @media (max-width: 640px) {
        .imp-modal { padding: 14px 12px; }
        .imp-steps { grid-template-columns: 1fr; }
        .imp-kpis { grid-template-columns: repeat(2, 1fr); }
      }
    `;
    document.head.appendChild(style);
  }

  function open(opts) {
    injectStyles();
    const entity = opts.entity;
    const label = opts.title || ENTITY_LABELS[entity] || entity;
    const canEdit = opts.canEdit !== false;
    const onCommitted = typeof opts.onCommitted === 'function' ? opts.onCommitted : null;

    let step = 1;
    let selectedFile = null;
    let dupMode = 'skip';
    let previewData = null;
    let statusFilter = 'ALL';
    let commitResult = null;
    let busy = false;

    const existing = document.getElementById('bulkImportProBackdrop');
    if (existing) existing.remove();

    const backdrop = document.createElement('div');
    backdrop.id = 'bulkImportProBackdrop';
    backdrop.className = 'imp-backdrop';
    document.body.appendChild(backdrop);

    function close() {
      backdrop.remove();
    }

    backdrop.addEventListener('click', (e) => {
      if (e.target === backdrop && !busy) close();
    });

    function statusArabic(st) {
      if (st === 'NEW') return 'جديد';
      if (st === 'UPDATE') return 'تحديث';
      if (st === 'SKIP') return 'تخطي';
      return 'خطأ';
    }

    function render() {
      const s1Cls = step === 1 ? 'active' : 'done';
      const s2Cls = step === 2 ? 'active' : (step > 2 ? 'done' : '');
      const s3Cls = step === 3 ? 'active' : '';

      let bodyHtml = '';

      if (step === 1) {
        bodyHtml = `
          <div class="imp-card">
            <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;">
              <div>
                <div style="font-weight:700;font-size:14px;color:#F0FDFA;">1) تنزيل قالب Excel الرسمي المعتمد</div>
                <div style="font-size:12px;color:#94A3B8;margin-top:3px;">يحتوي القالب على الأعمدة الدقيقة، القوائم المنسدلة المعتمدة من النظام، وصف توضيحي جاهز.</div>
              </div>
              <button type="button" id="impDownloadTplBtn" class="btn btn-primary">📥 تنزيل القالب الرسمي (.xlsx)</button>
            </div>
          </div>

          <div class="imp-card">
            <div style="font-weight:700;font-size:14px;color:#F0FDFA;">2) سياسة التعامل مع السجلات الموجودة مسبقاً</div>
            <div class="imp-policy-row">
              <label class="imp-radio-pill">
                <input type="radio" name="impDupMode" value="skip" ${dupMode === 'skip' ? 'checked' : ''}>
                <span>تخطي المكرر (الوضع الآمن — يضيف الجديد فقط)</span>
              </label>
              ${canEdit ? `
              <label class="imp-radio-pill">
                <input type="radio" name="impDupMode" value="update" ${dupMode === 'update' ? 'checked' : ''}>
                <span>تحديث السجل الموجود بالبيانات الجديدة</span>
              </label>` : '<span style="font-size:11px;color:#94A3B8;">(خيار التحديث متاح فقط لمن لديه صلاحية التعديل)</span>'}
            </div>
          </div>

          <div class="imp-card">
            <div style="font-weight:700;font-size:14px;color:#F0FDFA;margin-bottom:10px;">3) رفع ملف Excel للفحص المسبق (بدون تعديل قاعدة البيانات)</div>
            <div id="impDropZone" class="imp-dropzone">
              <div style="font-size:28px;margin-bottom:6px;">📊</div>
              <div style="font-weight:700;color:#F0FDFA;">${selectedFile ? `الملف المختار: ${esc(selectedFile.name)} (${(selectedFile.size / 1024).toFixed(1)} ك.ب)` : 'اسحب ملف Excel (.xlsx) هنا أو انقر لاختياره'}</div>
              <div style="font-size:11px;color:#94A3B8;margin-top:4px;">الحد الأقصى: 10 ميجابايت — حتى 5,000 صف للدفعة الواحدة</div>
              <input id="impFileInput" type="file" accept=".xlsx" style="display:none;">
            </div>
          </div>

          <div class="imp-actions">
            <button type="button" id="impCancelBtn" class="btn">إلغاء</button>
            <button type="button" id="impPreviewBtn" class="btn btn-primary" ${!selectedFile || busy ? 'disabled' : ''}>
              ${busy ? '⏳ جاري الفحص المسبق...' : '🔍 فحص ومعاينة الملف (Dry-Run)'}
            </button>
          </div>
        `;
      } else if (step === 2 && previewData) {
        const sm = previewData.summary || { new: 0, update: 0, skip: 0, error: 0 };
        const cols = previewData.columns || [];
        const allRows = previewData.rows || [];
        const filteredRows = statusFilter === 'ALL' ? allRows : allRows.filter((r) => r.status === statusFilter);

        bodyHtml = `
          <div class="imp-kpis">
            <div class="imp-kpi k-new"><div class="v">${sm.new}</div><div class="l">جديد للإضافة</div></div>
            <div class="imp-kpi k-upd"><div class="v">${sm.update}</div><div class="l">تحديث موجود</div></div>
            <div class="imp-kpi k-skp"><div class="v">${sm.skip}</div><div class="l">تخطي مكرر</div></div>
            <div class="imp-kpi k-err"><div class="v">${sm.error}</div><div class="l">صفوف بها أخطاء</div></div>
          </div>

          ${sm.error > 0 ? `
          <div class="imp-card" style="border-color:rgba(239,68,68,0.55);background:rgba(127,29,29,0.28);">
            <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;">
              <div>
                <div style="font-weight:800;color:#FCA5A5;">⛔ لا يمكن اعتماد الدفعة قبل تصحيح الأخطاء (${sm.error} صف)</div>
                <div style="font-size:12px;color:#FECACA;margin-top:2px;">لم يتم تعديل أي سجل في قاعدة البيانات. نزّل تقرير الأخطاء لتصحيحها ثم أعد رفع الملف.</div>
              </div>
              <button type="button" id="impDownloadErrBtn" class="btn btn-danger">⬇️ تنزيل ملف الأخطاء (.xlsx)</button>
            </div>
          </div>` : `
          <div class="imp-card" style="border-color:rgba(16,185,129,0.5);background:rgba(6,78,59,0.28);">
            <div style="font-weight:800;color:#6EE7B7;">✅ الملف سليم تماماً (0 أخطاء) وجاهز للاعتماد الذري</div>
            <div style="font-size:12px;color:#A7F3D0;margin-top:2px;">سيتم تنفيذ الحفظ داخل معاملة ذرية واحدة لضمان تكامل البيانات 100%.</div>
          </div>`}

          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px;">
            ${[
              ['ALL', `الكل (${allRows.length})`],
              ['ERROR', `أخطاء (${sm.error})`],
              ['NEW', `جديد (${sm.new})`],
              ['UPDATE', `تحديث (${sm.update})`],
              ['SKIP', `تخطي (${sm.skip})`],
            ].map(([k, lbl]) => `<button type="button" class="btn btn-sm imp-flt-btn ${statusFilter === k ? 'btn-primary' : ''}" data-flt="${k}">${lbl}</button>`).join('')}
          </div>

          <div class="imp-table-wrap">
            <table class="imp-table">
              <thead>
                <tr>
                  <th>الصف</th>
                  <th>الحالة</th>
                  ${cols.map((c) => `<th>${esc(c.header)}</th>`).join('')}
                  <th>النتيجة / السبب</th>
                </tr>
              </thead>
              <tbody>
                ${filteredRows.map((r) => `
                  <tr class="imp-row-${esc(r.status)}">
                    <td class="mono">${r.row_num}</td>
                    <td><span class="imp-badge imp-b-${esc(r.status)}">${statusArabic(r.status)}</span></td>
                    ${cols.map((c) => `<td>${esc((r.data || {})[c.key])}</td>`).join('')}
                    <td>${esc(r.reason)}</td>
                  </tr>`).join('') || '<tr><td colspan="20" style="text-align:center;color:#94A3B8;padding:18px;">لا توجد صفوف مطابقة لهذا الفلتر</td></tr>'}
              </tbody>
            </table>
          </div>
          ${previewData.truncated ? '<div style="font-size:11px;color:#94A3B8;margin-top:6px;">* يتم عرض أول 500 صف في المعاينة؛ سيتم اعتماد كامل صفوف الملف عند التنفيذ.</div>' : ''}

          <div class="imp-actions">
            <button type="button" id="impBackBtn" class="btn" ${busy ? 'disabled' : ''}>↩️ تغيير الملف</button>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" id="impCancelBtn" class="btn" ${busy ? 'disabled' : ''}>إغلاق</button>
              <button type="button" id="impCommitBtn" class="btn btn-primary" ${!previewData.can_commit || busy ? 'disabled' : ''}>
                ${busy ? '⏳ جاري الحفظ الذري...' : `✅ اعتماد وحفظ الدفعة (${sm.new + sm.update} سجل)`}
              </button>
            </div>
          </div>
        `;
      } else if (step === 3 && commitResult) {
        bodyHtml = `
          <div class="imp-card" style="text-align:center;padding:24px 16px;border-color:rgba(16,185,129,0.55);background:rgba(6,78,59,0.28);">
            <div style="font-size:40px;margin-bottom:8px;">🎉</div>
            <div style="font-size:18px;font-weight:800;color:#6EE7B7;">تم اعتماد الاستيراد الجماعي بنجاح</div>
            <div style="font-size:13px;color:#D1FAE5;margin-top:6px;">${esc(commitResult.message)}</div>
            <div class="imp-kpis" style="margin-top:16px;grid-template-columns:repeat(3,1fr);">
              <div class="imp-kpi k-new"><div class="v">${commitResult.inserted}</div><div class="l">تمت إضافتها</div></div>
              <div class="imp-kpi k-upd"><div class="v">${commitResult.updated}</div><div class="l">تم تحديثها</div></div>
              <div class="imp-kpi k-skp"><div class="v">${commitResult.skipped}</div><div class="l">تم تخطيها</div></div>
            </div>
          </div>
          <div class="imp-actions" style="justify-content:flex-end;">
            <button type="button" id="impDoneBtn" class="btn btn-primary">إغلاق وتحديث الشاشة</button>
          </div>
        `;
      }

      backdrop.innerHTML = `
        <div class="imp-modal" role="dialog" aria-modal="true" aria-label="مركز الاستيراد الذكي من Excel">
          <div class="imp-head">
            <div>
              <h3 class="imp-title">📤 مركز الاستيراد الذكي من Excel — ${esc(label)}</h3>
              <div class="imp-sub">فحص مسبق شامل + فرز شجري ذكي + حفظ ذري آمن بدون أخطاء</div>
            </div>
            <button type="button" id="impCloseX" class="btn btn-sm" ${busy ? 'disabled' : ''}>✕</button>
          </div>
          <div class="imp-steps">
            <div class="imp-step ${s1Cls}"><span class="imp-step-num">1</span><span>القالب ورفع الملف</span></div>
            <div class="imp-step ${s2Cls}"><span class="imp-step-num">2</span><span>الفحص المسبق والمعاينة</span></div>
            <div class="imp-step ${s3Cls}"><span class="imp-step-num">3</span><span>الاعتماد الذري النهائي</span></div>
          </div>
          ${bodyHtml}
        </div>
      `;

      bindEvents();
    }

    function bindEvents() {
      const closeX = document.getElementById('impCloseX');
      if (closeX) closeX.addEventListener('click', () => { if (!busy) close(); });
      const cancelBtn = document.getElementById('impCancelBtn');
      if (cancelBtn) cancelBtn.addEventListener('click', () => { if (!busy) close(); });
      const doneBtn = document.getElementById('impDoneBtn');
      if (doneBtn) doneBtn.addEventListener('click', () => close());

      if (step === 1) {
        const tplBtn = document.getElementById('impDownloadTplBtn');
        if (tplBtn) {
          tplBtn.addEventListener('click', async () => {
            try {
              await downloadBlobFromFetch(`/api/import/template/${encodeURIComponent(entity)}`, { method: 'GET' }, `template_${entity}.xlsx`);
              toast('تم تنزيل القالب الرسمي بنجاح.', 'success');
            } catch (err) {
              toast(err.message || 'تعذّر تنزيل القالب.', 'error');
            }
          });
        }

        backdrop.querySelectorAll('input[name="impDupMode"]').forEach((r) => {
          r.addEventListener('change', (e) => { dupMode = e.target.value; });
        });

        const dz = document.getElementById('impDropZone');
        const fi = document.getElementById('impFileInput');
        const handleFile = (f) => {
          if (!f) return;
          if (!f.name.toLowerCase().endsWith('.xlsx')) {
            toast('يُقبل فقط ملفات Excel الحديثة بامتداد (.xlsx).', 'error');
            return;
          }
          if (f.size > 10 * 1024 * 1024) {
            toast('حجم الملف يتجاوز 10 ميجابايت.', 'error');
            return;
          }
          selectedFile = f;
          render();
        };
        if (dz && fi) {
          dz.addEventListener('click', () => fi.click());
          fi.addEventListener('change', (e) => handleFile(e.target.files && e.target.files[0]));
          dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('dragover'); });
          dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
          dz.addEventListener('drop', (e) => {
            e.preventDefault();
            dz.classList.remove('dragover');
            handleFile(e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]);
          });
        }

        const prevBtn = document.getElementById('impPreviewBtn');
        if (prevBtn) {
          prevBtn.addEventListener('click', async () => {
            if (!selectedFile || busy) return;
            busy = true;
            render();
            try {
              const fd = new FormData();
              fd.append('file', selectedFile);
              fd.append('duplicate_mode', dupMode);
              const headers = {};
              const tk = csrfToken();
              if (tk) headers['X-CSRF-Token'] = tk;
              const res = await fetch(`/api/import/preview/${encodeURIComponent(entity)}`, {
                method: 'POST',
                credentials: 'same-origin',
                headers,
                body: fd,
              });
              const data = await res.json();
              if (!res.ok) throw new Error(data.detail || 'تعذّر فحص الملف.');
              previewData = data;
              statusFilter = data.summary && data.summary.error > 0 ? 'ERROR' : 'ALL';
              step = 2;
            } catch (err) {
              toast(err.message || 'تعذّر تحليل ملف Excel.', 'error');
            } finally {
              busy = false;
              render();
            }
          });
        }
      } else if (step === 2) {
        const backBtn = document.getElementById('impBackBtn');
        if (backBtn) backBtn.addEventListener('click', () => { step = 1; previewData = null; render(); });

        backdrop.querySelectorAll('.imp-flt-btn').forEach((b) => {
          b.addEventListener('click', () => { statusFilter = b.dataset.flt; render(); });
        });

        const errBtn = document.getElementById('impDownloadErrBtn');
        if (errBtn && previewData) {
          errBtn.addEventListener('click', async () => {
            try {
              const headers = { 'Content-Type': 'application/json' };
              const tk = csrfToken();
              if (tk) headers['X-CSRF-Token'] = tk;
              await downloadBlobFromFetch('/api/import/errors-xlsx', {
                method: 'POST',
                headers,
                body: JSON.stringify({ entity, error_rows: previewData.error_rows || [] }),
              }, `import_errors_${entity}.xlsx`);
              toast('تم تنزيل تقرير الأخطاء بنجاح.', 'success');
            } catch (err) {
              toast(err.message || 'تعذّر تنزيل ملف الأخطاء.', 'error');
            }
          });
        }

        const commitBtn = document.getElementById('impCommitBtn');
        if (commitBtn) {
          const doCommit = async () => {
            if (!selectedFile || busy) return;
            busy = true;
            render();
            try {
              const fd = new FormData();
              fd.append('file', selectedFile);
              fd.append('duplicate_mode', dupMode);
              const headers = {};
              const tk = csrfToken();
              if (tk) headers['X-CSRF-Token'] = tk;
              const res = await fetch(`/api/import/commit/${encodeURIComponent(entity)}`, {
                method: 'POST',
                credentials: 'same-origin',
                headers,
                body: fd,
              });
              const data = await res.json();
              if (!res.ok) throw new Error(data.detail || 'تعذّر اعتماد الاستيراد.');
              commitResult = data;
              step = 3;
              toast(data.message || 'تم الاستيراد بنجاح.', 'success');
              if (onCommitted) {
                try { await onCommitted(data); } catch (_) {}
              }
            } catch (err) {
              toast(err.message || 'تعذّر اعتماد الاستيراد.', 'error');
            } finally {
              busy = false;
              render();
            }
          };
          commitBtn.addEventListener('click', () => {
            if (window.withSubmitLock) {
              window.withSubmitLock(commitBtn, doCommit);
            } else {
              doCommit();
            }
          });
        }
      }
    }

    render();
  }

  window.BulkImportPro = { open };
})();
