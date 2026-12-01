/* ============================================================================
 * barcode-pro.js (v11.0 Mobile Barcode & Camera Pro — 100% Offline)
 * - Pure Offline Code 128B SVG Generator with shape-rendering="crispEdges"
 * - Offline Short-Payload QR Code (ItemCode only) via window.OfflineQR
 * - Label Print Studio Modal: Single / Batch, Copies, QR / Code128 / Both,
 *   A4 (3x8 = 24 labels), Thermal 50x30mm, Thermal 40x25mm (@page CSS)
 * ============================================================================ */
(function () {
  'use strict';

  // Full Code 128 bar-width patterns (indices 0..106: 0..94 printable ASCII 32..126, 104=START_B, 106=STOP)
  const C128_PATTERNS = [
    '212222','222122','222221','121223','121322','131222','122213','122312','132212','221213',
    '221312','231212','112232','122132','122231','113222','123122','123221','223211','221132',
    '221231','213212','223112','312131','311222','321122','321221','312212','322112','322211',
    '212123','212321','232121','111323','131123','131321','112313','132113','132311','211313',
    '231113','231311','112133','112331','132131','113123','113321','133121','313121','211331',
    '231131','213113','213311','213131','311123','311321','331121','312113','312311','332111',
    '314111','221411','431111','111224','111422','121124','121421','141122','141221','112214',
    '112412','122114','122411','142112','142211','241211','221114','413111','241112','134111',
    '111242','121142','121241','114212','124112','124211','411212','421112','421211','212141',
    '214121','412121','111143','111341','131141','114113','114311','411113','411311','113141',
    '114131','311141','411131','211412','211214','211232','2331112',
  ];

  function encodeCode128B(text) {
    const clean = String(text || '').trim().replace(/[^\x20-\x7E]/g, '') || 'ITEM';
    const codes = [104]; // Start Code B
    let checksum = 104;
    for (let i = 0; i < clean.length; i++) {
      const v = clean.charCodeAt(i) - 32;
      codes.push(v);
      checksum += v * (i + 1);
    }
    codes.push(checksum % 103);
    codes.push(106); // Stop
    return codes;
  }

  function renderCode128SVG(text, opts = {}) {
    const height = Number(opts.height || 44);
    const barW = Number(opts.moduleWidth || 1.6);
    const quiet = Number(opts.quietZone || 10);
    const codes = encodeCode128B(text);
    let x = quiet;
    const rects = [];
    for (const c of codes) {
      const pat = C128_PATTERNS[c] || '';
      for (let i = 0; i < pat.length; i++) {
        const w = Number(pat[i]) * barW;
        if (i % 2 === 0) {
          rects.push(`<rect x="${x.toFixed(2)}" y="0" width="${w.toFixed(2)}" height="${height}" fill="#000"/>`);
        }
        x += w;
      }
    }
    const totalW = Math.ceil(x + quiet);
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${totalW} ${height}" width="100%" height="${height}" shape-rendering="crispEdges" role="img" aria-label="Barcode ${escapeXml(text)}" style="display:block;max-width:100%;background:#fff;">${rects.join('')}</svg>`;
  }

  function renderQrSVG(text, sizePx = 68) {
    if (window.OfflineQR && typeof window.OfflineQR.renderSVG === 'function') {
      return window.OfflineQR.renderSVG(String(text || ''), sizePx);
    }
    return renderCode128SVG(text, { height: sizePx });
  }

  function escapeXml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function buildLabelCardHtml(item, cfg) {
    const code = String(item.item_code || '').trim();
    const name = String(item.item_name || '').trim();
    const unit = String(item.unit_name || '').trim();
    const org = String(cfg.orgName || '').trim();
    const sym = cfg.symbol || 'both';
    const isThermal = cfg.template !== 'a4';
    const qrSize = isThermal ? 48 : 58;
    const barH = isThermal ? 32 : 38;

    let visual = '';
    if (sym === 'qr') {
      visual = `<div class="lbl-qr">${renderQrSVG(code, qrSize)}</div>`;
    } else if (sym === 'c128') {
      visual = `<div class="lbl-bar">${renderCode128SVG(code, { height: barH, moduleWidth: isThermal ? 1.35 : 1.5 })}</div>`;
    } else {
      visual = `<div class="lbl-both">
        <div class="lbl-bar">${renderCode128SVG(code, { height: barH, moduleWidth: isThermal ? 1.25 : 1.4 })}</div>
        <div class="lbl-qr">${renderQrSVG(code, qrSize)}</div>
      </div>`;
    }

    return `
      <div class="lbl-card">
        ${org ? `<div class="lbl-org">${escapeXml(org)}</div>` : ''}
        <div class="lbl-name">${escapeXml(name)}</div>
        ${visual}
        <div class="lbl-foot">
          <span class="lbl-code">${escapeXml(code)}</span>
          ${unit ? `<span class="lbl-unit">${escapeXml(unit)}</span>` : ''}
        </div>
      </div>`;
  }

  function openPrintLabelsWindow(itemsWithCopies, cfg) {
    const cards = [];
    for (const entry of itemsWithCopies) {
      const copies = Math.max(1, Math.min(200, Number(entry.copies) || 1));
      for (let i = 0; i < copies; i++) {
        cards.push(buildLabelCardHtml(entry.item, cfg));
      }
    }
    if (!cards.length) return;

    const tpl = cfg.template || 'a4';
    let pageCss = '';
    if (tpl === 'thermal50x30') {
      pageCss = `
        @page { size: 50mm 30mm; margin: 0; }
        body { margin: 0; padding: 0; background: #fff; }
        .sheet { display: block; }
        .lbl-card { width: 50mm; height: 30mm; box-sizing: border-box; padding: 1.5mm 2mm; page-break-after: always; display: flex; flex-direction: column; justify-content: space-between; border: none; }
        .lbl-org { font-size: 6.5pt; color: #334155; text-align: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .lbl-name { font-size: 8pt; font-weight: 700; text-align: center; line-height: 1.2; max-height: 2.4em; overflow: hidden; }
        .lbl-foot { display: flex; justify-content: space-between; font-size: 7pt; font-family: monospace; font-weight: 700; }
      `;
    } else if (tpl === 'thermal40x25') {
      pageCss = `
        @page { size: 40mm 25mm; margin: 0; }
        body { margin: 0; padding: 0; background: #fff; }
        .sheet { display: block; }
        .lbl-card { width: 40mm; height: 25mm; box-sizing: border-box; padding: 1mm 1.5mm; page-break-after: always; display: flex; flex-direction: column; justify-content: space-between; border: none; }
        .lbl-org { display: none; }
        .lbl-name { font-size: 7pt; font-weight: 700; text-align: center; line-height: 1.15; max-height: 2.3em; overflow: hidden; }
        .lbl-foot { display: flex; justify-content: space-between; font-size: 6.5pt; font-family: monospace; font-weight: 700; }
      `;
    } else {
      pageCss = `
        @page { size: A4 portrait; margin: 8mm; }
        body { margin: 0; padding: 10px; background: #f8fafc; }
        .sheet { display: grid; grid-template-columns: repeat(3, 1fr); gap: 4mm; max-width: 194mm; margin: 0 auto; }
        .lbl-card { background: #fff; border: 0.4pt dashed #94a3b8; border-radius: 2mm; padding: 2.5mm 3mm; min-height: 31mm; box-sizing: border-box; display: flex; flex-direction: column; justify-content: space-between; break-inside: avoid; }
        .lbl-org { font-size: 7pt; color: #475569; text-align: center; }
        .lbl-name { font-size: 9pt; font-weight: 700; text-align: center; line-height: 1.25; margin: 1mm 0; }
        .lbl-foot { display: flex; justify-content: space-between; font-size: 8pt; font-family: monospace; font-weight: 700; border-top: 0.3pt solid #e2e8f0; padding-top: 1mm; }
      `;
    }

    const html = `<!doctype html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="utf-8">
  <title>طباعة ملصقات الباركود والـ QR</title>
  <style>
    * { box-sizing: border-box; }
    body { font-family: 'Segoe UI', Tahoma, Arial, sans-serif; color: #0f172a; }
    .no-print { display: flex; gap: 10px; justify-content: center; padding: 10px; margin-bottom: 10px; background: #0f172a; color: #f8fafc; border-radius: 10px; }
    .no-print button { padding: 7px 18px; border-radius: 8px; border: 0; background: #0ea5e9; color: #fff; font-weight: 700; cursor: pointer; font-family: inherit; }
    .lbl-both { display: flex; align-items: center; justify-content: space-between; gap: 2mm; }
    .lbl-bar { flex: 1; min-width: 0; }
    .lbl-qr { flex-shrink: 0; display: flex; align-items: center; justify-content: center; }
    .lbl-qr svg { display: block; }
    ${pageCss}
    @media print { .no-print { display: none !important; } body { background: #fff; padding: 0; } }
  </style>
</head>
<body>
  <div class="no-print">
    <span>إجمالي الملصقات الجاهزة للطباعة: <strong>${cards.length}</strong></span>
    <button type="button" onclick="window.print()">🖨️ طباعة الآن</button>
    <button type="button" onclick="window.close()" style="background:#475569;">إغلاق</button>
  </div>
  <div class="sheet">${cards.join('')}</div>
</body>
</html>`;

    const win = window.open('', '_blank', 'width=960,height=720');
    if (!win) {
      if (window.showToast) window.showToast('يرجى السماح بفتح النوافذ المنبثقة للطباعة.', 'error');
      return;
    }
    win.document.open();
    win.document.write(html);
    win.document.close();
  }

  function openLabelStudioModal(itemsList, preselectedIds = [], orgName = '') {
    let bd = document.getElementById('barcodeStudioBackdrop');
    if (bd) bd.remove();
    bd = document.createElement('div');
    bd.id = 'barcodeStudioBackdrop';
    bd.className = 'modal-backdrop open';
    bd.style.zIndex = '1660';

    const selectedSet = new Set((preselectedIds || []).map(Number));
    const list = (itemsList || []).filter((x) => x && x.is_active !== false);
    if (!selectedSet.size && list.length === 1) selectedSet.add(Number(list[0].item_id));

    bd.innerHTML = `
      <div class="panel modal-box" data-accent="in" style="max-width:780px;">
        <div class="section-head" style="margin-bottom:14px;">
          <h3>🏷️ استوديو طباعة ملصقات الباركود والـ QR</h3>
          <button id="bsCloseBtn" type="button" class="btn btn-ghost btn-sm">✕</button>
        </div>

        <div class="form-grid-2" style="margin-bottom:12px;">
          <div class="field">
            <label>قالب الورق / الطابعة</label>
            <select id="bsTemplate" class="select">
              <option value="a4">ورق ملصقات A4 (شبكة 3×8 = 24 ملصقاً)</option>
              <option value="thermal50x30">طابعة حرارية — 50×30 مم</option>
              <option value="thermal40x25">طابعة حرارية — 40×25 مم</option>
            </select>
          </div>
          <div class="field">
            <label>نوع الرمز</label>
            <select id="bsSymbol" class="select">
              <option value="both">QR Code + باركود Code 128 معاً</option>
              <option value="qr">QR Code فقط (الأسرع لكاميرا الجوال)</option>
              <option value="c128">باركود Code 128 فقط (للقارئ الليزري)</option>
            </select>
          </div>
          <div class="field">
            <label>اسم المؤسسة على الملصق (اختياري)</label>
            <input id="bsOrg" class="input" value="${escapeXml(orgName)}" placeholder="اتركه فارغاً لإخفاء اسم المؤسسة">
          </div>
          <div class="field">
            <label>تحديد سريع للأصناف</label>
            <div style="display:flex;gap:8px;align-items:center;">
              <button id="bsSelAll" type="button" class="btn btn-sm">تحديد الكل</button>
              <button id="bsSelNone" type="button" class="btn btn-sm">إلغاء الكل</button>
            </div>
          </div>
        </div>

        <div id="bsPreviewWrap" style="margin-bottom:12px;padding:10px;border-radius:12px;background:var(--surface-2);border:1px solid var(--border);display:flex;align-items:center;justify-content:center;"></div>

        <div class="table-wrap" style="max-height:240px;margin-bottom:14px;">
          <table>
            <thead>
              <tr><th style="width:42px;">تحديد</th><th>الكود</th><th>اسم الصنف</th><th style="width:110px;">عدد النسخ</th></tr>
            </thead>
            <tbody id="bsItemsBody">
              ${list.map((it) => {
                const chk = selectedSet.has(Number(it.item_id)) ? 'checked' : '';
                return `<tr>
                  <td><input type="checkbox" class="perm-check bs-chk" data-id="${it.item_id}" ${chk}></td>
                  <td class="mono">${escapeXml(it.item_code)}</td>
                  <td>${escapeXml(it.item_name)}</td>
                  <td><input type="number" min="1" max="200" value="1" class="input mono bs-qty" data-id="${it.item_id}" style="padding:4px 8px;"></td>
                </tr>`;
              }).join('') || '<tr><td colspan="4" style="text-align:center;color:var(--muted);">لا توجد أصناف نشطة للطباعة</td></tr>'}
            </tbody>
          </table>
        </div>

        <div style="display:flex;justify-content:flex-end;gap:10px;">
          <button id="bsCancelBtn" type="button" class="btn">إلغاء</button>
          <button id="bsPrintBtn" type="button" class="btn btn-primary">🖨️ معاينة وطباعة الملصقات</button>
        </div>
      </div>`;

    document.body.appendChild(bd);
    const close = () => bd.remove();
    bd.querySelector('#bsCloseBtn').addEventListener('click', close);
    bd.querySelector('#bsCancelBtn').addEventListener('click', close);
    bd.addEventListener('click', (e) => { if (e.target === bd) close(); });

    const renderPreview = () => {
      const sample = list.find((x) => bd.querySelector(`.bs-chk[data-id="${x.item_id}"]`)?.checked) || list[0];
      const box = bd.querySelector('#bsPreviewWrap');
      if (!sample) {
        box.innerHTML = '<span style="color:var(--muted);font-size:12.5px;">اختر صنفاً لمعاينة الملصق</span>';
        return;
      }
      const cfg = {
        template: bd.querySelector('#bsTemplate').value,
        symbol: bd.querySelector('#bsSymbol').value,
        orgName: bd.querySelector('#bsOrg').value,
      };
      box.innerHTML = `<div style="background:#fff;color:#0f172a;padding:10px 14px;border-radius:10px;width:240px;box-shadow:0 6px 20px rgba(0,0,0,0.35);">${buildLabelCardHtml(sample, cfg)}</div>`;
    };

    bd.querySelector('#bsTemplate').addEventListener('change', renderPreview);
    bd.querySelector('#bsSymbol').addEventListener('change', renderPreview);
    bd.querySelector('#bsOrg').addEventListener('input', renderPreview);
    bd.querySelector('#bsSelAll').addEventListener('click', () => {
      bd.querySelectorAll('.bs-chk').forEach((c) => { c.checked = true; });
      renderPreview();
    });
    bd.querySelector('#bsSelNone').addEventListener('click', () => {
      bd.querySelectorAll('.bs-chk').forEach((c) => { c.checked = false; });
      renderPreview();
    });
    bd.querySelectorAll('.bs-chk').forEach((c) => c.addEventListener('change', renderPreview));
    renderPreview();

    bd.querySelector('#bsPrintBtn').addEventListener('click', () => {
      const chosen = [];
      for (const it of list) {
        const chk = bd.querySelector(`.bs-chk[data-id="${it.item_id}"]`);
        if (chk && chk.checked) {
          const qtyEl = bd.querySelector(`.bs-qty[data-id="${it.item_id}"]`);
          chosen.push({ item: it, copies: Number(qtyEl && qtyEl.value) || 1 });
        }
      }
      if (!chosen.length) {
        if (window.showToast) window.showToast('يرجى تحديد صنف واحد على الأقل لطباعة ملصقه.', 'error');
        return;
      }
      openPrintLabelsWindow(chosen, {
        template: bd.querySelector('#bsTemplate').value,
        symbol: bd.querySelector('#bsSymbol').value,
        orgName: bd.querySelector('#bsOrg').value,
      });
    });
  }

  window.BarcodePro = {
    encodeCode128B,
    renderCode128SVG,
    renderQrSVG,
    openLabelStudioModal,
    openPrintLabelsWindow,
  };
})();
