(() => {
  'use strict';

  function getTooltip() {
    let tip = document.getElementById('fxChartTooltip');
    if (!tip) {
      tip = document.createElement('div');
      tip.id = 'fxChartTooltip';
      tip.className = 'fx-chart-tooltip';
      tip.style.cssText = 'position:fixed;top:-9999px;left:-9999px;pointer-events:none;z-index:260;';
      document.body.appendChild(tip);
    }
    return tip;
  }

  function showTip(e, html) {
    const tip = getTooltip();
    tip.innerHTML = html;
    tip.classList.add('show');
    const pad = 14;
    let x = e.clientX + pad;
    let y = e.clientY - 12;
    const r = tip.getBoundingClientRect();
    if (x + r.width > window.innerWidth - 12) x = e.clientX - r.width - pad;
    if (y + r.height > window.innerHeight - 12) y = window.innerHeight - r.height - 12;
    if (y < 12) y = 12;
    tip.style.left = `${x}px`;
    tip.style.top = `${y}px`;
  }

  function hideTip() {
    const tip = document.getElementById('fxChartTooltip');
    if (tip) { tip.classList.remove('show'); tip.style.top = '-9999px'; tip.style.left = '-9999px'; }
  }

  function smoothPath(points) {
    if (!points.length) return '';
    if (points.length === 1) return `M ${points[0].x} ${points[0].y}`;
    let d = `M ${points[0].x.toFixed(1)} ${points[0].y.toFixed(1)}`;
    for (let i = 0; i < points.length - 1; i++) {
      const p0 = points[i === 0 ? i : i - 1];
      const p1 = points[i];
      const p2 = points[i + 1];
      const p3 = points[i + 2 < points.length ? i + 2 : i + 1];
      const cp1x = p1.x + (p2.x - p0.x) / 6;
      const cp1y = p1.y + (p2.y - p0.y) / 6;
      const cp2x = p2.x - (p3.x - p1.x) / 6;
      const cp2y = p2.y - (p3.y - p1.y) / 6;
      d += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
    }
    return d;
  }

  // ---------------- 1. NEON SPLINE AREA CHART WITH GLASS TOOLTIP ----------------
  function renderDailySplineChart(container, dailyMovements) {
    if (!container) return;
    if (!dailyMovements || dailyMovements.length === 0) {
      container.innerHTML = '<div style="padding:56px 16px;text-align:center;color:var(--muted);">لا توجد حركات مسجلة خلال الشهر المحدد.</div>';
      return;
    }

    const byDay = new Map();
    dailyMovements.forEach((pt) => {
      if (!byDay.has(pt.day_no)) byDay.set(pt.day_no, { IN: 0, OUT: 0, TRANSFER: 0 });
      const rec = byDay.get(pt.day_no);
      if (pt.trans_type in rec) rec[pt.trans_type] = pt.count;
    });

    const days = Array.from(byDay.keys()).sort((a, b) => a - b);
    const maxVal = Math.max(4, ...days.map((d) => Math.max(byDay.get(d).IN, byDay.get(d).OUT, byDay.get(d).TRANSFER)));
    const W = 720, H = 265, padL = 40, padR = 24, padT = 22, padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const baseY = padT + plotH;

    const getX = (idx) => days.length === 1 ? padL + plotW / 2 : padL + (idx * plotW) / (days.length - 1);
    const getY = (val) => padT + plotH - (val / maxVal) * plotH;

    const seriesDefs = [
      { key: 'IN', label: 'قبض', color: '#10B981', gradId: 'gIn' },
      { key: 'OUT', label: 'صرف', color: '#F43F5E', gradId: 'gOut' },
      { key: 'TRANSFER', label: 'تحويل', color: '#0EA5E9', gradId: 'gTrf' },
    ];

    let svg = `<svg class="pro-svg" viewBox="0 0 ${W} ${H}" width="100%">
      <defs>
        <linearGradient id="gIn" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#10B981" stop-opacity="0.34"/><stop offset="100%" stop-color="#10B981" stop-opacity="0.01"/></linearGradient>
        <linearGradient id="gOut" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#F43F5E" stop-opacity="0.30"/><stop offset="100%" stop-color="#F43F5E" stop-opacity="0.01"/></linearGradient>
        <linearGradient id="gTrf" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#0EA5E9" stop-opacity="0.30"/><stop offset="100%" stop-color="#0EA5E9" stop-opacity="0.01"/></linearGradient>
        <filter id="neonGlow" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="2.4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
      </defs>`;

    for (let i = 0; i <= 4; i++) {
      const y = padT + (plotH * i) / 4;
      const val = Math.round(maxVal * (1 - i / 4));
      svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--border)" stroke-dasharray="3 4" stroke-width="1"/>`;
      svg += `<text x="${padL - 9}" y="${y + 4}" text-anchor="end" fill="var(--muted)" font-size="11.5" font-family="IBM Plex Mono, monospace">${val}</text>`;
    }

    seriesDefs.forEach((s) => {
      const pts = days.map((d, idx) => ({ x: getX(idx), y: getY(byDay.get(d)[s.key] || 0) }));
      const lineD = smoothPath(pts);
      const areaD = `${lineD} L ${pts[pts.length - 1].x.toFixed(1)} ${baseY} L ${pts[0].x.toFixed(1)} ${baseY} Z`;
      svg += `<path d="${areaD}" fill="url(#${s.gradId})"/>`;
      svg += `<path class="fx-spline-line" d="${lineD}" fill="none" stroke="${s.color}" stroke-width="2.8" stroke-linecap="round" filter="url(#neonGlow)"/>`;
      pts.forEach((p, idx) => {
        const val = byDay.get(days[idx])[s.key] || 0;
        if (val > 0) {
          svg += `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4.2" fill="var(--bg-solid)" stroke="${s.color}" stroke-width="2.4"/>`;
        }
      });
    });

    // Hover columns & X labels
    const colW = days.length > 1 ? plotW / (days.length - 1) : plotW;
    days.forEach((d, idx) => {
      const cx = getX(idx);
      svg += `<text x="${cx.toFixed(1)}" y="${H - 10}" text-anchor="middle" fill="var(--muted)" font-size="12" font-family="IBM Plex Mono, monospace">${d}</text>`;
      svg += `<line class="fx-crosshair" data-day="${d}" x1="${cx.toFixed(1)}" y1="${padT}" x2="${cx.toFixed(1)}" y2="${baseY}" stroke="var(--primary)" stroke-width="1.2" stroke-dasharray="4 3" opacity="0"/>`;
      svg += `<rect class="fx-hit-col" data-day="${d}" x="${(cx - colW / 2).toFixed(1)}" y="${padT}" width="${colW.toFixed(1)}" height="${plotH}" fill="transparent" style="cursor:crosshair;"/>`;
    });

    svg += '</svg>';
    container.innerHTML = svg;

    container.querySelectorAll('.fx-hit-col').forEach((rect) => {
      const day = Number(rect.dataset.day);
      const rec = byDay.get(day);
      const total = rec.IN + rec.OUT + rec.TRANSFER;
      const line = container.querySelector(`.fx-crosshair[data-day="${day}"]`);
      rect.addEventListener('pointermove', (e) => {
        if (line) line.setAttribute('opacity', '0.85');
        showTip(e, `
          <div style="font-weight:700;margin-bottom:6px;border-bottom:1px solid var(--border);padding-bottom:4px;">حركات يوم ${day}</div>
          <div class="tip-row"><span style="color:#10B981;">● قبض (IN)</span><strong class="mono">${rec.IN}</strong></div>
          <div class="tip-row"><span style="color:#F43F5E;">● صرف (OUT)</span><strong class="mono">${rec.OUT}</strong></div>
          <div class="tip-row"><span style="color:#0EA5E9;">● تحويل</span><strong class="mono">${rec.TRANSFER}</strong></div>
          <div class="tip-row" style="margin-top:5px;padding-top:4px;border-top:1px dashed var(--border);"><span>الإجمالي</span><strong class="mono">${total}</strong></div>
        `);
      });
      rect.addEventListener('pointerleave', () => {
        if (line) line.setAttribute('opacity', '0');
        hideTip();
      });
    });
  }

  // ---------------- 2. GLOWING RADIAL DONUT CHART ----------------
  function renderDonutChart(container, segments, centerLabel) {
    if (!container) return;
    const total = segments.reduce((acc, s) => acc + (Number(s.value) || 0), 0);
    const denominator = total || 1;
    const r = 68, cx = 92, cy = 92, circ = 2 * Math.PI * r;
    let offset = 0;

    const arcs = segments.map((s) => {
      const val = Number(s.value) || 0;
      const pct = Math.round((val / denominator) * 100);
      const len = (val / denominator) * circ;
      const html = `<circle class="fx-donut-seg" data-label="${s.label}" data-val="${val}" data-pct="${pct}" cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${s.color}" stroke-width="17" stroke-dasharray="${len.toFixed(1)} ${(circ - len).toFixed(1)}" stroke-dashoffset="${(-offset).toFixed(1)}" transform="rotate(-90 ${cx} ${cy})" style="cursor:pointer;"/>`;
      offset += len;
      return { ...s, pct, html };
    });

    container.innerHTML = `
      <div class="donut-wrap">
        <svg viewBox="0 0 184 184" width="176" height="176" style="flex-shrink:0;">
          <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="var(--border)" stroke-width="17"/>
          ${arcs.map((a) => a.html).join('')}
          <text x="${cx}" y="${cy - 4}" text-anchor="middle" fill="var(--text)" font-size="24" font-weight="700" font-family="IBM Plex Mono, monospace">${total}</text>
          <text x="${cx}" y="${cy + 16}" text-anchor="middle" fill="var(--muted)" font-size="11.5" font-family="IBM Plex Sans Arabic, sans-serif">${centerLabel}</text>
        </svg>
        <div class="donut-legend">
          ${arcs.map((a) => `
            <div class="legend-row">
              <span style="display:flex;align-items:center;gap:8px;"><span class="dot" style="color:${a.color};"></span>${a.label}</span>
              <span class="mono" style="font-weight:700;">${a.value} <span style="color:var(--muted);font-weight:400;">(${a.pct}%)</span></span>
            </div>`).join('')}
        </div>
      </div>`;

    container.querySelectorAll('.fx-donut-seg').forEach((seg) => {
      seg.addEventListener('pointermove', (e) => {
        showTip(e, `<strong>${seg.dataset.label}</strong><div class="mono" style="margin-top:4px;">العدد: ${seg.dataset.val} (${seg.dataset.pct}%)</div>`);
      });
      seg.addEventListener('pointerleave', hideTip);
    });
  }

  // ---------------- 3. SEMI-CIRCULAR ARC TELEMETRY GAUGES ----------------
  function renderArcGauges(container, gauges) {
    if (!container) return;
    const r = 52, circ = Math.PI * r;
    container.innerHTML = `<div class="gauges-grid">${gauges.map((g) => {
      const known = g.pct != null && Number.isFinite(Number(g.pct));
      const pct = known ? Math.max(0, Math.min(100, Number(g.pct))) : 0;
      const fill = (pct / 100) * circ;
      return `
        <div class="gauge-item">
          <svg viewBox="0 0 130 82" width="136" height="86">
            <path d="M 13 68 A 52 52 0 0 1 117 68" fill="none" stroke="var(--border)" stroke-width="11" stroke-linecap="round"/>
            <path class="fx-gauge-arc" d="M 13 68 A 52 52 0 0 1 117 68" fill="none" stroke="${g.color}" stroke-width="11" stroke-linecap="round" stroke-dasharray="${fill.toFixed(1)} ${circ.toFixed(1)}"/>
            <text x="65" y="60" text-anchor="middle" fill="var(--text)" font-size="20" font-weight="700" font-family="IBM Plex Mono, monospace">${known ? pct + '%' : '—'}</text>
          </svg>
          <div style="font-size:13px;font-weight:700;color:var(--text);margin-top:2px;">${g.title}</div>
          <div style="font-size:11.5px;color:var(--muted);">${g.sub}</div>
        </div>`;
    }).join('')}</div>`;
  }

  // ---------------- 4. MINI KPI SPARKLINES ----------------
  function renderKpiSparkline(cardEl, series, color) {
    if (!cardEl) return;
    let wrap = cardEl.querySelector('.kpi-spark');
    if (!wrap) {
      wrap = document.createElement('div');
      wrap.className = 'kpi-spark';
      cardEl.appendChild(wrap);
    }
    const max = Math.max(1, ...series);
    const min = Math.min(...series);
    const span = Math.max(1, max - min);
    const W = 180, H = 34;
    const pts = series.map((v, i) => ({
      x: (i * W) / Math.max(1, series.length - 1),
      y: H - 4 - ((v - min) / span) * (H - 10),
    }));
    const d = smoothPath(pts);
    const gid = `sp_${Math.random().toString(36).slice(2, 7)}`;
    wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="34" preserveAspectRatio="none">
      <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${color}" stop-opacity="0.32"/><stop offset="100%" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
      <path d="${d} L ${W} ${H} L 0 ${H} Z" fill="url(#${gid})"/>
      <path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round"/>
    </svg>`;
  }

  // ---------------- 5. HORIZONTAL GRADIENT BAR CHART (ARCHIVE / STORES) ----------------
  function renderHorizontalBars(container, items, color = '#0EA5E9') {
    if (!container) return;
    const max = Math.max(1, ...items.map((x) => Number(x.count) || 0));
    container.innerHTML = `<div class="hbar-list">${items.map((x) => {
      const pct = Math.max(6, Math.round(((Number(x.count) || 0) / max) * 100));
      return `
        <div class="hbar-row">
          <div class="hbar-top"><span>${x.label}</span><strong class="mono">${x.count}</strong></div>
          <div class="hbar-track"><div class="hbar-fill" style="width:${pct}%;background:linear-gradient(90deg, ${color}, #10B981);"></div></div>
        </div>`;
    }).join('') || '<div style="color:var(--muted);">لا توجد بيانات</div>'}</div>`;
  }

  window.ChartsPro = {
    renderDailySplineChart,
    renderDonutChart,
    renderArcGauges,
    renderKpiSparkline,
    renderHorizontalBars,
  };
})();
