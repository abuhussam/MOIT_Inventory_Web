(() => {
  'use strict';

  function toast(msg, type = 'ok') {
    if (window.showToast) window.showToast(msg, type);
    else console.warn(msg);
  }

  function openArchiveModal(title, bodyHtml, wide = true) {
    let backdrop = document.getElementById('arcModalBackdrop');
    if (!backdrop) {
      backdrop = document.createElement('div');
      backdrop.id = 'arcModalBackdrop';
      backdrop.className = 'modal-backdrop';
      document.body.appendChild(backdrop);
    }
    backdrop.innerHTML = `
      <div class="panel modal-box" style="${wide ? 'max-width:900px;max-height:90vh;overflow-y:auto;' : ''}">
        <div class="section-head" style="margin-bottom:14px;">
          <h3>${String(title || '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}</h3>
          <button id="arcModalClose" type="button" class="btn btn-ghost btn-sm">✕</button>
        </div>
        <div id="arcModalAlert" class="alert alert-error"></div>
        <div id="arcModalBody">${bodyHtml}</div>
      </div>`;
    backdrop.classList.add('open');
    const modalBody=backdrop.firstElementChild;
    let lifecycle;
    const close = () => {if(backdrop.firstElementChild!==modalBody)return;backdrop.classList.remove('open');lifecycle?.cleanup();};
    const closeBtn=document.getElementById('arcModalClose');
    lifecycle=window.GlassModalPro?.attachLegacy?.(backdrop,{close,protectDirty:true,closeButton:closeBtn});
    const requestClose=lifecycle?.requestClose||close;
    closeBtn.addEventListener('click', requestClose);
    backdrop.onclick = (e) => { if (e.target === backdrop) requestClose(); };
    return { close };
  }

  async function renderArchiveDMS(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    let activeFolderId = null;
    let search = ctx.record?.type === 'archive' ? String(ctx.record.code || '') : '';
    let confFilter = '';
    let viewMode = 'table';
    let page = 1;
    let pageSize = window.PagerPro ? window.PagerPro.getSavedSize('moit_ps_arc', 25) : 25;

    async function load() {
      const currentSearch = window.PagerPro?.searchCurrent?.(container, 'arcSearch');
      const [fRes, dRes] = await Promise.all([
        apiFetch('/api/archive/folders'),
        apiFetch(`/api/archive/documents?search=${encodeURIComponent(search)}&confidentiality=${encodeURIComponent(confFilter)}${activeFolderId ? '&folder_id=' + activeFolderId : ''}&page=${page}&page_size=${pageSize}`),
      ]);
      const folders = fRes.items || [];
      const docs = dRes.items || [];
      const totalCount = dRes.total_count ?? docs.length;
      const totalPages = dRes.total_pages ?? 1;
      page = dRes.page ?? page;

      if (currentSearch && !currentSearch()) return;
      const _fSnap = window.captureInputFocus ? window.captureInputFocus() : null;
      container.innerHTML = `
        <div class="dms-layout">
          <div class="panel section-card" style="padding:18px;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
              <h3 style="font-size:15.5px;">شجرة المجلدات</h3>
              ${item.can_add ? '<button id="newFolderBtn" class="btn btn-sm btn-primary">+ مجلد</button>' : ''}
            </div>
<div id="archiveFolderTreeBox"></div>
          </div>

          <div class="panel section-card">
            <div class="toolbar">
              <div class="toolbar-group">
                <input id="arcSearch" class="input" style="width:230px;" placeholder="بحث بالعنوان أو الرقم أو الجهة..." value="${escapeHtml(search)}">
                <select id="arcConf" class="select" style="width:140px;">
                  <option value="">كل الدرجات</option>
                  <option value="عادي" ${confFilter === 'عادي' ? 'selected' : ''}>عادي</option>
                  <option value="محدود" ${confFilter === 'محدود' ? 'selected' : ''}>محدود</option>
                  <option value="سري" ${confFilter === 'سري' ? 'selected' : ''}>سري</option>
                  <option value="سري للغاية" ${confFilter === 'سري للغاية' ? 'selected' : ''}>سري للغاية</option>
                </select>
              </div>
              <div class="toolbar-group">
                <button id="arcToggleViewBtn" type="button" class="btn">${viewMode === 'table' ? '🗂️ عرض بطاقات' : '📋 عرض جدول'}</button>
                ${item.can_add ? '<button id="newDocBtn" class="btn btn-primary">+ أرشفة وثيقة جديدة</button>' : ''}
              </div>
            </div>

            <div id="arcCardsGrid" class="arc-cards-grid" style="display:${viewMode === 'cards' ? 'grid' : 'none'};">
              ${docs.map((d) => {
                const cCls = (d.confidentiality === 'سري' || d.confidentiality === 'سري للغاية') ? 'pill-out' : d.confidentiality === 'محدود' ? 'pill-warn' : 'pill-ok';
                return `
                  <div class="arc-doc-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;">
                      <span class="mono" style="font-size:12px;color:#7DD3FC;font-weight:700;">${d.is_protected ? '🔒 ' : ''}${escapeHtml(d.document_no)}</span>
                      <span class="pill ${cCls}" style="font-size:11px;">${escapeHtml(d.confidentiality)}</span>
                    </div>
                    <div style="font-weight:800;font-size:14px;margin-bottom:4px;">${escapeHtml(d.title)}</div>
                    <div style="font-size:12px;color:var(--muted);margin-bottom:10px;">📁 ${escapeHtml(d.folder_path)} · ${escapeHtml(d.document_date)}</div>
                    <div class="action-btns">
                      ${d.primary_file_id ? `<button class="btn btn-sm btn-primary open-file" data-document-id="${d.document_id}" data-fid="${d.primary_file_id}" data-prot="${d.is_protected ? '1' : '0'}" data-title="${escapeHtml(d.title)}" data-ext="${escapeHtml(d.primary_file_ext || '')}" data-fname="${escapeHtml(d.primary_file_name || '')}">معاينة</button>` : ''}
                      ${item.can_edit ? `<button class="btn btn-sm btn-teal mv-doc" data-id="${d.document_id}" data-fid="${d.folder_id || ''}">نقل</button>` : ''}
                      ${item.can_edit ? `<button class="btn btn-sm btn-gold pwd-doc" data-id="${d.document_id}" data-prot="${d.is_protected ? '1' : '0'}">${d.is_protected ? 'تغيير القفل' : 'قفل'}</button>` : ''}
                    </div>
                  </div>`;
              }).join('') || '<div style="grid-column:1/-1;text-align:center;color:var(--muted);padding:24px;">لا توجد وثائق في هذا المجلد</div>'}
            </div>
            <div class="table-wrap" style="display:${viewMode === 'table' ? 'block' : 'none'};">
              <table>
                <thead><tr><th>رقم الوثيقة</th><th>العنوان</th><th>النوع</th><th>السرية</th><th>المجلد</th><th>التاريخ</th><th>إجراءات</th></tr></thead>
                <tbody>
                  ${docs.map((d) => {
                    const cCls = (d.confidentiality === 'سري' || d.confidentiality === 'سري للغاية') ? 'pill-out' : d.confidentiality === 'محدود' ? 'pill-warn' : 'pill-ok';
                    return `
                      <tr>
                        <td class="mono">${d.is_protected ? '🔒 ' : ''}${escapeHtml(d.document_no)}</td>
                        <td><strong>${escapeHtml(d.title)}</strong><div style="font-size:12px;color:var(--muted);">${escapeHtml(d.entity_name || '')}</div></td>
                        <td>${escapeHtml(d.document_type)}</td>
                        <td><span class="pill ${cCls}">${escapeHtml(d.confidentiality)}</span></td>
                        <td style="font-size:13px;">${escapeHtml(d.folder_path)}</td>
                        <td class="mono">${escapeHtml(d.document_date)}</td>
                        <td class="action-btns">
                          ${d.primary_file_id ? `<button class="btn btn-sm btn-primary open-file" data-document-id="${d.document_id}" data-fid="${d.primary_file_id}" data-prot="${d.is_protected ? '1' : '0'}" data-title="${escapeHtml(d.title)}" data-ext="${escapeHtml(d.primary_file_ext || '')}" data-fname="${escapeHtml(d.primary_file_name || '')}">معاينة</button>` : ''}
                          ${item.can_edit ? `<button class="btn btn-sm btn-teal mv-doc" data-id="${d.document_id}" data-fid="${d.folder_id || ''}">نقل</button>` : ''}
                          ${item.can_edit ? `<button class="btn btn-sm btn-gold pwd-doc" data-id="${d.document_id}" data-prot="${d.is_protected ? '1' : '0'}">${d.is_protected ? 'تغيير القفل' : 'قفل'}</button>` : ''}
                          ${item.can_delete ? `<button class="btn btn-sm btn-danger del-doc" data-id="${d.document_id}">حذف</button>` : ''}
                        </td>
                      </tr>`;
                  }).join('') || '<tr><td colspan="7" style="text-align:center;color:var(--muted);">لا توجد وثائق في هذا المجلد</td></tr>'}
                </tbody>
              </table>
            </div>
            <div id="arcPagerBox"></div>
          </div>
        </div>`;

      function openPasswordLockModal(title, isProtected, onSave) {
        const { close } = openArchiveModal(title, `
          <form id="pwdLockForm">
            <div class="field">
              <label>كلمة المرور الجديدة (مشفّرة)</label>
              <input id="plNewPwd" type="password" class="input" placeholder="أدخل كلمة المرور الجديدة..." autocomplete="new-password">
            </div>
            <div class="field">
              <label>تأكيد كلمة المرور</label>
              <input id="plConfirmPwd" type="password" class="input" placeholder="أعد إدخال كلمة المرور للتأكيد..." autocomplete="new-password">
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-top:16px;flex-wrap:wrap;">
              ${isProtected ? '<button type="button" id="plRemoveBtn" class="btn btn-danger">🔓 إزالة الحماية</button>' : '<span></span>'}
              <button type="submit" class="btn btn-primary">🔒 حفظ وتفعيل القفل</button>
            </div>
          </form>`, false);

        document.getElementById('pwdLockForm').addEventListener('submit', async (e) => {
          e.preventDefault();
          const p1 = document.getElementById('plNewPwd').value.trim();
          const p2 = document.getElementById('plConfirmPwd').value.trim();
          if (!p1) {
            toast('يرجى إدخال كلمة مرور غير فارغة (أو اضغط إزالة الحماية).', 'error');
            return;
          }
          if (p1 !== p2) {
            toast('كلمتا المرور غير متطابقتين، يرجى التأكد.', 'error');
            return;
          }
          await onSave(p1);
          close();
        });

        const remBtn = document.getElementById('plRemoveBtn');
        if (remBtn) {
          remBtn.addEventListener('click', async () => {
            await onSave(null);
            close();
          });
        }
      }

      const treeBox = document.getElementById('archiveFolderTreeBox');
      if (treeBox && window.TreePro) {
        window.TreePro.render(treeBox, {
          items: folders,
          idKey: 'folder_id',
          parentKey: 'parent_folder_id',
          labelKey: 'folder_name',
          activeId: activeFolderId,
          storageKey: 'moit_tree_archive_folders',
          isLockedFn: (f) => Boolean(f.is_protected),
          iconFn: (f, hasKids, expanded) => f.is_protected ? '🔐' : (hasKids ? (expanded ? '📂' : '📁') : '📁'),
          badgeFn: (f) => f.documents_count ?? 0,
          topNode: {
            label: 'كل الأرشيف',
            icon: '🌐',
            badge: totalCount,
            onClick: () => { activeFolderId = null; page = 1; load(); },
          },
          onSelect: async (f) => {
            if (f.is_protected) {
              if (window.openVaultUnlockModal) {
                const unlocked = await window.openVaultUnlockModal({
                  title: `فتح مجلد محمي — ${f.folder_name}`,
                  subtitle: 'تشفير خزنة المجلدات PBKDF2-SHA1 (100,000 دورة)',
                  onVerify: (pwd) => apiFetch(`/api/archive/folders/${f.folder_id}/unlock`, { method: 'POST', body: JSON.stringify({ password: pwd }) }),
                });
                if (!unlocked) return;
              }
            }
            activeFolderId = f.folder_id;
            page = 1;
            load();
          },
          actionsFn: (f) => item.can_edit ? [
            {
              label: f.is_protected ? '🔑' : '🔒',
              cls: 'act-gold',
              title: f.is_protected ? 'تغيير أو إزالة قفل المجلد' : 'قفل المجلد بكلمة مرور',
              onClick: () => openPasswordLockModal(
                `${f.is_protected ? 'تعديل قفل المجلد' : 'قفل المجلد'} — ${f.folder_name}`,
                Boolean(f.is_protected),
                async (newPwd) => {
                  await apiFetch(`/api/archive/folders/${f.folder_id}/password`, { method: 'PUT', body: JSON.stringify({ password: newPwd }) });
                  toast(newPwd ? 'تم تفعيل قفل المجلد بنجاح' : 'تمت إزالة قفل المجلد');
                  load();
                }
              ),
            },
          ] : [],
        });
      }

      const arcSearchEl = document.getElementById('arcSearch');
      const runArcSearch = window.PagerPro ? window.PagerPro.debounce((v) => { search = v; page = 1; load(); }, 300) : ((v) => { search = v; page = 1; load(); });
      window.PagerPro?.bindSearch ? window.PagerPro.bindSearch(arcSearchEl, runArcSearch) : arcSearchEl.addEventListener('input', (e) => runArcSearch(e.target.value));
      arcSearchEl.addEventListener('change', (e) => { search = e.target.value; page = 1; load(); });
      if (_fSnap && window.restoreInputFocus) window.restoreInputFocus(_fSnap);
      if (window.PagerPro) {
        window.PagerPro.render(document.getElementById('arcPagerBox'), {
          page, pageSize, totalCount, totalPages, storageKey: 'moit_ps_arc',
          onChange: (p, ps) => { page = p; pageSize = ps; load(); },
        });
      }
      document.getElementById('arcConf').addEventListener('change', (e) => { confFilter = e.target.value; page = 1; load(); });

      const nfBtn = document.getElementById('newFolderBtn');
      if (nfBtn) nfBtn.addEventListener('click', () => {
        const pOpts = ['<option value="">— مجلد رئيسي —</option>']
          .concat(folders.map((f) => `<option value="${f.folder_id}">${escapeHtml(f.folder_path)}</option>`)).join('');
        const { close } = openArchiveModal('إنشاء مجلد أرشيف جديد', `
          <form id="nfForm">
            <div class="field"><label>اسم المجلد</label><input id="nfName" class="input" required></div>
            <div class="field"><label>المجلد الأب</label><select id="nfParent" class="select">${pOpts}</select></div>
            <div class="field"><label>كلمة مرور الحماية (اختياري)</label><input id="nfPwd" type="password" class="input" placeholder="اتركه فارغاً لمجلد مفتوح"></div>
            <div style="display:flex;justify-content:flex-end;"><button type="submit" class="btn btn-primary">إنشاء المجلد</button></div>
          </form>`, false);
        document.getElementById('nfForm').addEventListener('submit', async (e) => {
          e.preventDefault();
          await apiFetch('/api/archive/folders', {
            method: 'POST',
            body: JSON.stringify({
              folder_name: document.getElementById('nfName').value,
              parent_folder_id: document.getElementById('nfParent').value ? Number(document.getElementById('nfParent').value) : null,
              password: document.getElementById('nfPwd').value || null,
            }),
          });
          close();
          toast('تم إنشاء مجلد الأرشيف بنجاح');
          load();
        });
      });

      const togViewBtn = document.getElementById('arcToggleViewBtn');
      if (togViewBtn) togViewBtn.addEventListener('click', () => { viewMode = viewMode === 'table' ? 'cards' : 'table'; load(); });

      // Drag & Drop files directly onto any folder in the futuristic tree
      if (item.can_add && treeBox) {
        treeBox.querySelectorAll('.ftree-node-row[data-nid]').forEach((row) => {
          row.addEventListener('dragover', (e) => { e.preventDefault(); row.classList.add('is-drop-target'); });
          row.addEventListener('dragleave', () => row.classList.remove('is-drop-target'));
          row.addEventListener('drop', (e) => {
            e.preventDefault();
            row.classList.remove('is-drop-target');
            const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
            if (!f) return;
            window.__moitDropFolderId = Number(row.dataset.nid);
            window.__moitDropFile = f;
            const btn = document.getElementById('newDocBtn');
            if (btn) btn.click();
          });
        });
      }

      const ndBtn = document.getElementById('newDocBtn');
      if (ndBtn) ndBtn.addEventListener('click', () => {
        const dropFid = window.__moitDropFolderId || activeFolderId;
        const dropFile = window.__moitDropFile || null;
        window.__moitDropFolderId = null;
        window.__moitDropFile = null;
        const fOpts = folders.map((f) => `<option value="${f.folder_id}" ${dropFid === f.folder_id ? 'selected' : ''}>${escapeHtml(f.folder_path)}</option>`).join('');
        const todayDoc = new Date().toISOString().slice(0, 10);
        const { close } = openArchiveModal('أرشفة وثيقة إلكترونية جديدة', `
          <form id="ndForm">
            <div class="form-grid-2">
              <div class="field"><label>عنوان الوثيقة</label><input id="ndTitle" class="input" value="${dropFile ? escapeHtml(dropFile.name.replace(/\.[^.]+$/, '')) : ''}" required></div>
              <div class="field"><label>تاريخ الوثيقة</label><input id="ndDate" type="date" class="input mono" value="${todayDoc}" required></div>
              <div class="field"><label>نوع الوثيقة</label><input id="ndType" list="ndTypeList" class="input" value="مذكرة رسمية" placeholder="اختر أو اكتب نوع الوثيقة"><datalist id="ndTypeList"><option value="مذكرة رسمية"><option value="قرار إداري"><option value="توجيه"><option value="محضر استلام"><option value="فاتورة توريد"><option value="عقد صيانة"><option value="خطاب رسمي"><option value="تقرير جرد"></datalist></div>
              <div class="field"><label>رقم المرجع</label><input id="ndRef" class="input mono"></div>
              <div class="field"><label>الجهة الصادرة / الواردة</label><input id="ndEntity" list="ndEntityList" class="input" placeholder="اختر أو اكتب اسم الجهة"><datalist id="ndEntityList">${Array.from(new Set((docs || []).map((d) => d.entity_name).filter(Boolean))).map((n) => `<option value="${escapeHtml(n)}">`).join('')}</datalist></div>
              <div class="field"><label>درجة السرية</label>
                <select id="ndConf" class="select"><option value="عادي">عادي</option><option value="محدود">محدود</option><option value="سري">سري</option><option value="سري للغاية">سري للغاية</option></select>
              </div>
              <div class="field"><label>المجلد</label><select id="ndFolder" class="select">${fOpts}</select></div>
              <div class="field"><label>كلمة مرور خاصة بالوثيقة (اختياري)</label><input id="ndPwd" type="password" class="input" placeholder="اتركه فارغاً لوثيقة عادية"></div>
            </div>
            <div class="field"><label>ملف الوثيقة (PDF أو صورة) <label class="btn btn-sm" style="cursor:pointer;margin-inline-start:8px;padding:2px 9px;">📷 تصوير بالكاميرا<input id="ndCamFile" type="file" accept="image/*" capture="environment" style="display:none;"></label></label><input id="ndFile" type="file" accept="image/*,.pdf,.doc,.docx,.xls,.xlsx" class="input">${dropFile ? `<div style="font-size:12px;color:#2DD4BF;margin-top:4px;">📎 تم إرفاق الملف المسحوب تلقائياً: ${escapeHtml(dropFile.name)}</div>` : ""}</div>
            <div style="display:flex;justify-content:flex-end;"><button type="submit" class="btn btn-primary">حفظ وأرشفة الوثيقة</button></div>
          </form>`);
        document.getElementById('ndForm').addEventListener('submit', async (e) => {
          e.preventDefault();
          const camF = document.getElementById('ndCamFile')?.files?.[0];
          const file = document.getElementById('ndFile').files[0] || camF || dropFile;
          if (!file) { if (window.showToast) window.showToast('يرجى اختيار ملف أو تصوير الوثيقة بالكاميرا.', 'error'); return; }
          const reader = new FileReader();
          reader.onload = async () => {
            const b64 = String(reader.result).split(',')[1];
            try {
              await apiFetch('/api/archive/documents', {
                method: 'POST',
                body: JSON.stringify({
                  title: document.getElementById('ndTitle').value,
                  document_date: document.getElementById('ndDate').value,
                  document_type: document.getElementById('ndType').value,
                  entity_name: document.getElementById('ndEntity').value,
                  reference_no: document.getElementById('ndRef').value,
                  folder_id: Number(document.getElementById('ndFolder').value),
                  confidentiality: document.getElementById('ndConf').value,
                  password: document.getElementById('ndPwd').value || null,
                  file_name: file.name,
                  content_base64: b64,
                }),
              });
              close();
              toast('تمت أرشفة الوثيقة بنجاح');
              load();
            } catch (err) {
              const al = document.getElementById('arcModalAlert');
              al.textContent = err.message;
              al.classList.add('show');
            }
          };
          reader.readAsDataURL(file);
        });
      });

      container.querySelectorAll('.open-file').forEach((b) => b.addEventListener('click', async () => {
        const url = `/api/archive/files/${Number(b.dataset.fid)}`;
        const unlock = (password) => apiFetch(`/api/archive/files/${Number(b.dataset.fid)}/unlock`, {
          method: 'POST', body: JSON.stringify({ password }),
        });
        if (b.dataset.prot === '1') {
          if (window.openVaultUnlockModal) {
            const accepted = await window.openVaultUnlockModal({
              title: `فك قفل الوثيقة — ${b.dataset.title}`,
              subtitle: 'أدخل كلمة المرور لفتح الوثيقة',
              onVerify: unlock,
            });
            if (!accepted) return;
          } else {
            const password = await window.openGlassPromptModal({ title: 'وثيقة محمية', label: 'كلمة مرور الوثيقة', inputType: 'password', minLength: 1 });
            if (!password) return;
            try { await unlock(password); } catch (err) { toast(err.message, 'error'); return; }
          }
        }
        openArchiveModal(`معاينة هولوغرافية آمنة (Zero-Temp) — ${b.dataset.title}`, `
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
            <span class="pill pill-ok"><span class="dot"></span> بث مباشر مشفّر — صفر ملفات مؤقتة</span>
            <a class="btn btn-sm btn-primary" href="${url}" target="_blank">فتح في نافذة مستقلة / طباعة</a>
          </div>
          <div class="fx-laser-frame">
            <div class="fx-laser-beam"></div>
            ${(() => {
              const ext = (b.dataset.ext || (b.dataset.fname && '.' + b.dataset.fname.split('.').pop()) || '.pdf').toLowerCase();
              if (['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.svg'].includes(ext)) {
                return `<div style="background:var(--surface-2);border:1px solid var(--border);padding:12px;border-radius:10px;text-align:center;"><img src="${url}" alt="${escapeHtml(b.dataset.title)}" style="max-width:100%;max-height:65vh;object-fit:contain;border-radius:8px;display:inline-block;"></div>`;
              }
              if (ext === '.pdf' || ext === '.txt' || ext === '.html') {
                return `<iframe src="${url}" style="width:100%;height:65vh;border:1px solid rgba(56,189,248,0.28);border-radius:10px;background:#0f172a;display:block;"></iframe>`;
              }
              return `<div style="padding:48px 20px;text-align:center;background:var(--surface-2);border-radius:10px;"><div style="font-size:40px;margin-bottom:10px;">📄</div><div style="font-weight:700;margin-bottom:8px;">${escapeHtml(b.dataset.fname || b.dataset.title)}</div><div style="font-size:13px;color:var(--muted);margin-bottom:16px;">هذا النوع من الملفات يُفتح أو يُنزّل مباشرة عبر المتصفح.</div><a class="btn btn-primary" href="${url}" target="_blank">فتح / تنزيل الملف الآن</a></div>`;
            })()}
          </div>
        `);
      }));

      container.querySelectorAll('.mv-doc').forEach((b) => b.addEventListener('click', () => {
        const fOpts = folders.map((f) => `<option value="${f.folder_id}" ${String(f.folder_id) === b.dataset.fid ? 'selected' : ''}>${escapeHtml(f.folder_path)}</option>`).join('');
        const { close } = openArchiveModal('نقل الوثيقة إلى مجلد آخر', `
          <form id="mvDocForm">
            <div class="field"><label>المجلد المستهدف</label><select id="mvTarget" class="select">${fOpts}</select></div>
            <div style="display:flex;justify-content:flex-end;"><button type="submit" class="btn btn-primary">تأكيد النقل</button></div>
          </form>`, false);
        document.getElementById('mvDocForm').addEventListener('submit', async (e) => {
          e.preventDefault();
          await apiFetch(`/api/archive/documents/${b.dataset.id}/move`, { method: 'PUT', body: JSON.stringify({ folder_id: Number(document.getElementById('mvTarget').value) }) });
          close();
          toast('تم نقل الوثيقة بنجاح');
          load();
        });
      }));

      container.querySelectorAll('.pwd-doc').forEach((b) => b.addEventListener('click', () => {
        const isProt = b.dataset.prot === '1';
        openPasswordLockModal(
          isProt ? 'تغيير أو إزالة قفل الوثيقة' : 'تفعيل قفل الوثيقة بكلمة مرور',
          isProt,
          async (newPwd) => {
            await apiFetch(`/api/archive/documents/${b.dataset.id}/password`, { method: 'PUT', body: JSON.stringify({ password: newPwd }) });
            toast(newPwd ? 'تم تفعيل وحفظ كلمة مرور الوثيقة بنجاح' : 'تمت إزالة الحماية عن الوثيقة');
            load();
          }
        );
      }));

      container.querySelectorAll('.del-doc').forEach((b) => b.addEventListener('click', async () => {
        if (!(await window.openGlassConfirmModal('هل تريد حذف هذه الوثيقة من الأرشيف؟'))) return;
        try {
          await apiFetch(`/api/archive/documents/${b.dataset.id}`, { method: 'DELETE' });
          toast('تم حذف الوثيقة');
          load();
        } catch (err) { toast(err.message, 'error'); }
      }));
    }
    await load();
    if (ctx.record?.type === 'archive' && container.isConnected) {
      const target = Array.from(container.querySelectorAll('.open-file')).find(b =>
        Number(b.dataset.documentId) === ctx.record.id && b.getClientRects().length);
      if (target) target.click();
      else if (window.showToast) window.showToast('الوثيقة المطلوبة غير متاحة للمعاينة ضمن النتائج الحالية.', 'error');
    }
  }

  async function renderArchiveReports(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    const data = await apiFetch('/api/archive/reports');
    const st = data.stats || {};
    container.innerHTML = `
      <div class="kpi-grid" style="margin-bottom:20px;">
        <div class="panel kpi-card" style="--kpi-accent:var(--primary);"><div class="kpi-label">إجمالي المجلدات</div><div class="kpi-value">${st.total_folders || 0}</div></div>
        <div class="panel kpi-card" style="--kpi-accent:var(--emerald);"><div class="kpi-label">الوثائق المؤرشفة</div><div class="kpi-value">${st.total_documents || 0}</div></div>
        <div class="panel kpi-card" style="--kpi-accent:var(--amber);"><div class="kpi-label">الوثائق المحمية بكلمة مرور</div><div class="kpi-value">${st.protected_documents || 0}</div></div>
        <div class="panel kpi-card" style="--kpi-accent:var(--violet);"><div class="kpi-label">حجم الملفات (KB)</div><div class="kpi-value">${st.total_size_kb || 0}</div></div>
      </div>
      <div class="dash-grid">
        <div class="panel section-card">
          <h3 style="margin-bottom:14px;">التوزيع البصري حسب المجلد ودرجة السرية</h3>
          <div id="arcFolderBars" style="margin-bottom:18px;"></div>
          <div id="arcConfDonut" style="margin-bottom:16px;"></div>
          <div class="table-wrap">
            <table><thead><tr><th>المجلد</th><th>عدد الوثائق</th></tr></thead>
            <tbody>${(data.by_folder || []).map((r) => `<tr><td>${escapeHtml(r.label)}</td><td class="mono">${r.count}</td></tr>`).join('')}</tbody></table>
          </div>
          <h4 style="margin:18px 0 8px;">حسب درجة السرية</h4>
          <div style="display:flex;gap:10px;flex-wrap:wrap;">
            ${(data.by_confidentiality || []).map((r) => `<span class="pill pill-transfer">${escapeHtml(r.label)}: ${r.count}</span>`).join('')}
          </div>
        </div>
        <div class="panel section-card">
          <h3 style="margin-bottom:14px;">سجل نشاط وفتح الوثائق</h3>
          <div class="audit-list">
            ${(data.audit_log || []).map((a) => `
              <div class="audit-item">
                <div class="audit-top"><strong>${escapeHtml(a.action_type)}</strong><span class="mono" style="font-size:11.5px;color:var(--muted);">${escapeHtml(a.performed_at)}</span></div>
                <div class="audit-desc">${escapeHtml(a.action_description)}</div>
                <div class="audit-meta">بواسطة: ${escapeHtml(a.performed_by)}</div>
              </div>`).join('') || '<div style="color:var(--muted);">لا توجد سجلات نشاط بعد.</div>'}
          </div>
        </div>
      </div>`;
    if (window.ChartsPro) {
      window.ChartsPro.renderHorizontalBars(document.getElementById('arcFolderBars'), data.by_folder || [], '#0EA5E9');
      const confColors = { 'عادي': '#10B981', 'محدود': '#F59E0B', 'سري': '#F43F5E', 'سري للغاية': '#8B5CF6' };
      window.ChartsPro.renderDonutChart(
        document.getElementById('arcConfDonut'),
        (data.by_confidentiality || []).map((c) => ({ label: c.label, value: c.count, color: confColors[c.label] || '#38BDF8' })),
        'وثيقة'
      );
    }
  }

  async function renderSecurityGroups(item, container, ctx) {
    const { apiFetch, escapeHtml } = ctx;
    async function load() {
      const [gRes, uRes] = await Promise.all([apiFetch('/api/archive/security-groups'), apiFetch('/api/master/users').catch(() => ({ items: [] }))]);
      const groups = gRes.items || [];
      const users = uRes.items || [];
      container.innerHTML = `
        <div class="panel section-card">
          <div class="toolbar">
            <span class="pill pill-transfer">مجموعات الأمان: ${groups.length}</span>
            ${item.can_add ? '<button id="addGrpBtn" class="btn btn-primary">+ مجموعة أمان جديدة</button>' : ''}
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>اسم المجموعة</th><th>الوصف</th><th>الأعضاء</th><th>إضافة عضو</th></tr></thead>
              <tbody>
                ${groups.map((g) => `
                  <tr>
                    <td><strong>${escapeHtml(g.group_name)}</strong></td>
                    <td>${escapeHtml(g.description)}</td>
                    <td>
                      <div style="display:flex;gap:6px;flex-wrap:wrap;">
                        ${(g.members || []).map((m) => `<span class="pill pill-ok">${escapeHtml(m.full_name)} <button type="button" class="btn-ghost rm-mem" data-gid="${g.group_id}" data-uid="${m.user_id}" style="border:0;cursor:pointer;color:inherit;">✕</button></span>`).join('') || '—'}
                      </div>
                    </td>
                    <td>
                      ${item.can_edit && users.length ? `
                        <div style="display:flex;gap:6px;">
                          <select class="select mem-sel" data-gid="${g.group_id}" style="width:160px;padding:6px;">${users.map((u) => `<option value="${u.user_id}">${escapeHtml(u.full_name)}</option>`).join('')}</select>
                          <button class="btn btn-sm add-mem" data-gid="${g.group_id}">+ إضافة</button>
                        </div>` : '—'}
                    </td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </div>`;

      const addBtn = document.getElementById('addGrpBtn');
      if (addBtn) addBtn.addEventListener('click', () => {
        const { close } = openArchiveModal('إنشاء مجموعة أمان أرشيف', `
          <form id="grpForm">
            <div class="field"><label>اسم المجموعة</label><input id="gName" class="input" required></div>
            <div class="field"><label>الوصف</label><input id="gDesc" class="input"></div>
            <div style="display:flex;justify-content:flex-end;"><button type="submit" class="btn btn-primary">حفظ المجموعة</button></div>
          </form>`, false);
        document.getElementById('grpForm').addEventListener('submit', async (e) => {
          e.preventDefault();
          await apiFetch('/api/archive/security-groups', { method: 'POST', body: JSON.stringify({ group_name: document.getElementById('gName').value, description: document.getElementById('gDesc').value }) });
          close();
          toast('تم إنشاء المجموعة الأمنية');
          load();
        });
      });

      container.querySelectorAll('.add-mem').forEach((b) => b.addEventListener('click', async () => {
        const gid = Number(b.dataset.gid);
        const uid = Number(container.querySelector(`.mem-sel[data-gid="${gid}"]`).value);
        await apiFetch(`/api/archive/security-groups/${gid}/members`, { method: 'POST', body: JSON.stringify({ user_id: uid }) });
        toast('تمت إضافة العضو للمجموعة');
        load();
      }));

      container.querySelectorAll('.rm-mem').forEach((b) => b.addEventListener('click', async () => {
        await apiFetch(`/api/archive/security-groups/${b.dataset.gid}/members/${b.dataset.uid}`, { method: 'DELETE' });
        toast('تمت إزالة العضو');
        load();
      }));
    }
    await load();
  }

  window.ArchiveUI = {
    async render(item, container, ctx) {
      if (item.screen_name === 'Archive') return renderArchiveDMS(item, container, ctx);
      if (item.screen_name === 'ArchiveReports') return renderArchiveReports(item, container, ctx);
      if (item.screen_name === 'ArchiveSecurityGroups') return renderSecurityGroups(item, container, ctx);
    },
  };
})();
