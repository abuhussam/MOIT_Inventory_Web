(() => {
  'use strict';

  function toast(msg, type = 'ok') {
    if (window.showToast) window.showToast(msg, type);
    else console.warn(msg);
  }

  async function renderBackupRestore(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;

    async function load() {
      const info = await apiFetch('/api/backup/info');
      const list = info.backups || [];
      const preview = info.mode === 'demo';
      const createLabel = preview ? 'إنشاء ملخص معاينة' : 'إنشاء نسخة احتياطية فورية';
      const policy = info.policy || {};
      const warningText = {BACKUP_OVERDUE:'تجاوز موعد النسخ أو لا يوجد دليل تحقق',LOW_DISK_SPACE:'المساحة الحرة أقل من الحد المطلوب',EXTERNAL_COPY_NOT_CONFIRMED:'النسخة الخارجية غير مؤكدة',POLICY_UNAVAILABLE:'تعذر قراءة السياسة',SCHEDULE_INCOMPLETE_OR_FAILED:'آخر محاولة مجدولة غير مكتملة أو فاشلة',SCHEDULE_STATE_UNAVAILABLE:'تعذر قراءة سجل الجدولة'};
      const freqText = {daily:'يومية',weekly:'أسبوعية',monthly:'كل 30 يومًا'};
      const recovery = preview ? '' : `
        <div class="panel section-card" style="margin-bottom:16px;">
          <h3>حالة التعافي والنسخ المجدول</h3>
          <p>السياسة: ${policy.enabled ? 'مفعّلة محليًا — تحقق من مهمة Windows' : 'غير مفعّلة'} | التكرار: ${escapeHtml(freqText[policy.frequency] || 'غير محدد')}</p>
          <p>آخر تحقق مسجل: ${escapeHtml(policy.last_recorded_verification || 'غير متوفر')} — ليس فحصًا جديدًا أو إثبات استعادة.</p>
          <p>المساحة الحرة: ${Number.isFinite(policy.free_bytes) ? (policy.free_bytes / 1073741824).toFixed(2) + ' GB' : 'غير متوفرة'}</p>
          <p>الاحتفاظ: ${policy.retention ? escapeHtml(String(policy.retention.daily)+' يومية / '+String(policy.retention.weekly)+' أسبوعية / '+String(policy.retention.monthly)+' شهرية') : 'غير محدد'}؛ لا حذف تلقائي. مرشحات المراجعة: ${policy.retention?.review_candidates?.length ?? '—'}</p>
          <p>النسخة الخارجية: ${policy.external === 'RECORDED_MEDIA_PRESENT_UNVERIFIED' ? 'ملف موجود — لم تتحقق بصمته أو استقلال وسيطه' : 'غير مؤكدة'}</p>
          <p>آخر محاولة مجدولة: ${escapeHtml(policy.last_scheduled_attempt?.time || 'غير متوفرة')} ${escapeHtml(policy.last_scheduled_attempt?.status || '')}</p>
          ${(policy.warnings || []).map(w => `<p role="status" style="color:var(--amber);">${escapeHtml(warningText[w] || 'تنبيه يحتاج مراجعة')}</p>`).join('')}
        </div>`;


      container.innerHTML = `
        <div class="kpi-grid" style="margin-bottom:20px;">
          <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">الخادم</div><div class="kpi-value" style="font-size:20px;">${escapeHtml(info.server)}</div></div>
          <div class="panel kpi-card" style="--kpi-accent:var(--emerald);"><div class="kpi-label">قاعدة البيانات</div><div class="kpi-value" style="font-size:20px;">${escapeHtml(info.database)}</div></div>
          <div class="panel kpi-card" style="--kpi-accent:var(--amber);"><div class="kpi-label">نموذج الاسترداد</div><div class="kpi-value" style="font-size:20px;">${escapeHtml(info.recovery_model)}</div></div>
          <div class="panel kpi-card" style="--kpi-accent:var(--violet);"><div class="kpi-label">النسخ المتاحة</div><div class="kpi-value">${list.length}</div></div>
        </div>

        ${recovery}
        <div class="dash-grid">
          <div class="panel section-card">
            <div class="toolbar">
              <h3>إدارة النسخ الاحتياطية</h3>
              <div class="toolbar-group">
                ${item.can_add ? `<button id="createBkBtn" class="btn btn-primary">+ ${createLabel}</button>` : ''}
                ${item.can_print ? '<button id="dlSnapBtn" class="btn">تنزيل ملخص إحصائي (.json)</button>' : ''}
              </div>
            </div>
            <div style="font-size:12.5px;color:var(--muted);margin-bottom:14px;">مجلد الحفظ على الخادم: <code class="mono">${escapeHtml(info.backup_dir)}</code></div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>اسم الملف</th><th>الحجم (KB)</th><th>تاريخ الإنشاء</th><th>التحقق</th></tr></thead>
                <tbody>
                  ${list.map((b) => `
                    <tr>
                      <td class="mono">${escapeHtml(b.file_name)}</td>
                      <td class="mono">${b.size_kb ?? b.size_mb ?? '—'}</td>
                      <td class="mono">${escapeHtml(b.created_at)}</td>
                      <td>${preview ? 'ملخص معاينة' : b.verified === true ? 'تم التحقق' : 'لم يُفحص في هذه القائمة'}</td>
                    </tr>`).join('') || '<tr><td colspan="4" style="text-align:center;color:var(--muted);">لم يتم إنشاء نسخ احتياطية من الويب بعد</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>

          <div class="panel section-card" style="border-color:rgba(251, 113, 133, 0.35);">
            <h3 style="color:var(--rose);margin-bottom:10px;">بوابة الاستعادة المشدّدة (للمدير فقط)</h3>
            <p style="font-size:13.5px;color:var(--text-2);margin-bottom:16px;">تتطلب عملية الاستعادة وضع قاعدة البيانات في وضع <code>SINGLE_USER</code> واستبدال البيانات الحالية. يرجى كتابة <code>RESTORE</code> للتأكيد.</p>
            <form id="restoreForm">
              <div class="field"><label>مسار ملف النسخة الاحتياطية (.bak)</label><input id="rstPath" class="input mono" placeholder="C:\\Backups\\LocalInventoryDB.bak" required></div>
              <div class="field"><label>عبارة التأكيد الإلزامية (اكتب RESTORE)</label><input id="rstConfirm" class="input mono" placeholder="RESTORE" required></div>
              ${item.can_delete ? '<button type="submit" class="btn btn-danger" style="width:100%;">تنفيذ الاستعادة الآمنة</button>' : '<span class="pill pill-phase">ليس لديك صلاحية تنفيذ الاستعادة</span>'}
            </form>
          </div>
        </div>`;

      const cbBtn = document.getElementById('createBkBtn');
      if (cbBtn) cbBtn.addEventListener('click', async () => {
        cbBtn.disabled = true;
        try {
          const res = await apiFetch('/api/backup/create', { method: 'POST' });
          toast(`${preview ? 'تم إنشاء ملخص المعاينة' : 'تم إنشاء النسخة والتحقق منها'} — ${res.backup.file_name}`);
          load();
        } catch (err) {
          toast(err.message, 'error');
        } finally {
          cbBtn.disabled = false;
        }
      });

      const dlBtn = document.getElementById('dlSnapBtn');
      if (dlBtn) dlBtn.addEventListener('click', () => { window.location.href = '/api/backup/download-snapshot'; });

      const rForm = document.getElementById('restoreForm');
      if (rForm && item.can_delete) rForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch('/api/backup/restore', {
            method: 'POST',
            body: JSON.stringify({
              backup_path: document.getElementById('rstPath').value,
              confirm_phrase: document.getElementById('rstConfirm').value,
            }),
          });
          toast(res.message || 'تمت الاستعادة بنجاح');
          rForm.reset();
        } catch (err) {
          toast(err.message, 'error');
        }
      });
    }

    await load();
  }

  window.BackupUI = { render: renderBackupRestore };
})();
