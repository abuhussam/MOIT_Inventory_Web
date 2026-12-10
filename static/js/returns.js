/**
 * v19.0 Phase 3 — Partial Sales & Purchase Returns UI
 * Screen: PartialReturns
 */
(function () {
  'use strict';

  function fmtNum(v) {
    return Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  async function renderPartialReturns(item, container, ctx) {
    const { apiFetch, escapeHtml, actorId } = ctx;
    let activeTab = 'sales';
    let busy = false;
    let viewSequence = 0;
    const pendingKey = 'moit.returns.pending.v193.' + String(actorId);
    const toast = (message, type) => window.showToast?.(message, type);
    function readPending() {
      if (!Number.isInteger(Number(actorId)) || Number(actorId) <= 0) throw Error('تعذر تحديد المستخدم.');
      const raw = sessionStorage.getItem(pendingKey);
      if (!raw) return null;
      const v = JSON.parse(raw);
      if (!v || !['sales','purchases','distributed-sales'].includes(v.kind) || !Number.isInteger(v.invoice_id) || v.invoice_id <= 0 ||
          !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v.request_id)) throw Error('تعذر التحقق من معرف المرتجع السابق.');
      return v;
    }
    function rememberPending(v) {
      const previous = readPending();
      if (previous && previous.request_id !== v.request_id) throw Error('يوجد مرتجع سابق غير مؤكد.');
      sessionStorage.setItem(pendingKey, JSON.stringify(v));
      if (readPending()?.request_id !== v.request_id) throw Error('تعذر حفظ معرف العملية.');
    }
    function clearPending(v) {
      if (readPending()?.request_id === v.request_id) sessionStorage.removeItem(pendingKey);
    }
    function confirmed(v) {
      return v && v.status === 'POSTED' && (Number(v.return_id)>0 || (typeof v.batch_id==='string' && Array.isArray(v.documents) && v.documents.length>=2 && v.documents.every(d=>Number(d.return_id)>0&&d.status==='POSTED')));
    }
    async function recoverPending() {
      if (busy) return;
      busy = true;
      try {
        const pending = readPending();
        if (!pending) return;
        const result = await apiFetch(`/api/returns/${pending.kind}/request-status/${encodeURIComponent(pending.request_id)}`);
        if (result.state === 'COMMITTED' && confirmed(result.item)) {
          clearPending(pending);
          toast('تم العثور على المرتجع المرحل سابقاً. لم يتم تكرار الترحيل.', 'success');
        } else {
          toast('نتيجة المرتجع غير مؤكدة. أعد إدخال نفس بيانات الفاتورة الأصلية باستخدام المعرف المحفوظ فقط.', 'warning');
        }
      } catch (err) {
        toast(err.message || 'تعذر التحقق من حالة المرتجع.', 'error');
      } finally {
        busy = false;
        if (container.isConnected && container.querySelector('#partialReturnsRoot')) await loadTab();
      }
    }

    container.innerHTML = `
      <div class="glass-card" id="partialReturnsRoot" style="padding:18px;margin-bottom:16px;">
        <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;margin-bottom:16px;">
          <div>
            <h3 style="margin:0 0 4px 0;font-size:18px;">المرتجعات الجزئية والكلية (مبيعات ومشتريات)</h3>
            <div style="font-size:12.5px;color:var(--muted);">إصدار إشعارات دائنة/مدينة مع عكس آلي للضريبة والمخزون ومتوسط التكلفة المرجح (WAC) ومنع تجاوز الكمية</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button id="retTabSales" class="btn btn-primary" type="button">مرتجعات المبيعات (إشعار دائن)</button>
            <button id="retTabPurchases" class="btn btn-secondary" type="button">مرتجعات المشتريات (إشعار مدين)</button>
          </div>
        </div>
        <div id="retPendingArea" role="status" aria-live="polite"></div>
        <div id="retBuilderArea" style="margin-bottom:18px;"></div>
        <div id="retHistoryArea"></div>
      </div>
    `;

    async function loadTab() {
      const sequence = ++viewSequence;
      const pendingArea = container.querySelector('#retPendingArea');
      try {
        const pending = readPending();
        pendingArea.textContent = '';
        if (pending) {
          pendingArea.textContent = 'يوجد مرتجع غير مؤكد للفاتورة رقم ' + pending.invoice_id + '. تحقق من حالته أو أعد إدخال نفس البيانات دون تغيير.';
          const check = document.createElement('button');
          check.id = 'retCheckPending';
          check.type = 'button';
          check.className = 'btn btn-secondary';
          check.textContent = 'التحقق من حالة المرتجع';
          check.addEventListener('click', recoverPending);
          pendingArea.appendChild(check);
        }
      } catch (err) { pendingArea.textContent = err.message; }
      const btnS = document.getElementById('retTabSales');
      const btnP = document.getElementById('retTabPurchases');
      if (btnS && btnP) {
        btnS.className = activeTab === 'sales' ? 'btn btn-primary' : 'btn btn-secondary';
        btnP.className = activeTab === 'purchases' ? 'btn btn-primary' : 'btn btn-secondary';
      }
      const builder = document.getElementById('retBuilderArea');
      const history = document.getElementById('retHistoryArea');
      history.innerHTML = `<div style="padding:16px;text-align:center;color:var(--muted);">جاري تحميل سجل المرتجعات...</div>`;

      const isSales = activeTab === 'sales';
      const invEndpoint = isSales ? '/api/sales/invoices?status=POSTED&page_size=50' : '/api/purchasing/invoices?status=POSTED&page_size=50';
      const retEndpoint = isSales ? '/api/returns/sales' : '/api/returns/purchases';

      try {
        const [invRes, retRes] = await Promise.all([apiFetch(invEndpoint), apiFetch(retEndpoint)]);
        if (sequence !== viewSequence || !container.querySelector('#partialReturnsRoot')) return;
        const invs = invRes.items || [];
        const rets = retRes.items || [];

        const invOptions = invs.length
          ? invs.map((x) => `<option value="${x.invoice_id}">${escapeHtml(x.invoice_no)} — ${escapeHtml(isSales ? (x.customer_name || '') : (x.supplier_name || ''))} (${fmtNum(x.net_total_base)})</option>`).join('')
          : `<option value="">لا توجد فواتير مرحّلة</option>`;

        builder.innerHTML = `
          <div class="glass-card" style="padding:14px;background:var(--surface-soft, rgba(148,163,184,0.06));">
            <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end;">
              <div style="flex:1;min-width:220px;">
                <label style="display:block;font-size:12px;color:var(--muted);margin-bottom:4px;">${isSales ? 'اختر فاتورة المبيعات الأصلية' : 'اختر فاتورة المشتريات الأصلية'}</label>
                <select id="retOrigInvSelect" class="input" style="width:100%;">${invOptions}</select>
              </div>
              <div style="min-width:160px;">
                <label style="display:block;font-size:12px;color:var(--muted);margin-bottom:4px;">طريقة التسوية</label>
                <select id="retRefundType" class="input" style="width:100%;">
                  <option value="${isSales ? 'CREDIT_NOTE' : 'DEBIT_NOTE'}">${isSales ? 'إشعار دائن على حساب العميل' : 'إشعار مدين على حساب المورد'}</option>
                  <option value="CASH">استرداد نقدي (صندوق)</option>
                  <option value="BANK">استرداد بنكي</option>
                </select>
              </div>
              <button id="retLoadLinesBtn" class="btn btn-secondary" type="button">عرض البنود القابلة للإرجاع</button>
            </div>
            <div id="retEligibleLinesBox" style="margin-top:12px;"></div>
          </div>
        `;

        container.querySelector('#retOrigInvSelect').addEventListener('change', () => {
          container.querySelector('#retEligibleLinesBox').textContent = '';
        });
        document.getElementById('retLoadLinesBtn').addEventListener('click', async () => {
          if (busy || sequence !== viewSequence) return;
          const invId = Number(document.getElementById('retOrigInvSelect').value || 0);
          const box = document.getElementById('retEligibleLinesBox');
          if (!invId) {
            box.innerHTML = `<div style="color:var(--muted);font-size:13px;">يرجى اختيار فاتورة أولًا.</div>`;
            return;
          }
          box.innerHTML = `<div style="color:var(--muted);font-size:13px;">جاري فحص الكميات المتبقية القابلة للإرجاع...</div>`;
          try {
            const elig = await apiFetch(`/api/returns/${isSales ? 'sales' : 'purchases'}/eligible/${invId}`);
            if (sequence !== viewSequence || !box.isConnected || Number(container.querySelector('#retOrigInvSelect')?.value) !== invId) return;
            const tenders=isSales&&elig.payment_type==='MIXED'?(elig.payments||[]):[];
            const isMixed=isSales&&elig.payment_type==='MIXED';
            const methodLabel=m=>({CASH:'نقدي',BANK:'بنكي',CREDIT:'إشعار دائن'})[m]||m;
            if(isMixed&&!tenders.length)throw Error('لا توجد أدلة تخصيص أصلية؛ يلزم التدقيق.');
            const rows = (elig.lines || []).map((ln) => `
              <tr>
                <td>${escapeHtml(ln.item_name)}</td>
                <td class="mono">${fmtNum(ln.original_quantity)}</td>
                <td class="mono">${fmtNum(ln.already_returned_quantity)}</td>
                <td class="mono" style="font-weight:700;">${fmtNum(ln.remaining_quantity)}</td>
                ${isMixed?tenders.map((p,i)=>`<td><input type="number" step="0.001" min="0" max="${ln.remaining_quantity}" value="0" class="input ret-qty-input" data-tender="${i}" data-orig-line="${ln.original_line_id}" aria-label="كمية ${escapeHtml(methodLabel(p.method))}" style="width:100px;"></td>`).join(''):`<td><input type="number" step="0.001" min="0" max="${ln.remaining_quantity}" value="0" class="input ret-qty-input" data-orig-line="${ln.original_line_id}" style="width:110px;"></td>`}
              </tr>
            `).join('');

            box.innerHTML = `
              ${isMixed?'<p>حدد كمية كل وسيلة من وسائل الدفع الأصلية. المبلغ الظاهر هو التخصيص الأصلي وليس المتاح للرد؛ الخادم يتحقق من السقف والكمية والتسويات. التوزيع يسجل مستندات مترابطة ذريًا دون تأكيد مصرفي.</p>':''}
              <div style="overflow-x:auto;margin-bottom:10px;">
                <table class="table" style="width:100%;">
                  <thead><tr><th>الصنف</th><th>الكمية الأصلية</th><th>مرتجع سابقًا</th><th>المتبقي للإرجاع</th>${isMixed?tenders.map(p=>`<th>${escapeHtml(methodLabel(p.method))}<div>جهة #${escapeHtml(String(p.target_id))} — أصلي ${escapeHtml(String(p.amount_base))}</div></th>`).join(''):'<th>كمية المرتجع الآن</th>'}</tr></thead>
                  <tbody>${rows}</tbody>
                </table>
              </div>
              <details style="margin-bottom:10px;"><summary>التشغيلات المرتجعة فعلياً (للأصناف المفعلة)</summary>
                <p>حدد التشغيل الأصلي والكمية الأساسية؛ في الدفع المختلط حدد جهة التسوية لكل تشغيل. لا يُفترض رمز التشغيل تلقائياً.</p>
                <div class="table-wrap"><table><thead><tr><th>الصنف</th><th>التشغيل (فارغ للمجهول)</th><th>الكمية الأساسية</th><th>التخصيص</th><th></th></tr></thead><tbody id="retLotRows"></tbody></table></div>
                <button id="retLotAdd" type="button" class="btn btn-sm">إضافة تشغيل مرتجع</button>
              </details>
              <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;">
                <input id="retReasonInput" class="input" type="text" placeholder="سبب المرتجع (اختياري)" style="flex:1;min-width:200px;">
                <button id="retSubmitBtn" class="btn btn-primary" type="button">ترحيل المرتجع وعكس القيد</button>
              </div>
            `;

            box.querySelector('#retLotAdd').onclick=()=>{
              const tbody=box.querySelector('#retLotRows');
              if(tbody.children.length>=200)return;
              const row=document.createElement('tr');
              row.innerHTML='<td><select class="input" aria-label="الصنف"></select></td><td><input class="input" maxlength="100" aria-label="التشغيل"></td><td><input class="input mono" inputmode="decimal" maxlength="20" aria-label="الكمية الأساسية"></td><td><select class="input" aria-label="التخصيص"></select></td><td><button class="btn btn-sm" type="button">حذف</button></td>';
              const [item,method]=row.querySelectorAll('select');
              const unique=new Map((elig.lines||[]).map(l=>[l.item_id,l.item_name]));
              for(const [id,name] of unique)item.add(new Option(name,id));
              if(isMixed)tenders.forEach((p,i)=>method.add(new Option(methodLabel(p.method),i)));
              else{method.add(new Option('تسوية المرتجع','0'));method.disabled=true;}
              row.querySelector('button').onclick=()=>row.remove();tbody.appendChild(row);
            };
            document.getElementById('retSubmitBtn').addEventListener('click', async () => {
              if (busy || sequence !== viewSequence || !box.isConnected ||
                  Number(container.querySelector('#retOrigInvSelect')?.value) !== invId) return;
              const button = box.querySelector('#retSubmitBtn');
              const inputs = [...box.querySelectorAll('.ret-qty-input')];
              if (inputs.some(inp => !inp.checkValidity() || inp.value.trim() === '')) {
                toast('صحح الكميات المدخلة أولاً.', 'warning');
                return;
              }
              const lines = inputs.filter(inp => Number(inp.value) > 0)
                .map(inp => ({ original_line_id: Number(inp.dataset.origLine), quantity: inp.value }));
              if (!lines.length) { toast('أدخل كمية مرتجعة أكبر من صفر.', 'warning'); return; }
              const lotRows=Array.from(box.querySelectorAll('#retLotRows tr')).map(tr=>{
                const [item,code,qty,method]=tr.querySelectorAll('select,input');
                return {item_id:Number(item.value),batch_code:code.value.trim()||null,quantity:qty.value.trim(),tender:Number(method.value)};
              });
              if(lotRows.some(r=>!r.item_id||!/^\d{1,14}(\.\d{1,3})?$/.test(r.quantity)||!/[1-9]/.test(r.quantity))){
                toast('صحح كميات التشغيلات الأساسية أولاً.','warning');return;
              }
              const parts=isMixed?tenders.map((p,i)=>({refund_type:p.method==='CREDIT'?'CREDIT_NOTE':p.method,cash_box_id:p.method==='CASH'?p.target_id:null,bank_account_id:p.method==='BANK'?p.target_id:null,lines:inputs.filter(inp=>Number(inp.value)>0&&Number(inp.dataset.tender)===i).map(inp=>({original_line_id:Number(inp.dataset.origLine),quantity:inp.value}))})).filter(p=>p.lines.length):[];
              if(isMixed){
                for(const r of lotRows){
                  const p=tenders[r.tender],method=p?.method==='CREDIT'?'CREDIT_NOTE':p?.method;
                  const part=parts.find(x=>x.refund_type===method&&(method!=='CASH'||x.cash_box_id===p.target_id)&&(method!=='BANK'||x.bank_account_id===p.target_id));
                  if(!part){toast('التشغيل المرتجع يتطلب كمية في جهة التسوية المحددة.','warning');return;}
                  (part.lot_returns ||= []).push({item_id:r.item_id,batch_code:r.batch_code,quantity:r.quantity});
                }
              }
              if(isMixed && parts.length>1 && !elig.distributed_enabled){toast('المرتجع الموزع غير مفعّل.','warning');return;}
              const kind = isMixed&&parts.length>1?'distributed-sales':isSales?'sales':'purchases';
              busy = true;
              button.disabled = true;
              let pending;
              try {
                pending = readPending();
                if (pending && (pending.kind !== kind || pending.invoice_id !== invId)) throw Error('تحقق من المرتجع السابق أولاً.');
                if (!window.GlassModalPro?.askConfirm) throw Error('تعذر فتح تأكيد الترحيل.');
                const reason=(box.querySelector('#retReasonInput').value||'').trim();
                if(kind==='distributed-sales'&&!reason)throw Error('سبب المرتجع الموزع مطلوب.');
                const body=kind==='distributed-sales'?{original_invoice_id:invId,return_date:elig.return_date,reason,parts}:
                  {original_invoice_id:invId,reason,...(isMixed?parts[0]:{refund_type:container.querySelector('#retRefundType').value,lines,...(lotRows.length?{lot_returns:lotRows.map(({item_id,batch_code,quantity})=>({item_id,batch_code,quantity}))}:{})})};
                const ok = await window.GlassModalPro.askConfirm({
                  title: 'تأكيد ترحيل المرتجع',
                  message: pending ? 'أعد إرسال نفس بيانات المرتجع السابق بالمعرف نفسه فقط. إذا كان مرحلاً ستستعاد نتيجته دون تكرار.' : 'سيتم عكس الكمية والقيد والضريبة. هل تريد المتابعة؟',
                  confirmText: 'تأكيد الترحيل',
                  cancelText: 'إلغاء',
                });
                if (!ok || sequence !== viewSequence || !box.isConnected) return;
                const identity = pending || {kind, invoice_id: invId, request_id: window.newPostingId()};
                rememberPending(identity);
                let result;
                try {
                  result = await apiFetch(kind==='distributed-sales'?'/api/returns/distributed-sales':retEndpoint, {method: 'POST', body: JSON.stringify({...body, request_id: identity.request_id})});
                } catch (err) {
                  // Only a known first-request rejection may discard the identifier.
                  // An earlier unknown outcome or a conflict must retain it.
                  if (!pending && [400,403,422].includes(err.httpStatus)) clearPending(identity);
                  throw err;
                }
                if (!confirmed(result.item)) throw Error('نتيجة الترحيل غير مؤكدة.');
                clearPending(identity);
                toast('تم ترحيل المرتجع وعكس القيد والمخزون بنجاح.', 'success');
                if (container.isConnected && container.querySelector('#partialReturnsRoot')) await loadTab();
              } catch (err) {
                toast(err.message || 'تعذّر تأكيد المرتجع. تحقق من حالة الطلب قبل التكرار.', 'error');
                // Keep current inputs and show the status action without automatic writes.
                try {
                  if (readPending() && !container.querySelector('#retCheckPending')) {
                    const check = document.createElement('button');
                    check.id = 'retCheckPending';
                    check.type = 'button';
                    check.className = 'btn btn-secondary';
                    check.textContent = 'التحقق من حالة المرتجع';
                    check.addEventListener('click', recoverPending);
                    container.querySelector('#retPendingArea')?.appendChild(check);
                  }
                } catch (_) {}
              } finally {
                busy = false;
                button.disabled = false;
              }
            });
          } catch (err) {
            box.innerHTML = `<div style="color:var(--danger, #ef4444);">${escapeHtml(err.message || String(err))}</div>`;
          }
        });

        const histRows = rets.length
          ? rets.map((r) => `
              <tr>
                <td class="mono" style="font-weight:700;">${escapeHtml(r.return_no)}</td>
                <td class="mono">${escapeHtml(r.return_date)}</td>
                <td class="mono">${escapeHtml(r.original_invoice_no || ('#' + r.original_invoice_id))}</td>
                <td>${escapeHtml(isSales ? (r.customer_name || '') : (r.supplier_name || ''))}</td>
                <td>${escapeHtml(r.refund_type)}</td>
                <td class="mono">${fmtNum(r.taxable_base)}</td>
                <td class="mono">${fmtNum(r.vat_amount_base)}</td>
                <td class="mono" style="font-weight:700;">${fmtNum(r.net_total_base)}</td>
              </tr>
            `).join('')
          : `<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:16px;">لا توجد مرتجعات مسجّلة حتى الآن.</td></tr>`;

        history.innerHTML = `
          <h4 style="margin:0 0 8px 0;font-size:15px;">${isSales ? 'سجل مرتجعات المبيعات' : 'سجل مرتجعات المشتريات'}</h4>
          <div style="overflow-x:auto;">
            <table class="table" style="width:100%;">
              <thead>
                <tr>
                  <th>رقم المرتجع</th><th>التاريخ</th><th>الفاتورة الأصلية</th>
                  <th>${isSales ? 'العميل' : 'المورد'}</th><th>التسوية</th>
                  <th>الصافي قبل الضريبة</th><th>الضريبة المعكوسة</th><th>الإجمالي</th>
                </tr>
              </thead>
              <tbody>${histRows}</tbody>
            </table>
          </div>
        `;
      } catch (err) {
        history.innerHTML = `<div style="color:var(--danger, #ef4444);padding:14px;">تعذّر تحميل بيانات المرتجعات: ${escapeHtml(err.message || String(err))}</div>`;
      }
    }

    document.getElementById('retTabSales').addEventListener('click', () => { if (!busy) { activeTab = 'sales'; loadTab(); } });
    document.getElementById('retTabPurchases').addEventListener('click', () => { if (!busy) { activeTab = 'purchases'; loadTab(); } });

    await loadTab();
  }

  window.PartialReturnsUI = {
    canHandle(screenName) {
      return screenName === 'PartialReturns';
    },
    async render(item, container, ctx) {
      if (item.screen_name === 'PartialReturns') {
        await renderPartialReturns(item, container, ctx);
      }
    },
  };
})();
