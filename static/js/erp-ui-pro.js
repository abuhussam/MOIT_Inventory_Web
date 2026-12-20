/**
 * ERP UI/UX Upgrade Phase 1 + Phase 2 — Sovereign Luminous Glass Unified Modal, Sub-Tabs, FX & Smart Input Engine (v15.3)
 * Provides:
 *   - window.arErr(err, fallback): Unified Arabic error normalizer
 *   - window.GlassModalPro.open({ title, bodyHtml, onSubmit, widthPx, tone, icon })
 *   - window.GlassModalPro.askConfirm({ title, messageHtml, confirmText, cancelText, tone, onConfirm })
 *   - window.ErpFxPro.animateCounters(rootEl) / stampSeal(label) / enhanceCards(rootEl)
 *   - window.ErpInputPro.normalizeDigits(str) / attachDigitNormalizer(rootEl)
 *   - window.ErpInputPro.setFieldError(el, msg) / clearFieldError(el) / clearAllErrors(rootEl)
 *   - window.ErpInputPro.setFieldWarn(el, msg) / clearFieldWarn(el)
 *   - window.ErpInputPro.bindShortcuts(rootEl, handlers) / kbdBarHtml(hints)
 *   - window.ErpInputPro.numberToArabicWords(amount, currencyName)
 * Zero hardcoded dark colors — 100% adaptive to [data-theme="light"] and Dark HUD via theme.css variables.
 */
(() => {
  'use strict';

  function arErr(err, fallback) {
    const m = (err && err.message) ? String(err.message).trim() : (typeof err === 'string' ? err.trim() : '');
    if (!m || /^[A-Za-z0-9_ :.,()/-]+$/.test(m)) {
      return fallback || 'حدث خطأ أثناء تنفيذ العملية، يرجى المحاولة مرة أخرى.';
    }
    return m;
  }

  function toast(msg, type) {
    if (window.showToast) window.showToast(msg, type || 'success');
  }

  // ==========================================================
  // PHASE 2: SMART INPUT, DIGIT NORMALIZER, INLINE VALIDATION,
  //          ARABIC TAFQEET & KEYBOARD SHORTCUTS (ErpInputPro)
  // ==========================================================
  const ARABIC_DIGITS = '٠١٢٣٤٥٦٧٨٩';
  const PERSIAN_DIGITS = '۰۱۲۳۴۵۶۷۸۹';

  function normalizeDigits(val) {
    if (val === null || val === undefined) return '';
    let s = String(val);
    let out = '';
    for (let i = 0; i < s.length; i += 1) {
      const ch = s[i];
      const idxAr = ARABIC_DIGITS.indexOf(ch);
      if (idxAr >= 0) { out += String(idxAr); continue; }
      const idxFa = PERSIAN_DIGITS.indexOf(ch);
      if (idxFa >= 0) { out += String(idxFa); continue; }
      if (ch === '٫') { out += '.'; continue; }
      if (ch === '٬') { continue; }
      out += ch;
    }
    return out;
  }

  function attachDigitNormalizer(rootEl) {
    const root = rootEl || document;
    if (root.dataset && root.dataset.erpDigitNorm === '1') return;
    if (root.dataset) root.dataset.erpDigitNorm = '1';

    root.addEventListener('input', (e) => {
      const el = e.target;
      if (!el || !el.tagName) return;
      const tag = el.tagName.toUpperCase();
      // Names, descriptions, barcodes, account codes and identifiers are text,
      // even when their content happens to contain digits. Never rewrite them.
      if (tag !== 'INPUT' || e.isComposing) return;
      const t = (el.type || 'text').toLowerCase();
      const mode = (el.getAttribute('inputmode') || '').toLowerCase();
      const numeric = t === 'number' || (t === 'text' && (mode === 'decimal' || mode === 'numeric'));
      if (!numeric) return;
      const raw = el.value;
      if (!raw || !/[٠-٩۰-۹٫٬]/.test(raw)) return;
      // Do not silently remove malformed grouping separators. Keep the value
      // for explicit correction; native number fields retain their own rules.
      if (raw.includes('٬') && !/^[+-]?[0-9٠-٩۰-۹]{1,3}(?:٬[0-9٠-٩۰-۹]{3})+(?:[.٫][0-9٠-٩۰-۹]+)?$/.test(raw)) return;
      const norm = normalizeDigits(raw);
      if (norm !== raw) {
        const pos = typeof el.selectionStart === 'number' ? el.selectionStart : null;
        el.value = norm;
        if (pos !== null && t === 'text') {
          try { el.setSelectionRange(pos, pos); } catch (_) {}
        }
      }
    }, true);
  }

  let fieldErrorSequence = 0;
  function clearFieldError(el) {
    if (!el) return;
    el.classList.remove('erp-field-invalid');
    el.removeAttribute('aria-invalid');
    const id = el.dataset.erpErrorId;
    if (!id) return;
    const err = document.getElementById(id);
    if (err) err.remove();
    const refs = (el.getAttribute('aria-describedby') || '').split(/\s+/).filter(x=>x && x!==id);
    if (refs.length) el.setAttribute('aria-describedby',refs.join(' '));
    else el.removeAttribute('aria-describedby');
    delete el.dataset.erpErrorId;
  }

  function setFieldError(el, msg) {
    if (!el) return;
    clearFieldError(el);
    el.classList.add('erp-field-invalid');
    el.setAttribute('aria-invalid', 'true');
    const parent = el.parentElement;
    if (parent && msg) {
      const div = document.createElement('div');
      let id;
      do { id = 'erp-field-error-' + (++fieldErrorSequence); } while(document.getElementById(id));
      div.id = id;
      div.className = 'erp-field-err';
      div.textContent = msg;
      div.setAttribute('role','alert');
      el.dataset.erpErrorId = id;
      const refs = (el.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean);
      el.setAttribute('aria-describedby',[...refs,id].join(' '));
      parent.appendChild(div);
    }
    if (!el.dataset.erpErrBound) {
      el.dataset.erpErrBound = '1';
      const clr = () => clearFieldError(el);
      el.addEventListener('input', clr);
      el.addEventListener('change', clr);
    }
    try { el.focus({ preventScroll: false }); } catch (_) {}
  }

  function clearAllErrors(rootEl) {
    const root = rootEl || document;
    root.querySelectorAll('.erp-field-invalid').forEach((el) => clearFieldError(el));
    root.querySelectorAll('.erp-field-err').forEach((el) => el.remove());
  }

  // Financial entry only: do not normalize identifiers or arbitrary text.
  function parseFinancialDecimal(raw, precision, min = 0) {
    const text = String(raw ?? '').trim();
    if (text.includes('٬') && !/^[0-9٠-٩۰-۹]{1,3}(?:٬[0-9٠-٩۰-۹]{3})+(?:[٫.][0-9٠-٩۰-۹]+)?$/.test(text)) return null;
    const normalized = normalizeDigits(text);
    if (!/^\d+(?:\.\d+)?$/.test(normalized) || (normalized.split('.')[1] || '').length > precision) return null;
    // Canonical decimal round-trip, not Number.isSafeInteger on a scaled float.
    // The numeric API keeps its existing type; reject any value whose JSON
    // representation would change the user's amount.
    const canon = (s) => {
      const [whole, fraction = ''] = s.split('.');
      const a = whole.replace(/^0+(?=\d)/, '');
      const b = fraction.replace(/0+$/, '');
      return a + (b ? '.' + b : '');
    };
    const exact = canon(normalized);
    if (exact.split('.')[0].length > 18 - precision) return null;
    const value = Number(normalized);
    return Number.isFinite(value) && value >= min && canon(String(value)) === exact ? value : null;
  }
  // Same order as product()/add_amount() on the server: round each
  // non-negative extension HALF_UP before adding it. Display only.
  function invoicePreview(rows, discount = '0', tax = '0', rate = '1', charges = []) {
    const scaled = (raw, digits) => {
      const amount = parseFinancialDecimal(raw, digits);
      if (amount === null) return null;
      const [whole, fraction = ''] = String(amount).split('.');
      return BigInt(whole + fraction.padEnd(digits, '0'));
    };
    const show = n => n === null ? 'غير متوفر' :
      (n / 10000n).toLocaleString('en-US') + '.' + String(n % 10000n).padStart(4, '0');
    const add = (a, b) => a === null || b === null ? null : a + b;
    const amounts = rows.map(row => {
      if (row === null) return 0n; // blank item selector, also skipped on submit
      const quantity = scaled(row.qty, 3), price = scaled(row.price, 4);
      return quantity === null || quantity === 0n || price === null ? null :
        (quantity * price + 500n) / 1000n;
    });
    const subtotal = amounts.reduce(add, 0n);
    const disc = scaled(discount, 4), extra = scaled(tax, 4), fx = scaled(rate, 6);
    const landed = charges.reduce((sum, raw) => add(sum, scaled(raw, 4)), 0n);
    const net = subtotal === null || disc === null || extra === null || disc > subtotal || !fx ?
      null : ((subtotal - disc + extra) * fx + 500000n) / 1000000n;
    return {lines: amounts.map(show), net: show(net), landed: show(landed), capital: show(add(net, landed))};
  }

  function requireFinancialDecimal(el, precision, min, label) {
    const value = parseFinancialDecimal(el.value, precision, min);
    if (value === null) {
      const msg = label + ': أدخل قيمة صريحة صحيحة (حتى ' + precision + ' منازل عشرية).';
      setFieldError(el, msg);
      throw new Error(msg);
    }
    return value;
  }

  // Paste preview only. Exact codes, explicit default unit, no POST or implicit posting.
  function parseInvoicePaste(raw, items, units, unitOf) {
    const text = String(raw ?? '');
    if (text.length > 65536) return {rows:[],errors:['النص أكبر من الحد المسموح.']};
    const lines = text.replace(/\r\n?/g,'\n').split('\n');
    while (lines.length && lines[lines.length-1] === '') lines.pop();
    if (!lines.length || lines.length > 100) return {rows:[],errors:['ألصق من 1 إلى 100 سطر دون عنوان.']};
    const byCode = new Map();
    for (const item of items) {
      const code=String(item.item_code ?? '').trim();
      if (!code) continue;
      if (!byCode.has(code)) byCode.set(code,[]);
      byCode.get(code).push(item);
    }
    const byUnit = new Map(units.map(u=>[String(u.unit_id),u]));
    const rows=[], errors=[];
    lines.forEach((line,index)=>{
      const fields=line.split('\t');
      if(fields.length!==3) {errors.push('السطر '+(index+1)+': يلزم 3 أعمدة (الكود، الكمية، السعر).');return;}
      const [code,qtyRaw,priceRaw]=fields;
      const matches=byCode.get(code.trim()) || [];
      const qty=parseFinancialDecimal(qtyRaw,3,0.001), price=parseFinancialDecimal(priceRaw,4,0);
      if(matches.length!==1 || qty===null || price===null || !Number.isSafeInteger(Math.round(qty*1000)) || !Number.isSafeInteger(Math.round(price*10000))) {
        errors.push('السطر '+(index+1)+': كود غير فريد أو كمية/سعر غير صالح.');return;
      }
      const item=matches[0], unit=byUnit.get(String(unitOf(item) ?? ''));
      if(!unit) {errors.push('السطر '+(index+1)+': الوحدة الافتراضية غير متاحة.');return;}
      rows.push({item,unit,qty,price});
    });
    return {rows,errors};
  }

  function attachInvoicePaste({button,root,items,units,unitOf,addRows,canApply}) {
    if (!button) return;
    button.addEventListener('click',()=>{
      if(!root.isConnected || !root.classList.contains('open')) return;
      const modal = openGlassModal({title:'لصق أسطر من Excel — مسودة فقط',widthPx:760,bodyHtml:
        '<p>ألصق ثلاثة أعمدة مفصولة بعلامة Tab: كود الصنف، الكمية، السعر بعملة المستند. دون عنوان؛ الحد 100 سطر. ستُعرض الوحدة الافتراضية قبل الإضافة.</p>'+
        '<textarea class="input" data-paste-source rows="6" style="width:100%" aria-label="أسطر Excel"></textarea>'+
        '<div role="status" data-paste-status></div><div class="table-wrap"><table><thead><tr><th>الصنف</th><th>الوحدة</th><th>الكمية</th><th>السعر</th></tr></thead><tbody data-paste-preview></tbody></table></div>'+
        '<div class="toolbar"><button type="button" class="btn" data-paste-check>معاينة وتحقق</button><button type="button" class="btn btn-primary" data-paste-apply disabled>إضافة إلى المسودة</button><button type="button" class="btn erp-m-close">إلغاء</button></div>'});
      const bd=modal.bd, input=bd.querySelector('[data-paste-source]'), preview=bd.querySelector('[data-paste-preview]'), status=bd.querySelector('[data-paste-status]'), apply=bd.querySelector('[data-paste-apply]');
      let checked=null, checkedText=null;
      input.addEventListener('input',()=>{checked=null;apply.disabled=true;preview.replaceChildren();status.textContent='أعد المعاينة بعد التعديل.';});
      bd.querySelector('[data-paste-check]').addEventListener('click',()=>{
        checkedText=input.value;checked=parseInvoicePaste(checkedText,items,units,unitOf);preview.replaceChildren();
        for(const row of checked.rows) {
          const tr=document.createElement('tr');
          for(const v of [String(row.item.item_code)+' — '+String(row.item.item_name),row.unit.unit_name,row.qty,row.price]){
            const td=document.createElement('td');td.textContent=String(v);tr.appendChild(td);
          }
          preview.appendChild(tr);
        }
        status.textContent=checked.errors.length ? checked.errors.join(' | ') : 'عدد الأسطر الصالحة: '+checked.rows.length+' — لن يتم الترحيل تلقائياً.';
        apply.disabled=!!checked.errors.length || !checked.rows.length;
      });
      apply.addEventListener('click',()=>{
        if(apply.disabled || !checked || checkedText!==input.value || checked.errors.length || !root.isConnected || !root.classList.contains('open')) return;
        if(canApply && !canApply()){status.textContent='أكمل إعداد العملة وسعر الصرف أولاً.';return;}
        apply.disabled=true;
        try {addRows(checked.rows);modal.close();}
        catch(err){status.textContent=String(err.message || 'تعذر الإضافة؛ راجع المسودة.');}
      });
    });
  }

  function clearFieldWarn(el) {
    if (!el) return;
    el.classList.remove('erp-field-warn');
    if (el.dataset.erpWarnTitle) {
      el.title = el.dataset.erpWarnTitle;
      delete el.dataset.erpWarnTitle;
    }
  }

  function setFieldWarn(el, msg) {
    if (!el) return;
    el.classList.add('erp-field-warn');
    if (msg) {
      if (!el.dataset.erpWarnTitle) el.dataset.erpWarnTitle = el.title || '';
      el.title = msg;
    }
  }

  function bindShortcuts(rootEl, handlers) {
    const root = rootEl || document;
    const h = handlers || {};
    const onKey = (e) => {
      if (e.defaultPrevented || e.repeat || e.isComposing) return;
      if (root !== document && !document.body.contains(root)) {
        document.removeEventListener('keydown', onKey);
        return;
      }
      if (root !== document && (!root.getClientRects().length || root.closest('[inert], [aria-hidden="true"], [aria-busy="true"]'))) return;
      if (root.classList && root.classList.contains('modal-backdrop')) {
        const top = _modalStack[_modalStack.length - 1];
        if (top && top.bd !== root) return;
        if (topVisibleDialog()!==root) return;
        if (document.getElementById('glassConfirmBackdrop') || document.getElementById('glassPromptBackdrop') || document.getElementById('wsShortcutsBackdrop')) return;
      }
      if (e.key === 'F2' && typeof h.onF2 === 'function') {
        e.preventDefault();
        h.onF2(e);
      } else if (e.altKey && (e.key === 'n' || e.key === 'N' || e.code === 'KeyN') && typeof h.onAltN === 'function') {
        e.preventDefault();
        h.onAltN(e);
      } else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && typeof h.onCtrlEnter === 'function') {
        e.preventDefault();
        h.onCtrlEnter(e);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }

  function kbdBarHtml(hints) {
    const items = (hints || []).map((x) => `<span class="erp-kbd-chip"><kbd>${x.key}</kbd> ${x.label}</span>`).join('');
    return `<div class="erp-kbd-bar" aria-label="اختصارات لوحة المفاتيح">${items}</div>`;
  }

  // Arabic Amount-in-Words (التفقيط العربي الدقيق)
  function numberToArabicWords(amount, currencyName) {
    const num = Number(normalizeDigits(amount));
    if (!Number.isFinite(num) || num <= 0) return '';
    const cur = (currencyName || 'وحدة نقدية').trim();
    const ones = ['', 'واحد', 'اثنان', 'ثلاثة', 'أربعة', 'خمسة', 'ستة', 'سبعة', 'ثمانية', 'تسعة',
      'عشرة', 'أحد عشر', 'اثنا عشر', 'ثلاثة عشر', 'أربعة عشر', 'خمسة عشر', 'ستة عشر', 'سبعة عشر', 'ثمانية عشر', 'تسعة عشر'];
    const tens = ['', '', 'عشرون', 'ثلاثون', 'أربعون', 'خمسون', 'ستون', 'سبعون', 'ثمانون', 'تسعون'];
    const hundreds = ['', 'مائة', 'مائتان', 'ثلاثمائة', 'أربعمائة', 'خمسمائة', 'ستمائة', 'سبعمائة', 'ثمانمائة', 'تسعمائة'];

    function under1000(n) {
      const parts = [];
      const h = Math.floor(n / 100);
      const rem = n % 100;
      if (h > 0) parts.push(hundreds[h]);
      if (rem > 0) {
        if (rem < 20) {
          parts.push(ones[rem]);
        } else {
          const u = rem % 10;
          const t = Math.floor(rem / 10);
          if (u > 0) parts.push(`${ones[u]} و${tens[t]}`);
          else parts.push(tens[t]);
        }
      }
      return parts.join(' و');
    }

    const intPart = Math.floor(num);
    const fracPart = Math.round((num - intPart) * 100);
    const groups = [];

    const millions = Math.floor(intPart / 1000000);
    const thousands = Math.floor((intPart % 1000000) / 1000);
    const rest = intPart % 1000;

    if (millions > 0) {
      if (millions === 1) groups.push('مليون');
      else if (millions === 2) groups.push('مليونان');
      else if (millions <= 10) groups.push(`${under1000(millions)} ملايين`);
      else groups.push(`${under1000(millions)} مليوناً`);
    }
    if (thousands > 0) {
      if (thousands === 1) groups.push('ألف');
      else if (thousands === 2) groups.push('ألفان');
      else if (thousands <= 10) groups.push(`${under1000(thousands)} آلاف`);
      else groups.push(`${under1000(thousands)} ألفاً`);
    }
    if (rest > 0 || groups.length === 0) {
      groups.push(rest > 0 ? under1000(rest) : 'صفر');
    }

    let words = `فقط ${groups.join(' و')} ${cur}`;
    if (fracPart > 0) {
      words += ` و${under1000(fracPart)} جزءاً من المائة`;
    }
    return `${words} لا غير`;
  }

  // ==========================================================
  // PHASE 1: ADAPTIVE GLASS MODAL (GlassModalPro)
  // ==========================================================
  const _modalStack = [];
  let _escBound = false;
  let _dialogSerial = 0;

  function focusableDialogNodes(bd) {
    return Array.from(bd.querySelectorAll('a[href],button,input,select,textarea,[tabindex],[contenteditable="true"]')).filter(el=>!el.disabled && el.tabIndex>=0 && !el.closest('[inert],[aria-hidden="true"]') && el.getClientRects().length && getComputedStyle(el).visibility==='visible');
  }
  function focusDialog(bd, preferred) {
    const nodes=focusableDialogNodes(bd);
    const target=preferred&&nodes.includes(preferred)?preferred:nodes[0]||bd;
    try{target.focus({preventScroll:true});}catch(_){}
  }

  // Legacy reusable backdrops must participate in the same top-layer
  // keyboard contract as glass dialogs. Do not let an underlying modal
  // receive Escape, Tab or submit shortcuts while another dialog is open.
  function topVisibleDialog() {
    const all=Array.from(document.querySelectorAll('.modal-backdrop.open,dialog[open],[role="dialog"][aria-modal="true"]'))
      .filter(el=>el.getClientRects().length&&getComputedStyle(el).visibility==='visible'&&!el.closest('[inert],[aria-hidden="true"]'));
    const roots=all.filter(el=>!all.some(parent=>parent!==el&&parent.contains(el)));
    return roots.map((el,i)=>({el,i,z:Number(getComputedStyle(el).zIndex)||0}))
      .sort((a,b)=>a.z-b.z||a.i-b.i).pop()?.el||null;
  }

  function attachLegacyDialog(bd,{close,protectDirty=false,closeButton}={}) {
    // Reusing a backdrop must remove its old document listener.
    bd._erpLegacyCleanup?.(false);
    const prior=document.activeElement;
    let active=true,dirty=false,confirm=null;
    bd.setAttribute('role','dialog');bd.setAttribute('aria-modal','true');
    bd.removeAttribute('aria-hidden');bd.tabIndex=-1;
    const heading=bd.querySelector('h3');
    if(heading){heading.id='erp-legacy-dialog-title-'+(++_dialogSerial);bd.setAttribute('aria-labelledby',heading.id);}
    if(closeButton){closeButton.setAttribute('aria-label','إغلاق');closeButton.title='إغلاق (Esc)';}
    // Associate only unambiguous sibling field labels with existing IDs.
    bd.querySelectorAll('.field').forEach(field=>{
      const labels=Array.from(field.children).filter(x=>x.tagName==='LABEL');
      const controls=Array.from(field.children).filter(x=>['INPUT','SELECT','TEXTAREA'].includes(x.tagName)&&x.type!=='hidden');
      if(labels.length===1&&controls.length===1&&controls[0].id&&!labels[0].htmlFor&&!labels[0].querySelector('input,select,textarea'))labels[0].htmlFor=controls[0].id;
    });
    const mark=()=>{dirty=true;};
    bd.addEventListener('input',mark);bd.addEventListener('change',mark);
    const requestClose=()=>{
      if(!active||topVisibleDialog()!==bd||bd.querySelector('[data-submitting="1"],[aria-busy="true"],.is-busy'))return;
      if(!protectDirty||!dirty||!bd.querySelector('form')){close();return;}
      if(confirm?.bd?.isConnected&&confirm.bd.classList.contains('open'))return;
      confirm=openGlassConfirm({title:'مدخلات لم تُحفظ',messageHtml:'هل تريد تجاهل المدخلات غير المحفوظة؟',
        confirmText:'تجاهل وإغلاق',cancelText:'متابعة الإدخال',onConfirm:()=>{if(active)close();}});
    };
    const key=e=>{
      if(!active||!bd.classList.contains('open')||topVisibleDialog()!==bd||e.defaultPrevented||e.isComposing)return;
      if(e.key==='Escape'){
        e.preventDefault();e.stopImmediatePropagation();
        if(!e.repeat)requestClose();
      }else if(e.key==='Tab'){
        const nodes=focusableDialogNodes(bd),first=nodes[0],last=nodes[nodes.length-1],current=document.activeElement;
        if(!first||!bd.contains(current)||(e.shiftKey?current===first:current===last)){
          e.preventDefault();e.stopImmediatePropagation();focusDialog(bd,e.shiftKey?last:first);
        }
      }
    };
    const cleanup=(restore=true)=>{
      if(!active)return;
      active=false;document.removeEventListener('keydown',key,true);
      bd.removeEventListener('input',mark);bd.removeEventListener('change',mark);
      bd.setAttribute('aria-hidden','true');bd.removeAttribute('aria-modal');
      if(bd._erpLegacyCleanup===cleanup)delete bd._erpLegacyCleanup;
      if(restore)requestAnimationFrame(()=>{
        const top=topVisibleDialog();
        if(prior?.isConnected&&prior.getClientRects().length&&(!top||top.contains(prior)))prior.focus({preventScroll:true});
        else if(top&&!top.contains(document.activeElement))focusDialog(top);
      });
    };
    bd._erpLegacyCleanup=cleanup;
    document.addEventListener('keydown',key,true);
    requestAnimationFrame(()=>{if(active&&topVisibleDialog()===bd&&!bd.contains(document.activeElement)){
      focusDialog(bd,bd.querySelector('form input:not([type="hidden"]):not([disabled]),form select:not([disabled]),form textarea:not([disabled])'));
    }});
    return {requestClose,cleanup};
  }

  function ensureEscListener() {
    if (_escBound) return;
    _escBound = true;
    document.addEventListener('keydown', (e) => {
      if(e.key==='Tab'&&!e.defaultPrevented&&_modalStack.length){
        if(document.getElementById('glassConfirmBackdrop')||document.getElementById('glassPromptBackdrop')||document.getElementById('wsShortcutsBackdrop'))return;
        const top=_modalStack[_modalStack.length-1];
        if(top?.bd?.isConnected&&topVisibleDialog()===top.bd){
          const nodes=focusableDialogNodes(top.bd),first=nodes[0],last=nodes[nodes.length-1],active=document.activeElement;
          if(!first||!top.bd.contains(active)||(e.shiftKey?active===first:active===last)){
            e.preventDefault();
            focusDialog(top.bd,e.shiftKey?last:first);
          }
        }
      }
      if (e.key === 'Escape' && !e.defaultPrevented && _modalStack.length > 0) {
        // The legacy Glass confirmation and shortcuts overlay own their own Escape.
        if (document.getElementById('glassConfirmBackdrop') || document.getElementById('glassPromptBackdrop') || document.getElementById('wsShortcutsBackdrop')) return;
        const top = _modalStack[_modalStack.length - 1];
        if (top && topVisibleDialog()===top.bd && typeof top.close === 'function') {
          e.preventDefault();
          (top.requestClose || top.close)();
        }
      }
    });
  }

  function openGlassModal(optsOrTitle, bodyHtmlArg, onSubmitArg, widthPxArg) {
    let opts;
    if (optsOrTitle && typeof optsOrTitle === 'object') {
      opts = optsOrTitle;
    } else {
      opts = {
        title: optsOrTitle || '',
        bodyHtml: bodyHtmlArg || '',
        onSubmit: onSubmitArg || null,
        widthPx: widthPxArg || 680,
      };
    }

    const title = opts.title || '';
    const bodyHtml = opts.bodyHtml || '';
    const onSubmit = opts.onSubmit || null;
    const widthPx = Number(opts.widthPx || 680);
    const tone = opts.tone || 'primary';
    const closeOnBackdrop = opts.closeOnBackdrop !== false;
    const errorFallback = opts.errorFallback || 'تعذّر حفظ البيانات، يرجى التحقق والمحاولة مرة أخرى.';

    ensureEscListener();

    const bd = document.createElement('div');
    bd.className = 'modal-backdrop erp-glass-backdrop open';
    bd.setAttribute('role', 'dialog');
    bd.setAttribute('aria-modal', 'true');
    bd.tabIndex=-1;
    const titleId='erp-dialog-title-'+(++_dialogSerial);
    bd.setAttribute('aria-labelledby',titleId);

    const toneCls = tone === 'danger'
      ? 'erp-glass-modal--danger'
      : (tone === 'emerald' ? 'erp-glass-modal--emerald' : '');

    bd.innerHTML = `
      <div class="panel modal-box erp-glass-modal ${toneCls}" style="--erp-modal-w:${widthPx}px;">
        <div class="section-head erp-glass-modal-head">
          <h3 class="erp-glass-modal-title" id="${titleId}">${title}</h3>
          <button type="button" class="btn btn-sm btn-ghost erp-m-close" aria-label="إغلاق" title="إغلاق (Esc)">✕</button>
        </div>
        <div class="erp-glass-modal-body">${bodyHtml}</div>
      </div>`;

    document.body.appendChild(bd);
    attachDigitNormalizer(bd);

    let closed = false;
    let saving = false;
    let dirty = false;
    let guardDialog = null;
    let observer = null;
    let unbindKbd = null;
    const form = bd.querySelector('form');
    const guardDirty = !!form;
    const priorFocus = document.activeElement;
    const entry = {
      bd,
      close: () => {
        if (closed) return;
        closed = true;
        if (unbindKbd) unbindKbd();
        if (observer) observer.disconnect();
        bd.classList.remove('open');
        bd.setAttribute('aria-hidden','true');
        const idx = _modalStack.indexOf(entry);
        if (idx >= 0) _modalStack.splice(idx, 1);
        bd.classList.add('erp-glass-closing');
        setTimeout(() => {
          if (bd.parentNode) bd.remove();
          const top=_modalStack[_modalStack.length-1];
          if(priorFocus?.isConnected&&(!top||top.bd.contains(priorFocus))){
            try{priorFocus.focus({preventScroll:true});}catch(_){}
          }else if(top?.bd?.isConnected&&!top.bd.contains(document.activeElement))focusDialog(top.bd);
        }, 160);
      },
      requestClose: () => {
        if (closed || saving) return;
        if (!guardDirty || !dirty) { entry.close(); return; }
        if (guardDialog && guardDialog.bd.isConnected && guardDialog.bd.classList.contains('open')) return;
        guardDialog = openGlassConfirm({
          title: 'مدخلات لم تُحفظ',
          messageHtml: 'ستفقد المدخلات والأسطر غير المحفوظة عند الإغلاق. هل تريد تجاهلها؟',
          confirmText: 'تجاهل وإغلاق',
          cancelText: 'متابعة الإدخال',
          onConfirm: () => { if (!saving) entry.close(); },
        });
      },
    };
    _modalStack.push(entry);
    if (guardDirty) {
      const markDirty = () => { dirty = true; };
      form.addEventListener('input', markDirty);
      form.addEventListener('change', markDirty);
      // Rows inserted/removed by button or keyboard are changes as well.
      // Start after the synchronous initial row construction.
      queueMicrotask(() => {
        if (closed) return;
        observer = new MutationObserver(markDirty);
        form.querySelectorAll('tbody').forEach(tbody => observer.observe(tbody, {childList:true}));
      });
    }

    const closeSel = '.erp-m-close, .acct-m-close, .gl-m-close, .trs-m-close, .pur-m-close, .sls-m-close, .cls-m-close';
    bd.querySelectorAll(closeSel).forEach((b) => b.addEventListener('click', entry.requestClose));

    if (closeOnBackdrop) {
      bd.addEventListener('click', (e) => {
        if (e.target === bd) entry.requestClose();
      });
    }

    if (form && typeof onSubmit === 'function') {
      unbindKbd = bindShortcuts(bd, {
        onCtrlEnter: () => {
          if (typeof form.requestSubmit === 'function') form.requestSubmit();
          else form.dispatchEvent(new Event('submit', { cancelable: true, bubbles: true }));
        },
      });
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (saving || closed || (guardDialog && guardDialog.bd.isConnected && guardDialog.bd.classList.contains('open'))) return;
        saving = true;
        clearAllErrors(form);
        const submitBtn = form.querySelector('button[type="submit"]');
        const prevText = submitBtn ? submitBtn.textContent : '';
        if (submitBtn) {
          submitBtn.disabled = true;
          submitBtn.dataset.origText = prevText;
        }
        try {
          await onSubmit(form, entry.close, bd);
        } catch (err) {
          toast(arErr(err, errorFallback), 'error');
        } finally {
          saving = false;
          if (submitBtn && document.body.contains(submitBtn)) {
            submitBtn.disabled = false;
          }
        }
      });
    }

    requestAnimationFrame(() => {
      const firstInput = bd.querySelector('.erp-glass-modal-body input:not([type="hidden"]):not([disabled]), .erp-glass-modal-body select:not([disabled]), .erp-glass-modal-body textarea:not([disabled])');
      if(!closed&&_modalStack[_modalStack.length-1]===entry&&!bd.contains(document.activeElement))focusDialog(bd,firstInput);
    });

    return { bd, close: entry.close };
  }

  /**
   * Adaptive Sovereign Luminous Glass Confirmation Modal (Zero native dialogs)
   */
  function openGlassConfirm(opts) {
    const title = (opts && opts.title) || 'تأكيد العملية';
    const messageHtml = (opts && opts.messageHtml) || '';
    const confirmText = (opts && opts.confirmText) || 'تأكيد التنفيذ النهائي';
    const cancelText = (opts && opts.cancelText) || 'تراجع';
    const tone = (opts && opts.tone) || 'danger';
    const onConfirm = opts && opts.onConfirm;

    const btnCls = tone === 'danger' ? 'btn-danger' : 'btn-primary';
    const bodyHtml = `
      <div class="erp-confirm-msg">${messageHtml}</div>
      <div class="erp-glass-modal-foot">
        <button type="button" class="btn erp-m-close">${cancelText}</button>
        <button type="button" class="btn ${btnCls} erp-confirm-go">${confirmText}</button>
      </div>`;

    const { bd, close } = openGlassModal({
      title,
      bodyHtml,
      widthPx: (opts && opts.widthPx) || 520,
      tone,
    });

    const goBtn = bd.querySelector('.erp-confirm-go');
    if (goBtn) {
      goBtn.addEventListener('click', async () => {
        goBtn.disabled = true;
        try {
          if (typeof onConfirm === 'function') await onConfirm();
          close();
        } catch (err) {
          toast(arErr(err, 'تعذّر تنفيذ العملية.'), 'error');
          if (document.body.contains(goBtn)) goBtn.disabled = false;
        }
      });
    }
    return { bd, close };
  }

  // ==========================================================
  // PHASE 1: SOVEREIGN LUMINOUS GLASS FX (ErpFxPro)
  // ==========================================================
  function animateCounters(rootEl) {
    const root = rootEl || document;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    root.querySelectorAll('.kpi-value').forEach(el => {
      const value = el.textContent;
      if (el.dataset.erpCounted === value) return;
      el.dataset.erpCounted = value;
      el.classList.add('fx-kpi-pop');
      setTimeout(() => el.classList.remove('fx-kpi-pop'), 420);
    });
  }

  function stampSeal(label) {
    const text = label || 'اكتملت العملية';
    if (typeof window.fxCelebrateSave === 'function') {
      try {
        window.fxCelebrateSave(text);
        return;
      } catch (_) {}
    }
    let seal = document.getElementById('fxDigitalSeal');
    if (seal) seal.remove();
    seal = document.createElement('div');
    seal.id = 'fxDigitalSeal';
    seal.className = 'fx-seal erp-fallback-seal';
    seal.innerHTML = `
      <span class="erp-seal-icon" aria-hidden="true">✓</span>
      <div>
        <div class="erp-seal-title">${text}</div>
        <div class="erp-seal-sub">إشعار العملية</div>
      </div>`;
    document.body.appendChild(seal);
    setTimeout(() => {
      seal.classList.add('fx-seal-out');
      setTimeout(() => { if (seal.parentNode) seal.remove(); }, 300);
    }, 2200);
  }

  function enhanceCards(rootEl) {
    const root = rootEl || document;
    root.querySelectorAll('.kpi-grid').forEach((grid) => {
      grid.classList.add('erp-luminous-grid');
      grid.querySelectorAll('.kpi-card').forEach((card, i) => {
        card.classList.add('erp-luminous-kpi');
        card.style.setProperty('--erp-stagger', `${Math.min(i * 45, 360)}ms`);
      });
    });
    animateCounters(root);
    attachDigitNormalizer(root);
  }

  // Bind global Arabic digit normalization once DOM is ready
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => attachDigitNormalizer(document.body));
  } else if (document.body) {
    attachDigitNormalizer(document.body);
  }


  // ==========================================================
  // PHASE 3: ADAPTIVE 360° SLIDE-OVER DRAWERS & ERP Ctrl+K INDEX
  // ==========================================================
  function fmtN(v, dec = 4) {
    if (v == null || v === '' || !Number.isFinite(Number(v))) return 'غير متوفر';
    return Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }

  function escH(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function openDrawer({ title, subtitle, badgeHtml, bodyHtml }) {
    ensureEscListener();
    document.querySelectorAll('.erp-drawer-backdrop').forEach((el) => el.remove());

    const bd = document.createElement('div');
    bd.className = 'erp-drawer-backdrop open';
    bd.setAttribute('role', 'dialog');
    bd.setAttribute('aria-modal', 'true');
    bd.innerHTML = `
      <aside class="panel erp-drawer-panel">
        <div class="erp-drawer-head">
          <div style="min-width:0;">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <h3 class="erp-drawer-title">${title || ''}</h3>
              ${badgeHtml || ''}
            </div>
            ${subtitle ? `<div class="erp-drawer-sub">${subtitle}</div>` : ''}
          </div>
          <button type="button" class="btn btn-sm btn-ghost erp-drawer-close" aria-label="إغلاق">✕</button>
        </div>
        <div class="erp-drawer-body">${bodyHtml || ''}</div>
      </aside>`;

    document.body.appendChild(bd);

    let closed = false;
    const entry = {
      bd,
      close: () => {
        if (closed) return;
        closed = true;
        const idx = _modalStack.indexOf(entry);
        if (idx >= 0) _modalStack.splice(idx, 1);
        bd.classList.add('erp-drawer-closing');
        setTimeout(() => { if (bd.parentNode) bd.remove(); }, 180);
      },
    };
    _modalStack.push(entry);

    bd.querySelectorAll('.erp-drawer-close').forEach((b) => b.addEventListener('click', entry.close));
    bd.addEventListener('click', (e) => { if (e.target === bd) entry.close(); });
    return { bd, close: entry.close };
  }

  async function openAccountDrawer(accountId, ctx) {
    const apiFetch = (ctx && ctx.apiFetch) || window.apiFetch;
    const year = new Date().getFullYear();
    const today = new Date().toISOString().slice(0, 10);
    const { bd, close } = openDrawer({
      title: 'ملف الحساب 360°',
      subtitle: 'جاري تحميل كشف الحساب والرصيد الحي...',
      bodyHtml: '<div style="padding:28px;text-align:center;color:var(--muted);">⏳ جاري التحميل...</div>',
    });
    try {
      const ledger = await apiFetch(`/api/gl/ledger?account_id=${accountId}&date_from=${year}-01-01&date_to=${today}`);
      const acc = ledger.account || {};
      const rows = (ledger.rows || []).slice(-10).reverse();
      bd.querySelector('.erp-drawer-title').textContent = `${acc.account_code || ''} — ${acc.account_name || 'الحساب'}`;
      bd.querySelector('.erp-drawer-sub').textContent = `الطبيعة: ${acc.account_nature === 'DEBIT' ? 'مدين' : 'دائن'} · الفترة: ${ledger.date_from} إلى ${ledger.date_to}`;
      bd.querySelector('.erp-drawer-body').innerHTML = `
        <div class="kpi-grid" style="grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-bottom:14px;">
          <div class="panel kpi-card" style="--kpi-accent:var(--violet);padding:12px;"><div class="kpi-label">الرصيد الافتتاحي</div><div class="kpi-value mono" style="font-size:18px;">${fmtN(ledger.opening_balance)}</div></div>
          <div class="panel kpi-card" style="--kpi-accent:var(--primary);padding:12px;"><div class="kpi-label">الرصيد الحي الحالي</div><div class="kpi-value mono" style="font-size:18px;">${fmtN(ledger.closing_balance)}</div></div>
          <div class="panel kpi-card" style="--kpi-accent:var(--emerald);padding:12px;"><div class="kpi-label">إجمالي المدين</div><div class="kpi-value mono" style="font-size:18px;">${fmtN(ledger.total_debit)}</div></div>
          <div class="panel kpi-card" style="--kpi-accent:var(--rose);padding:12px;"><div class="kpi-label">إجمالي الدائن</div><div class="kpi-value mono" style="font-size:18px;">${fmtN(ledger.total_credit)}</div></div>
        </div>
        <h4 style="margin:8px 0 8px 0;font-size:14px;">أحدث ${rows.length} حركات مرحلة على الحساب</h4>
        <div class="table-wrap" style="margin-bottom:14px;">
          <table>
            <thead><tr><th>التاريخ</th><th>القيد</th><th>البيان</th><th>مدين</th><th>دائن</th><th>الرصيد</th></tr></thead>
            <tbody>
              ${rows.map((r) => `
                <tr>
                  <td class="mono">${escH(r.journal_date)}</td>
                  <td class="mono" style="font-weight:700;">${escH(r.journal_no)}</td>
                  <td>${escH(r.description || '—')}</td>
                  <td class="mono">${fmtN(r.debit_base)}</td>
                  <td class="mono">${fmtN(r.credit_base)}</td>
                  <td class="mono" style="font-weight:700;">${fmtN(r.running_balance)}</td>
                </tr>`).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:16px;">لا توجد حركات مرحلة لهذا الحساب خلال الفترة.</td></tr>'}
            </tbody>
          </table>
        </div>
        <div style="display:flex;gap:8px;justify-content:flex-end;">
          <button type="button" class="btn btn-primary erp-d360-go" data-go="AccountLedger">📑 فتح كشف الحساب الكامل</button>
          <button type="button" class="btn erp-drawer-close">إغلاق</button>
        </div>`;
      enhanceCards(bd);
      bd.querySelectorAll('.erp-drawer-close').forEach((b) => b.addEventListener('click', close));
      const goBtn = bd.querySelector('.erp-d360-go');
      if (goBtn) {
        goBtn.addEventListener('click', () => {
          close();
          const navBtn = document.querySelector('#navContainer [data-screen="AccountLedger"]');
          if (navBtn) navBtn.click();
        });
      }
    } catch (err) {
      bd.querySelector('.erp-drawer-body').innerHTML = `<div class="erp-callout erp-callout--danger">${escH(arErr(err, 'تعذّر تحميل بيانات الحساب.'))}</div>`;
    }
  }

  async function openPartyDrawer(partyType, partyObj, ctx) {
    const apiFetch = (ctx && ctx.apiFetch) || window.apiFetch;
    const isCus = partyType === 'CUSTOMER';
    const name = isCus ? (partyObj.customer_name || '') : (partyObj.supplier_name || '');
    const code = isCus ? (partyObj.customer_code || '') : (partyObj.supplier_code || '');
    const { bd, close } = openDrawer({
      title: `${isCus ? '👤 العميل 360°' : '🚚 المورد 360°'} — ${escH(name)}`,
      subtitle: `الكود: ${escH(code)} · الهاتف: ${escH(partyObj.phone || '—')} · الرقم الضريبي: ${escH(partyObj.tax_no || '—')}`,
      badgeHtml: `<span class="pill ${partyObj.is_active !== false ? 'pill-ok' : 'pill-out'}">${partyObj.is_active !== false ? 'نشط' : 'موقوف'}</span>`,
      bodyHtml: '<div style="padding:28px;text-align:center;color:var(--muted);">⏳ جاري تحميل الفواتير وأعمار الذمم...</div>',
    });

    try {
      const invUrl = isCus
        ? `/api/sales/invoices?search=${encodeURIComponent(name)}&page=1&page_size=10`
        : `/api/purchasing/invoices?search=${encodeURIComponent(name)}&page=1&page_size=10`;
      const agingUrl = `/api/fin-reports/aging?party_type=${isCus ? 'CUSTOMERS' : 'SUPPLIERS'}`;
      const [invRes, agRes] = await Promise.all([
        apiFetch(invUrl).catch(() => ({ items: [] })),
        apiFetch(agingUrl).catch(() => ({ items: [] })),
      ]);
      const invs = invRes.items || [];
      const agRow = (agRes.items || []).find((a) => String(a.party_name || '').trim() === String(name).trim()) || {};
      const totalVol = invs.reduce((s, r) => s + Number(r.net_total_base || 0), 0);
      const totalDue = Number(agRow.total_balance || 0);

      bd.querySelector('.erp-drawer-body').innerHTML = `
        <div class="kpi-grid" style="grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-bottom:14px;">
          <div class="panel kpi-card" style="--kpi-accent:var(--primary);padding:12px;"><div class="kpi-label">${isCus ? 'إجمالي المبيعات الأخيرة' : 'إجمالي المشتريات الأخيرة'}</div><div class="kpi-value mono" style="font-size:18px;">${fmtN(totalVol)}</div></div>
          <div class="panel kpi-card" style="--kpi-accent:${totalDue > 0 ? 'var(--amber)' : 'var(--emerald)'};padding:12px;"><div class="kpi-label">${isCus ? 'الذمة المستحقة (AR)' : 'الرصيد الدائن (AP)'}</div><div class="kpi-value mono" style="font-size:18px;">${fmtN(totalDue)}</div></div>
          ${isCus ? `<div class="panel kpi-card" style="--kpi-accent:var(--violet);padding:12px;"><div class="kpi-label">حد الائتمان</div><div class="kpi-value mono" style="font-size:18px;">${Number(partyObj.credit_limit_base || 0) > 0 ? fmtN(partyObj.credit_limit_base) : 'مفتوح'}</div></div>` : ''}
          <div class="panel kpi-card" style="--kpi-accent:var(--rose);padding:12px;"><div class="kpi-label">متأخر (+90 يوم)</div><div class="kpi-value mono" style="font-size:18px;">${fmtN(agRow.over_90 || 0)}</div></div>
        </div>
        <h4 style="margin:8px 0 8px 0;font-size:14px;">أحدث الفواتير (${invs.length})</h4>
        <div class="table-wrap" style="margin-bottom:14px;">
          <table>
            <thead><tr><th>رقم الفاتورة</th><th>التاريخ</th><th>السداد</th><th>الصافي</th><th>الحالة</th></tr></thead>
            <tbody>
              ${invs.map((r) => `
                <tr>
                  <td class="mono" style="font-weight:700;">${escH(r.invoice_no)}</td>
                  <td class="mono">${escH(r.invoice_date)}</td>
                  <td>${escH(r.payment_type_ar || r.payment_type || '—')}</td>
                  <td class="mono" style="font-weight:700;">${fmtN(r.net_total_base)}</td>
                  <td><span class="pill ${r.status === 'POSTED' ? 'pill-ok' : 'pill-out'}">${escH(r.status_ar || r.status)}</span></td>
                </tr>`).join('') || '<tr><td colspan="5" style="text-align:center;color:var(--muted);padding:16px;">لا توجد فواتير مسجلة لهذا الطرف بعد.</td></tr>'}
            </tbody>
          </table>
        </div>
        <div style="display:flex;gap:8px;justify-content:flex-end;">
          <button type="button" class="btn btn-primary erp-d360-go" data-go="AgingReports">📊 تقرير أعمار الذمم</button>
          <button type="button" class="btn erp-drawer-close">إغلاق</button>
        </div>`;
      enhanceCards(bd);
      bd.querySelectorAll('.erp-drawer-close').forEach((b) => b.addEventListener('click', close));
      const goBtn = bd.querySelector('.erp-d360-go');
      if (goBtn) {
        goBtn.addEventListener('click', () => {
          close();
          const navBtn = document.querySelector('#navContainer [data-screen="AgingReports"]');
          if (navBtn) navBtn.click();
        });
      }
    } catch (err) {
      bd.querySelector('.erp-drawer-body').innerHTML = `<div class="erp-callout erp-callout--danger">${escH(arErr(err, 'تعذّر تحميل ملف الطرف.'))}</div>`;
    }
  }

  async function searchPaletteItems(qRaw, escapeHtml, allowedScreens) {
    if (!qRaw || qRaw.length < 2 || !window.TurboSearch) return '';
    const esc = escapeHtml || escH;
    try {
      const allowed = new Set(allowedScreens || []);
      const query = (screen, url, channel) => allowed.has(screen) ? window.TurboSearch.fetchCached(url, channel) : Promise.resolve(null);
      const settled = await Promise.allSettled([
        query('ChartOfAccounts', `/api/accounting/accounts?search=${encodeURIComponent(qRaw)}`, 'pal-acc'),
        query('Customers', `/api/sales/customers?search=${encodeURIComponent(qRaw)}`, 'pal-cus'),
        query('Suppliers', `/api/purchasing/suppliers?search=${encodeURIComponent(qRaw)}`, 'pal-sup'),
      ]);
      const [accRes,cusRes,supRes] = settled.map(r=>r.status === 'fulfilled' ? r.value : null);
      const warning = settled.some(r=>r.status === 'rejected') ? '<div role="status" class="erp-callout erp-callout--danger">بعض نتائج المحاسبة غير متاحة.</div>' : '';
      const hits = [];
      ((accRes && accRes.items) || []).slice(0, 4).forEach((a) => {
        hits.push({
          title: `🌳 ${a.account_code} — ${a.account_name}`,
          subtitle: a.is_posting ? 'حساب طرفي · عرض 360°' : 'حساب رئيسي تجميعي',
          badge: 'حساب',
          screen: 'ChartOfAccounts',
          d360Type: a.is_posting ? 'account' : '',
          d360Id: String(a.account_id || ''),
        });
      });
      ((cusRes && cusRes.items) || []).slice(0, 3).forEach((c) => {
        hits.push({
          title: `👤 ${c.customer_name}`,
          subtitle: `${c.customer_code || ''} · ${c.phone || 'عميل'}`,
          badge: 'عميل 360°',
          screen: 'Customers',
          d360Type: 'customer',
          d360Json: JSON.stringify(c),
        });
      });
      ((supRes && supRes.items) || []).slice(0, 3).forEach((s) => {
        hits.push({
          title: `🚚 ${s.supplier_name}`,
          subtitle: `${s.supplier_code || ''} · ${s.phone || 'مورد'}`,
          badge: 'مورد 360°',
          screen: 'Suppliers',
          d360Type: 'supplier',
          d360Json: JSON.stringify(s),
        });
      });
      if (!hits.length) return warning;
      return warning + `<div style="font-size:11.5px;color:var(--muted);padding:8px 10px 4px;border-top:1px dashed var(--border);margin-top:6px;">💼 نتائج النظام المحاسبي (ERP 360°)</div>` +
        hits.map((h) => `
          <div class="palette-item" data-screen="${esc(h.screen)}" data-d360-type="${esc(h.d360Type || '')}" data-d360-id="${esc(h.d360Id || '')}" data-d360-json="${esc(h.d360Json || '')}">
            <div style="min-width:0;">
              <div style="font-weight:700;font-size:13px;">${esc(h.title)}</div>
              <div style="font-size:11.5px;color:var(--muted);">${esc(h.subtitle)}</div>
            </div>
            <span class="pill pill-transfer">${esc(h.badge)}</span>
          </div>`).join('');
    } catch (err) {
      throw err;
    }
  }


  // ==========================================================
  // PHASE 4: OFFICIAL RTL A4 PRINTOUTS + OFFLINE QR + 80MM POS
  // ==========================================================
  function buildQrHtml(payload, caption) {
    if (window.OfflineQR && typeof window.OfflineQR.buildVerificationBadge === 'function') {
      return window.OfflineQR.buildVerificationBadge(String(payload || 'ERP'), caption || 'تحقق إلكتروني رسمي');
    }
    if (window.OfflineQR && typeof window.OfflineQR.toSvg === 'function') {
      return window.OfflineQR.toSvg(String(payload || 'ERP'), { size: 78 });
    }
    return '';
  }

  function buildA4Html(opts) {
    const o = opts || {};
    const title = escH(o.docTitle || 'مستند محاسبي رسمي');
    const docNo = escH(o.docNo || '—');
    const docDate = escH(o.docDate || new Date().toISOString().slice(0, 10));
    const subtitle = escH(o.subtitle || 'النظام المحاسبي وإدارة المخازن المتكامل');
    const qrHtml = buildQrHtml(o.qrPayload || `${o.docNo || 'DOC'}|${docDate}`, 'تحقق رقمي أوفلاين');

    const metaHtml = (o.metaRows || []).map((m) => `
      <div class="m-cell"><span class="m-lbl">${escH(m.label)}</span><span class="m-val">${escH(m.value)}</span></div>`).join('');

    const thHtml = (o.columns || []).map((c) => `<th>${escH(c)}</th>`).join('');
    const trHtml = (o.rows || []).map((r) => `<tr>${r.map((cell, ci) => `<td class="${(o.monoCols || []).includes(ci) ? 'mono' : ''}">${escH(cell)}</td>`).join('')}</tr>`).join('');
    const tfootHtml = o.tfootHtml || '';
    const tafqeetHtml = o.tafqeetText ? `<div class="tafqeet"><strong>المبلغ كتابةً:</strong> ${escH(o.tafqeetText)}</div>` : '';
    const sigs = o.signatures || ['إعداد المحاسب', 'المراجعة والتدقيق', 'الاعتماد والإدارة'];

    return `<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<title>${title} — ${docNo}</title>
<style>
  @page { size: A4 portrait; margin: 12mm; }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: 'IBM Plex Sans Arabic', 'Cairo', Tahoma, Arial, sans-serif; color: #0F172A; background: #FFFFFF; font-size: 12.5px; line-height: 1.55; }
  .a4-head { display: flex; justify-content: space-between; align-items: center; gap: 14px; border-bottom: 2px solid #0F172A; padding-bottom: 10px; margin-bottom: 14px; }
  .a4-brand h1 { margin: 0 0 4px 0; font-size: 19px; font-weight: 800; color: #0F172A; }
  .a4-brand .sub { font-size: 12px; color: #475569; }
  .a4-doc-pill { display: inline-block; margin-top: 6px; padding: 3px 10px; border: 1px solid #0F766E; color: #0B5550; font-weight: 700; font-size: 12px; }
  .a4-meta { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 14px; padding: 10px; background: #F8FAFC; border: 1px solid #CBD5E1; }
  .m-cell { display: flex; flex-direction: column; }
  .m-lbl { font-size: 10.5px; color: #64748B; }
  .m-val { font-weight: 700; color: #0F172A; }
  table { width: 100%; border-collapse: collapse; margin-bottom: 12px; }
  th { background: #F1F5F9; color: #0F172A; font-weight: 700; padding: 7px 8px; border: 1px solid #CBD5E1; text-align: right; font-size: 12px; }
  td { padding: 6px 8px; border: 1px solid #CBD5E1; vertical-align: top; }
  tfoot td { background: #F1F5F9; font-weight: 800; }
  .mono { font-family: 'IBM Plex Mono', Consolas, monospace; direction: ltr; unicode-bidi: embed; text-align: left; }
  .tafqeet { padding: 9px 12px; background: #F0FDF4; border: 1px solid #86EFAC; color: #14532D; font-size: 12.5px; margin-bottom: 16px; }
  .a4-sigs { display: grid; grid-template-columns: repeat(3, 1fr); gap: 18px; margin-top: 28px; text-align: center; }
  .sig-box { border-top: 1px dashed #64748B; padding-top: 6px; font-weight: 700; font-size: 12px; color: #334155; }
  .a4-foot { margin-top: 18px; padding-top: 6px; border-top: 1px solid #E2E8F0; display: flex; justify-content: space-between; font-size: 10.5px; color: #64748B; }
</style>
</head>
<body>
  <div class="a4-head">
    <div class="a4-brand">
      <h1>${title}</h1>
      <div class="sub">${subtitle}</div>
      <div class="a4-doc-pill">رقم المستند: ${docNo} · التاريخ: ${docDate}</div>
    </div>
    <div class="a4-qr">${qrHtml}</div>
  </div>
  ${metaHtml ? `<div class="a4-meta">${metaHtml}</div>` : ''}
  <table>
    <thead><tr>${thHtml}</tr></thead>
    <tbody>${trHtml}</tbody>
    ${tfootHtml ? `<tfoot>${tfootHtml}</tfoot>` : ''}
  </table>
  ${tafqeetHtml}
  <div class="a4-sigs">${sigs.map((s) => `<div class="sig-box">${escH(s)}</div>`).join('')}</div>
  <div class="a4-foot">
    <span>طُبع عبر النظام المحاسبي وإدارة المخازن الموحد</span>
    <span>تاريخ الطباعة: ${new Date().toISOString().slice(0, 16).replace('T', ' ')}</span>
  </div>
</body>
</html>`;
  }

  function buildPos80Html(opts) {
    const o = opts || {};
    const width = o.paperWidth === 58 ? 58 : 80;
    const branding = getPrintBranding();
    const invNo = escH(o.invoiceNo || 'POS');
    const dt = escH(o.date || new Date().toISOString().slice(0, 16).replace('T', ' '));
    const items = o.items || [];
    const total = Number(o.total || 0);
    const qrSvg = (window.OfflineQR && typeof window.OfflineQR.toSvg === 'function')
      ? window.OfflineQR.toSvg(`POS|${o.invoiceNo || 'POS'}|${dt}|${total.toFixed(4)}`, { size: 96 })
      : '';
    const taf = numberToArabicWords(total, o.currencyName || 'وحدة نقدية');
    return `<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<title>إيصال كاشير ${invNo}</title>
<style>
  @page { margin: 2mm; }
  body { margin: 0; width: ${width-4}mm; font-family: 'IBM Plex Sans Arabic', Tahoma, sans-serif; font-size: 11px; color: #000; background: #fff; }
  .c { text-align: center; }
  .hr { border-top: 1px dashed #000; margin: 6px 0; }
  table { width: 100%; border-collapse: collapse; font-size: 10.5px; }
  th, td { padding: 3px 2px; text-align: right; overflow-wrap:anywhere; }
  tr { break-inside:avoid; }
  thead { display:table-header-group; }
  .num { font-family: monospace; direction: ltr; text-align: left; }
  .tot { display: flex; justify-content: space-between; font-size: 13px; font-weight: 800; margin: 6px 0; }
</style>
</head>
<body>
  <div class="c">
    <div><strong>${escH(branding.orgName)}</strong></div>
    ${branding.phone?`<div>${escH(branding.phone)}</div>`:'' }
    <strong style="font-size:13px;">إيصال نقطة البيع السريع (POS)</strong>
    <div>رقم الفاتورة: ${invNo}</div>
    <div>التاريخ: ${dt}</div>
    ${o.customerName ? `<div>العميل: ${escH(o.customerName)}</div>` : ''}
    ${o.paymentLabel ? `<div>الدفع: ${escH(o.paymentLabel)}</div>` : ''}
    ${o.deviceLabel ? `<div>الجهاز: ${escH(o.deviceLabel)}</div>` : ''}
    ${o.cashierId != null ? `<div>معرف الكاشير: ${escH(String(o.cashierId))}</div>` : ''}
  </div>
  <div class="hr"></div>
  <table>
    <thead><tr><th>الصنف</th><th>ك</th><th>سعر</th><th>إجمالي</th></tr></thead>
    <tbody>
      ${items.map((x) => `<tr><td>${escH(x.item_name)}${x.unit_name?`<div>${escH(x.unit_name)}</div>`:''}</td><td class="num">${escH(String(x.qty))}</td><td class="num">${fmtN(x.price)}</td><td class="num">${fmtN(x.lineTotal ?? (x.qty * x.price))}</td></tr>`).join('')}
    </tbody>
  </table>
  <div class="hr"></div>
  ${o.discount!=null?`<div>الخصم: ${escH(String(o.discount))}</div>`:''}
  ${o.vat!=null?`<div>الضريبة: ${escH(String(o.vat))}</div>`:''}
  <div class="tot"><span>الإجمالي المطلوب:</span><span class="num">${fmtN(total)}</span></div>
  ${Array.isArray(o.payments)&&o.payments.length?`<table><tbody>${o.payments.map(p=>`<tr><td>${escH(({CASH:'نقدي',BANK:'بنكي (مسجل محاسبياً)',CREDIT:'آجل'})[p.method]||'غير محدد')}</td><td class="num">${escH(String(p.amount_base))}</td></tr>`).join('')}</tbody></table>`:''}
  ${o.cashReceived!=null?`<div>المستلم نقداً: ${escH(String(o.cashReceived))}</div>`:''}
  ${o.cashChange!=null?`<div>الباقي: ${escH(String(o.cashChange))}</div>`:''}
  ${taf ? `<div style="font-size:10px;margin-bottom:6px;">${escH(taf)}</div>` : ''}
  <div class="c" style="margin-top:8px;">${qrSvg}<div style="font-size:9.5px;margin-top:3px;">${escH(branding.footerNote)}</div></div>
</body>
</html>`;
  }

  function printHtmlDocument(htmlStr) {
    // Hidden iframe print (avoids popup blockers & works cleanly on Desktop/Mobile)
    const old = document.getElementById('erpPrintFrame');
    if (old) old.remove();
    const ifr = document.createElement('iframe');
    ifr.id = 'erpPrintFrame';
    ifr.style.cssText = 'position:fixed;right:-9999px;bottom:-9999px;width:0;height:0;border:0;';
    document.body.appendChild(ifr);
    const doc = ifr.contentWindow && ifr.contentWindow.document;
    if (!doc) return false;
    doc.open();
    doc.write(htmlStr);
    doc.close();
    setTimeout(() => {
      try {
        ifr.contentWindow.focus();
        ifr.contentWindow.print();
      } catch (_) {}
    }, 180);
    return true;
  }

  // Only the two report roots below are printable through this path.
  function printElement(root, title) {
    if (!root?.isConnected || !['accountantGuideRoot', 'vatReturnRoot'].includes(root.id)) return false;
    const report = root.cloneNode(true);
    report.querySelectorAll('button,script,iframe').forEach(node => node.remove());
    for (const input of report.querySelectorAll('input[type=date]')) {
      const date = document.createElement('bdi');
      date.dir = 'ltr';
      date.textContent = input.value;
      input.replaceWith(date);
    }
    return printHtmlDocument(`<!doctype html><html lang="ar" dir="rtl"><head>
      <meta charset="utf-8"><title>${escH(title)}</title><style>
      @page { size:A4; margin:12mm; }
      body { margin:0; font:12px/1.5 Arial,sans-serif; color:#111; overflow-wrap:anywhere; }
      table { border-collapse:collapse; table-layout:fixed; font-size:10px; }
      td,th { border:1px solid #999; padding:3px; }
      tr,li { break-inside:avoid; }
      h3,h4 { break-after:avoid; }
      .mono { direction:ltr; unicode-bidi:isolate; }
      div { overflow:visible!important; }
      </style></head><body>${report.outerHTML}</body></html>`);
  }

  function printJournal(j) {
    const html = buildA4Html({
      docTitle: 'قيد يومية عام (Journal Voucher)',
      docNo: j.journal_no,
      docDate: j.journal_date,
      metaRows: [
        { label: 'الفرع', value: j.branch_name || '—' },
        { label: 'المصدر', value: j.source_module || 'MANUAL' },
        { label: 'الحالة', value: j.status_ar || j.status || '—' },
        { label: 'البيان العام', value: j.description || '—' },
      ],
      columns: ['#', 'كود الحساب', 'اسم الحساب', 'مركز التكلفة', 'العملة', 'مدين (أساسي)', 'دائن (أساسي)'],
      monoCols: [0, 1, 5, 6],
      rows: (j.lines || []).map((ln) => [
        ln.line_no, ln.account_code, ln.account_name, ln.cost_center_name || '—',
        ln.currency_code || '', fmtN(ln.debit_base), fmtN(ln.credit_base),
      ]),
      tfootHtml: `<tr><td colspan="5">الإجمالي المتوازن بالعملة الأساسية</td><td class="mono">${fmtN(j.total_debit_base)}</td><td class="mono">${fmtN(j.total_credit_base)}</td></tr>`,
      tafqeetText: numberToArabicWords(j.total_debit_base, 'وحدة عملة أساسية'),
      qrPayload: `JV|${j.journal_no}|${j.journal_date}|${Number(j.total_debit_base || 0).toFixed(4)}`,
    });
    return printHtmlDocument(html);
  }

  function printVoucher(v) {
    const isRec = v.voucher_type === 'RECEIPT';
    const meta = [
      { label: 'طريقة السداد', value: v.payment_method_ar || v.payment_method || '—' },
      { label: isRec ? 'استلمنا من' : 'صُرف إلى', value: v.party_name || '—' },
      { label: 'الحساب المقابل', value: v.counter_account_name || v.counter_account_code || '—' },
      { label: 'الفرع', value: v.branch_name || '—' },
      { label: 'البيان', value: v.description || '—' },
      { label: 'الحالة', value: v.status_ar || v.status || '—' },
    ];
    if (v.cheque_no) meta.push({ label: 'رقم الشيك / الاستحقاق', value: `${v.cheque_no} (${v.cheque_due_date || '—'})` });
    const html = buildA4Html({
      docTitle: isRec ? 'سند قبض رسمي (Receipt Voucher)' : 'سند صرف رسمي (Payment Voucher)',
      docNo: v.voucher_no,
      docDate: v.voucher_date,
      metaRows: meta,
      columns: ['البيان', 'العملة', 'المبلغ بالعملة', 'سعر الصرف', 'المعادل بالأساسي'],
      monoCols: [2, 3, 4],
      rows: [[v.description || '—', v.currency_code || '', fmtN(v.amount_foreign), fmtN(v.exchange_rate, 6), fmtN(v.amount_base)]],
      tafqeetText: numberToArabicWords(v.amount_base, 'وحدة عملة أساسية'),
      qrPayload: `VCH|${v.voucher_no}|${v.voucher_date}|${Number(v.amount_base || 0).toFixed(4)}`,
      signatures: ['أمين الصندوق / المحاسب', 'المراجعة المالية', isRec ? 'توقيع الدافع' : 'توقيع المستلم'],
    });
    return printHtmlDocument(html);
  }

  function printPurchaseInvoice(inv) {
    const html = buildA4Html({
      docTitle: 'فاتورة مشتريات رسمية (Purchase Invoice)',
      docNo: inv.invoice_no,
      docDate: inv.invoice_date,
      metaRows: [
        { label: 'المورد', value: inv.supplier_name || '—' },
        { label: 'المخزن المستلم', value: inv.store_name || '—' },
        { label: 'طريقة السداد', value: inv.payment_type_ar || inv.payment_type || '—' },
        { label: 'فاتورة المورد', value: inv.supplier_invoice_no || '—' },
        { label: 'الحالة', value: inv.status_ar || inv.status || '—' },
      ],
      columns: ['كود الصنف', 'اسم الصنف', 'الوحدة', 'الكمية', 'سعر الوحدة', 'الإجمالي'],
      monoCols: [0, 3, 4, 5],
      rows: (inv.lines || []).map((ln) => [
        ln.item_code || '', ln.item_name || '', ln.unit_name || '', fmtN(ln.quantity), fmtN(ln.unit_price_foreign), fmtN(ln.line_total_base),
      ]),
      tfootHtml: `<tr><td colspan="5">صافي الفاتورة (${fmtN(inv.net_total_base)}) + تكاليف التوريد (${fmtN(inv.landed_cost_base || 0)}) = الإجمالي المرسمل</td><td class="mono">${fmtN(Number(inv.net_total_base || 0) + Number(inv.landed_cost_base || 0))}</td></tr>`,
      tafqeetText: numberToArabicWords(inv.net_total_base, 'وحدة عملة أساسية'),
      qrPayload: `PI|${inv.invoice_no}|${inv.invoice_date}|${Number(inv.net_total_base || 0).toFixed(4)}`,
    });
    return printHtmlDocument(html);
  }

  function printSalesInvoice(inv) {
    const html = buildA4Html({
      docTitle: 'فاتورة مبيعات رسمية (Sales Invoice)',
      docNo: inv.invoice_no,
      docDate: inv.invoice_date,
      metaRows: [
        { label: 'العميل', value: inv.customer_name || '—' },
        { label: 'المخزن', value: inv.store_name || '—' },
        { label: 'طريقة السداد', value: inv.payment_type_ar || inv.payment_type || '—' },
        { label: 'الخصم', value: fmtN(inv.discount_base || inv.discount_foreign || 0) },
        { label: 'الحالة', value: inv.status_ar || inv.status || '—' },
      ],
      columns: ['كود الصنف', 'اسم الصنف', 'الوحدة', 'الكمية', 'سعر البيع', 'الإجمالي'],
      monoCols: [0, 3, 4, 5],
      rows: (inv.lines || []).map((ln) => [
        ln.item_code || '', ln.item_name || '', ln.unit_name || '', fmtN(ln.quantity), fmtN(ln.unit_price_foreign), fmtN(ln.line_total_base),
      ]),
      tfootHtml: `<tr><td colspan="5">صافي فاتورة المبيعات المستحق</td><td class="mono">${fmtN(inv.net_total_base)}</td></tr>`,
      tafqeetText: numberToArabicWords(inv.net_total_base, 'وحدة عملة أساسية'),
      qrPayload: `SI|${inv.invoice_no}|${inv.invoice_date}|${Number(inv.net_total_base || 0).toFixed(4)}`,
    });
    return printHtmlDocument(html);
  }

  function printLedger(ledger) {
    const acc = ledger.account || {};
    const html = buildA4Html({
      docTitle: `كشف حساب الأستاذ العام — ${acc.account_code || ''} ${acc.account_name || ''}`,
      docNo: acc.account_code || 'LEDGER',
      docDate: `${ledger.date_from} → ${ledger.date_to}`,
      metaRows: [
        { label: 'الرصيد الافتتاحي', value: fmtN(ledger.opening_balance) },
        { label: 'إجمالي المدين / الدائن', value: `${fmtN(ledger.total_debit)} / ${fmtN(ledger.total_credit)}` },
        { label: 'الرصيد الختامي', value: fmtN(ledger.closing_balance) },
      ],
      columns: ['التاريخ', 'رقم القيد', 'البيان', 'مدين', 'دائن', 'الرصيد التراكمي'],
      monoCols: [0, 1, 3, 4, 5],
      rows: (ledger.rows || []).map((r) => [
        r.journal_date, r.journal_no, r.description || '—', fmtN(r.debit_base), fmtN(r.credit_base), fmtN(r.running_balance),
      ]),
      tfootHtml: `<tr><td colspan="3">الإجمالي والرصيد الختامي</td><td class="mono">${fmtN(ledger.total_debit)}</td><td class="mono">${fmtN(ledger.total_credit)}</td><td class="mono">${fmtN(ledger.closing_balance)}</td></tr>`,
      qrPayload: `LDG|${acc.account_code}|${ledger.date_from}|${ledger.date_to}|${Number(ledger.closing_balance || 0).toFixed(4)}`,
    });
    return printHtmlDocument(html);
  }

  function printFinancialReport(opts) {
    return printHtmlDocument(buildA4Html(opts));
  }

  function printPosReceipt80mm(opts) {
    return printHtmlDocument(buildPos80Html(opts));
  }

  window.arErr = arErr;
  window.GlassModalPro = {
    open: openGlassModal,
    askConfirm: openGlassConfirm,
    attachLegacy: attachLegacyDialog,
  };
  window.ErpFxPro = {
    animateCounters,
    stampSeal,
    enhanceCards,
  };
  window.ErpInputPro = {
    normalizeDigits,
    parseFinancialDecimal,
    invoicePreview,
    requireFinancialDecimal,
    parseInvoicePaste,
    attachInvoicePaste,
    attachDigitNormalizer,
    setFieldError,
    clearFieldError,
    clearAllErrors,
    setFieldWarn,
    clearFieldWarn,
    bindShortcuts,
    kbdBarHtml,
    numberToArabicWords,
  };
  window.ErpDrawer360 = {
    open: openDrawer,
    openAccount: openAccountDrawer,
    openCustomer: (cus, ctx) => openPartyDrawer('CUSTOMER', cus, ctx),
    openSupplier: (sup, ctx) => openPartyDrawer('SUPPLIER', sup, ctx),
    searchPaletteItems,
  };
  
  // v19.0 Phase 1 — Policy-driven Print Branding & Paper Size (A4 / 80MM / A5)
  function getPrintBranding() {
    const v = (window.ERP_POLICIES && window.ERP_POLICIES.values) || {};
    const paper = String(v.print_paper_size || 'A4').toUpperCase();
    const pageCss = paper === '80MM'
      ? '@page { size: 80mm auto; margin: 3mm; } body { max-width: 74mm; margin: 0 auto; font-size: 11px; }'
      : (paper === 'A5' ? '@page { size: A5; margin: 10mm; }' : '@page { size: A4; margin: 12mm; }');
    return {
      orgName: v.org_display_name || 'المنظومة الموحدة للحسابات والمخازن والأرشفة',
      phone: v.org_phone || '',
      address: v.org_address || '',
      taxNo: v.org_tax_no || '',
      footerNote: v.invoice_footer_note || 'شكراً لتعاملكم معنا',
      paperSize: paper,
      pageCss,
    };
  }

  window.ErpPrintPro = {
    getPrintBranding,
    buildA4Html,
    buildPos80Html,
    printHtmlDocument,
    printElement,
    printJournal,
    printVoucher,
    printPurchaseInvoice,
    printSalesInvoice,
    printLedger,
    printFinancialReport,
    printPosReceipt80mm,
  };
})();
