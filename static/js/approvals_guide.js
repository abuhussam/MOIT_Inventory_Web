/**
 * v19.0 Phase 5 — Optional Dual Approval (Maker-Checker) Center & Simplified Accountant Guide UI
 * Screens: ApprovalsCenter, AccountantGuide
 */
(function () {
  'use strict';

  function fmtNum(v) {
    return Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function statusBadge(st) {
    const map = {
      PENDING: ['بانتظار الاعتماد', 'badge-warn'],
      APPROVED: ['معتمد ومرحّل', 'badge-success'],
      REJECTED: ['مرفوض', 'badge-danger'],
    };
    const [lbl, cls] = map[st] || [st || '—', 'badge-muted'];
    return `<span class="badge ${cls}">${lbl}</span>`;
  }

  async function renderApprovalsCenter(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let statusFilter = 'PENDING';

    container.innerHTML = `
      <div class="glass-card" id="approvalsCenterRoot" style="padding:18px;margin-bottom:16px;">
        <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;margin-bottom:16px;">
          <div>
            <h3 style="margin:0 0 4px 0;font-size:18px;">مركز الاعتماد المزدوج (Maker-Checker)</h3>
            <div style="font-size:12.5px;color:var(--muted);">مراجعة واعتماد القيود والمستندات الخاضعة لفصل المهام — لا يجوز لمنشئ الطلب اعتماد طلبه بنفسه</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button id="aprFilterPending" class="btn btn-primary" type="button">بانتظار الاعتماد</button>
            <button id="aprFilterApproved" class="btn btn-secondary" type="button">المعتمدة</button>
            <button id="aprFilterRejected" class="btn btn-secondary" type="button">المرفوضة</button>
            <button id="aprFilterAll" class="btn btn-secondary" type="button">الكل</button>
          </div>
        </div>
        <div id="approvalsBody"><div style="padding:20px;text-align:center;color:var(--muted);">جاري تحميل طلبات الاعتماد...</div></div>
      </div>
    `;

    async function loadList() {
      const body = document.getElementById('approvalsBody');
      const url = statusFilter ? `/api/approvals?status=${encodeURIComponent(statusFilter)}` : '/api/approvals';
      try {
        const res = await apiFetch(url);
        const items = res.items || [];
        const s = res.summary || {};

        const rows = items.length
          ? items.map((r) => `
              <tr>
                <td class="mono" style="font-weight:700;">${escapeHtml(r.request_no)}</td>
                <td class="mono">${escapeHtml(r.document_no || '—')}</td>
                <td>${escapeHtml(r.summary_ar)}</td>
                <td class="mono" style="font-weight:700;">${fmtNum(r.amount_base)}</td>
                <td>${statusBadge(r.status)}</td>
                <td class="mono">${escapeHtml(r.maker_at || '')}</td>
                <td>
                  ${r.status === 'PENDING' && item.can_edit === true
                    ? `<div style="display:flex;gap:6px;flex-wrap:wrap;">
                         <button class="btn btn-primary btn-sm apr-approve-btn" data-id="${r.request_id}" type="button">اعتماد وترحيل</button>
                         <button class="btn btn-secondary btn-sm apr-reject-btn" data-id="${r.request_id}" type="button">رفض</button>
                       </div>`
                    : `<span style="font-size:12px;color:var(--muted);">${escapeHtml(r.decision_note || '—')}</span>`
                  }
                </td>
              </tr>
            `).join('')
          : `<tr><td colspan="7" style="text-align:center;color:var(--muted);padding:18px;">لا توجد طلبات في هذا التصنيف حاليًا.</td></tr>`;

        body.innerHTML = `
          <div style="display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between;padding:10px 14px;border-radius:10px;background:var(--surface-soft, rgba(148,163,184,0.08));margin-bottom:14px;font-size:13px;">
            <div><strong>حالة الاعتماد المزدوج:</strong> ${s.mod_maker_checker ? 'مفعّل' : 'معطّل (يمكن تفعيله من إعدادات المنشأة)'}</div>
            <div><strong>عتبة المبلغ:</strong> <span class="mono">${fmtNum(s.maker_checker_threshold)}</span> &nbsp;|&nbsp; <strong>المعلّقة:</strong> <span class="mono">${s.pending_count || 0}</span></div>
          </div>
          <div style="overflow-x:auto;">
            <table class="table" style="width:100%;">
              <thead>
                <tr><th>رقم الطلب</th><th>المستند</th><th>الملخص</th><th>المبلغ</th><th>الحالة</th><th>تاريخ الإنشاء</th><th>الإجراء</th></tr>
              </thead>
              <tbody>${rows}</tbody>
            </table>
          </div>
        `;

        body.querySelectorAll('.apr-approve-btn').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const rid = Number(btn.dataset.id);
            const ok = window.GlassModalPro && window.GlassModalPro.askConfirm
              ? await window.GlassModalPro.askConfirm({
                  title: 'تأكيد الاعتماد المزدوج',
                  message: 'سيتم اعتماد الطلب وترحيل المستند المرتبط نهائيًا في الأستاذ العام. هل تريد المتابعة؟',
                  confirmText: 'اعتماد وترحيل',
                  cancelText: 'إلغاء',
                })
              : true;
            if (!ok) return;
            try {
              await apiFetch(`/api/approvals/${rid}/approve`, {
                method: 'POST',
                body: JSON.stringify({ decision_note: 'تمت المراجعة والاعتماد' }),
              });
              if (window.showToast) window.showToast('تم اعتماد الطلب وترحيل المستند بنجاح.', 'success');
              await loadList();
            } catch (err) {
              if (window.showToast) window.showToast(err.message || 'تعذّر اعتماد الطلب.', 'error');
            }
          });
        });

        body.querySelectorAll('.apr-reject-btn').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const rid = Number(btn.dataset.id);
            const ok = window.GlassModalPro && window.GlassModalPro.askConfirm
              ? await window.GlassModalPro.askConfirm({
                  title: 'تأكيد رفض الطلب',
                  message: 'سيتم رفض الطلب وإبقاء المستند كمسودة دون ترحيل. هل تريد المتابعة؟',
                  confirmText: 'تأكيد الرفض',
                  cancelText: 'إلغاء',
                })
              : true;
            if (!ok) return;
            try {
              await apiFetch(`/api/approvals/${rid}/reject`, {
                method: 'POST',
                body: JSON.stringify({ decision_note: 'مرفوض من المراجع — يرجى التصحيح وإعادة الإرسال' }),
              });
              if (window.showToast) window.showToast('تم رفض الطلب.', 'info');
              await loadList();
            } catch (err) {
              if (window.showToast) window.showToast(err.message || 'تعذّر رفض الطلب.', 'error');
            }
          });
        });
      } catch (err) {
        body.innerHTML = `<div style="padding:16px;color:var(--danger, #ef4444);">تعذّر تحميل الطلبات: ${escapeHtml(err.message || String(err))}</div>`;
      }
    }

    const filterBtns = [
      ['aprFilterPending', 'PENDING'],
      ['aprFilterApproved', 'APPROVED'],
      ['aprFilterRejected', 'REJECTED'],
      ['aprFilterAll', ''],
    ];
    filterBtns.forEach(([id, val]) => {
      document.getElementById(id).addEventListener('click', () => {
        statusFilter = val;
        filterBtns.forEach(([bid, bval]) => {
          document.getElementById(bid).className = bval === statusFilter ? 'btn btn-primary' : 'btn btn-secondary';
        });
        loadList();
      });
    });

    await loadList();
  }

  async function renderAccountantGuide(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    container.innerHTML = `<div class="glass-card" id="accountantGuideRoot" style="padding:18px;"><div style="text-align:center;color:var(--muted);padding:20px;">جاري تحميل دليل تشغيل المحاسب المبسط...</div></div>`;
    try {
      const g = await apiFetch('/api/approvals/guide');
      const flags = g.active_flags || {};
      const sectionsHtml = (g.sections || []).map((sec) => {
        const isOn = sec.module_flag === null || Boolean(flags[sec.module_flag]);
        const badge = sec.module_flag === null
          ? `<span class="badge badge-info">أساسي</span>`
          : (isOn ? `<span class="badge badge-success">مفعّل في منشأتك</span>` : `<span class="badge badge-muted">معطّل حاليًا</span>`);
        const steps = (sec.steps || []).map((st) => `<li style="margin-bottom:6px;line-height:1.7;">${escapeHtml(st)}</li>`).join('');
        return `
          <div class="glass-card" style="padding:16px;margin-bottom:12px;">
            <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin-bottom:10px;">
              <h4 style="margin:0;font-size:15.5px;">${escapeHtml(sec.title)}</h4>
              ${badge}
            </div>
            <ul style="margin:0;padding-inline-start:20px;font-size:13.5px;">${steps}</ul>
          </div>
        `;
      }).join('');

      document.getElementById('accountantGuideRoot').innerHTML = `
        <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;margin-bottom:16px;">
          <div>
            <h3 style="margin:0 0 4px 0;font-size:18px;">دليل تشغيل المحاسب المبسط (${escapeHtml(g.version || 'v19.0')})</h3>
            <div style="font-size:12.5px;color:var(--muted);">مرجع عملي خطوة بخطوة مخصص تلقائيًا لإعدادات منشأتك: <strong>${escapeHtml(g.organization_name || '')}</strong> (القالب: ${escapeHtml(g.active_preset || '')})</div>
          </div>
          ${item.can_print === true ? '<button id="guidePrintBtn" class="btn btn-primary" type="button">طباعة الدليل</button>' : ''}
        </div>
        ${sectionsHtml}
      `;

      document.getElementById('guidePrintBtn')?.addEventListener('click', () => {
        if (window.ErpPrintPro && typeof window.ErpPrintPro.printElement === 'function') {
          window.ErpPrintPro.printElement(document.getElementById('accountantGuideRoot'), 'دليل تشغيل المحاسب المبسط');
        } else {
          window.showToast?.('تعذرت تهيئة الطباعة. أعد تحميل الصفحة.');
        }
      });
    } catch (err) {
      document.getElementById('accountantGuideRoot').innerHTML = `<div style="color:var(--danger, #ef4444);padding:16px;">تعذّر تحميل الدليل: ${escapeHtml(err.message || String(err))}</div>`;
    }
  }

  window.ApprovalsCenterUI = {
    canHandle(screenName) { return screenName === 'ApprovalsCenter'; },
    async render(item, container, ctx) { await renderApprovalsCenter(item, container, ctx); },
  };

  window.AccountantGuideUI = {
    canHandle(screenName) { return screenName === 'AccountantGuide'; },
    async render(item, container, ctx) { await renderAccountantGuide(item, container, ctx); },
  };
})();
