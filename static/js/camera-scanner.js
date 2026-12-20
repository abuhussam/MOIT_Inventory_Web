/* ============================================================================
 * camera-scanner.js (v11.0 Mobile Barcode & Camera Pro — Android Chrome Ready)
 * - WebRTC getUserMedia (environment 1280x720 + continuous focus + torch)
 * - Native Chrome Android BarcodeDetector API throttled at 150ms (6-7 FPS)
 * - Web Audio API Beep + navigator.vibrate(70) + 1.2s Cooldown
 * - Strict MediaStreamTrack.stop() cleanup on close & visibilitychange
 * - Parallel USB/Bluetooth Keyboard-Wedge Scanner + Manual Code Fallback
 * - Last-5-Scans Ribbon with 1-Tap Undo (-1)
 * ============================================================================ */
(function () {
  'use strict';

  function playBeep(ok = true) {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = ok ? 'sine' : 'sawtooth';
      osc.frequency.value = ok ? 1046 : 260;
      gain.gain.value = 0.14;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + (ok ? 0.09 : 0.22));
      setTimeout(() => { try { ctx.close(); } catch (_) {} }, 350);
    } catch (_) {}
  }

  function vibrate(ms = 70) {
    try {
      if (navigator && typeof navigator.vibrate === 'function') navigator.vibrate(ms);
    } catch (_) {}
  }

  function openScannerModal(opts = {}) {
    const title = opts.title || '📷 الماسح الضوئي للباركود وQR';
    const continuous = Boolean(opts.continuous);
    const showModeToggle = Boolean(opts.showModeToggle);
    const onCode = typeof opts.onCode === 'function' ? opts.onCode : async () => ({ ok: true });
    const onUndo = typeof opts.onUndo === 'function' ? opts.onUndo : null;

    let bd = document.getElementById('cameraScannerBackdrop');
    if (bd) {
      bd.querySelector('#csCloseBtn')?.click();
      if (bd.isConnected) bd.remove();
    }
    bd = document.createElement('div');
    bd.id = 'cameraScannerBackdrop';
    bd.className = 'modal-backdrop open';
    bd.style.zIndex = '1720';

    bd.innerHTML = `
      <div class="panel modal-box" data-accent="in" style="max-width:560px;padding:18px;">
        <div class="section-head" style="margin-bottom:10px;">
          <h3 style="font-size:16px;"></h3>
          <button id="csCloseBtn" type="button" class="btn btn-ghost btn-sm">✕</button>
        </div>

        ${showModeToggle ? `
          <div style="display:flex;gap:8px;margin-bottom:10px;">
            <button type="button" id="csModeAuto" class="btn btn-sm btn-primary" style="flex:1;">⚡ وضع العدّ السريع (+1 تلقائياً)</button>
            <button type="button" id="csModeQty" class="btn btn-sm" style="flex:1;">✏️ وضع إدخال الكمية يدوياً</button>
          </div>
        ` : ''}

        <div class="cam-stage" style="position:relative;border-radius:14px;overflow:hidden;background:#020617;border:1.5px solid rgba(56,189,248,0.45);aspect-ratio:4/3;display:flex;align-items:center;justify-content:center;margin-bottom:10px;">
          <video id="csVideo" playsinline autoplay muted style="width:100%;height:100%;object-fit:cover;display:none;"></video>
          <div id="csReticle" style="position:absolute;inset:18% 12%;border:2px solid #34D399;border-radius:14px;box-shadow:0 0 0 9999px rgba(2,6,23,0.42),0 0 22px rgba(16,185,129,0.45);pointer-events:none;display:none;">
            <div style="position:absolute;left:6%;right:6%;top:50%;height:2px;background:linear-gradient(90deg,transparent,#34D399,#38BDF8,transparent);box-shadow:0 0 10px #34D399;"></div>
          </div>
          <div id="csCamStatus" style="padding:18px;text-align:center;color:#CBD5E1;font-size:13px;line-height:1.7;">
            جاري تهيئة الكاميرا...
          </div>
        </div>

        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;">
          <button type="button" id="csTorchBtn" class="btn btn-sm" style="flex:1;display:none;">🔦 الفلاش</button>
          <button type="button" id="csFlipBtn" class="btn btn-sm" style="flex:1;display:none;">🔄 تبديل الكاميرا</button>
        </div>

        <form id="csManualForm" style="display:flex;gap:8px;margin-bottom:10px;">
          <input id="csManualInput" class="input mono" style="flex:1;" placeholder="أو امسح بقارئ USB/Bluetooth أو اكتب كود الصنف..." autocomplete="off">
          <button type="submit" class="btn btn-primary btn-sm">تأكيد</button>
        </form>

        <div id="csResultCard" style="display:none;padding:10px 12px;border-radius:12px;background:rgba(16,185,129,0.14);border:1px solid rgba(52,211,153,0.45);margin-bottom:10px;font-size:13px;"></div>
        <div id="csHistoryBox" style="display:none;flex-direction:column;gap:6px;max-height:140px;overflow-y:auto;"></div>
      </div>`;

    document.body.appendChild(bd);

    let stream = null;
    let generation = 0;
    let scanTimer = null;
    let detector = null;
    let facingMode = 'environment';
    let torchOn = false;
    let scanMode = 'auto';
    let lastCode = '';
    let lastTime = 0;
    let busy = false;
    const history = [];

    const videoEl = bd.querySelector('#csVideo');
    bd.querySelector('h3').textContent = title;
    const reticleEl = bd.querySelector('#csReticle');
    const statusEl = bd.querySelector('#csCamStatus');
    const torchBtn = bd.querySelector('#csTorchBtn');
    const flipBtn = bd.querySelector('#csFlipBtn');
    const resCard = bd.querySelector('#csResultCard');
    const histBox = bd.querySelector('#csHistoryBox');
    const manualInp = bd.querySelector('#csManualInput');

    if (showModeToggle) {
      const bAuto = bd.querySelector('#csModeAuto');
      const bQty = bd.querySelector('#csModeQty');
      bAuto.addEventListener('click', () => {
        scanMode = 'auto';
        bAuto.classList.add('btn-primary');
        bQty.classList.remove('btn-primary');
      });
      bQty.addEventListener('click', () => {
        scanMode = 'manual_qty';
        bQty.classList.add('btn-primary');
        bAuto.classList.remove('btn-primary');
      });
    }

    function stopStream() {
      generation++;
      torchOn = false;
      torchBtn.classList.remove('btn-primary');
      torchBtn.disabled = false;
      torchBtn.style.display = flipBtn.style.display = 'none';
      videoEl.style.display = reticleEl.style.display = 'none';
      statusEl.style.display = 'block';
      if (scanTimer) { clearInterval(scanTimer); scanTimer = null; }
      if (stream) {
        try { stream.getTracks().forEach((t) => t.stop()); } catch (_) {}
        stream = null;
      }
      videoEl.srcObject = null;
    }

    function onVisChange() {
      if (document.hidden) {
        stopStream();
        statusEl.textContent = 'توقفت الكاميرا. أعد فتح نافذة المسح لتشغيلها.';
      }
    }
    function onEsc(ev) {
      if (ev.key === 'Escape') { ev.stopPropagation(); close(); }
    }
    function close() {
      document.removeEventListener('visibilitychange', onVisChange);
      document.removeEventListener('keydown', onEsc, true);
      stopStream();
      bd.remove();
    }

    document.addEventListener('visibilitychange', onVisChange);
    document.addEventListener('keydown', onEsc, true);
    bd.querySelector('#csCloseBtn').addEventListener('click', close);
    bd.addEventListener('click', (e) => { if (e.target === bd) close(); });

    function renderHistory() {
      if (!history.length) { histBox.style.display = 'none'; return; }
      histBox.style.display = 'flex';
      histBox.innerHTML = history.slice(0, 5).map((h, idx) => `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 10px;border-radius:9px;background:rgba(15,23,42,0.72);border:1px solid var(--border);font-size:12px;">
          <span><strong class="mono" style="color:#7DD3FC;"></strong> — <span class="cs-history-label"></span></span>
          ${onUndo && !h.undone ? `<button type="button" class="btn btn-sm btn-danger cs-undo" data-idx="${idx}" style="padding:2px 8px;font-size:11px;">تراجع (-1)</button>` : '<span style="color:var(--muted);font-size:11px;">تم التراجع</span>'}
        </div>`).join('');
      Array.from(histBox.children).forEach((row, index) => {
        row.querySelector('strong').textContent = history[index].code;
        row.querySelector('.cs-history-label').textContent = history[index].label;
      });
      histBox.querySelectorAll('.cs-undo').forEach((btn) => btn.addEventListener('click', async () => {
        const item = history[Number(btn.dataset.idx)];
        if (!item || item.undone || item.undoPending) return;
        // Keep the lock on the history entry even if a new scan redraws the list.
        item.undoPending = true;
        btn.disabled = true;
        try {
          await onUndo(item.code);
          item.undone = true;
          playBeep(true);
          renderHistory();
        } catch (err) {
          item.undoPending = false;
          btn.disabled = false;
          playBeep(false);
          if (window.showToast) window.showToast(err.message || 'تعذّر التراجع عن المسحة.', 'error');
        }
      }));
    }

    async function handleScannedCode(rawCode) {
      const code = String(rawCode || '').trim();
      if (!code || busy) return;
      const now = Date.now();
      if (code === lastCode && now - lastTime < 1200) return;
      lastCode = code;
      lastTime = now;
      busy = true;
      try {
        const result = await onCode(code, { mode: scanMode, close });
        playBeep(true);
        vibrate(70);
        resCard.style.display = 'block';
        resCard.style.borderColor = 'rgba(52,211,153,0.5)';
        resCard.style.background = 'rgba(16,185,129,0.14)';
        resCard.textContent = (result && result.text) || `✅ تم قراءة الكود: ${code}`;
        if (result && result.recordHistory) {
          history.unshift({ code, label: result.label || code, undone: false });
          renderHistory();
        }
        if (!continuous) {
          setTimeout(close, 260);
        }
      } catch (err) {
        playBeep(false);
        vibrate(140);
        resCard.style.display = 'block';
        resCard.style.borderColor = 'rgba(244,63,94,0.55)';
        resCard.style.background = 'rgba(244,63,94,0.14)';
        resCard.textContent = `⚠️ ${err && err.message ? err.message : 'تعذّر قراءة أو مطابقة الكود.'}`;
      } finally {
        busy = false;
      }
    }

    bd.querySelector('#csManualForm').addEventListener('submit', (e) => {
      e.preventDefault();
      const val = manualInp.value.trim();
      if (!val) return;
      manualInp.value = '';
      handleScannedCode(val);
    });

    async function startCamera() {
      stopStream();
      const token = generation;
      const active = () => token === generation && bd.isConnected;
      if (document.hidden) return;
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        statusEl.innerHTML = '⚠️ الكاميرا تتطلب اتصال <strong>HTTPS</strong> آمن (شغّل <code>start_server_https.bat</code>) — يمكنك استخدام قارئ الباركود USB/Bluetooth أو الإدخال اليدوي بالأسفل فوراً.';
        return;
      }
      try {
        const incoming = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: facingMode }, width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        });
        if (!active()) {
          incoming.getTracks().forEach(t => t.stop());
          return;
        }
        stream = incoming;
        videoEl.srcObject = stream;
        await videoEl.play();
        if (!active()) return;
        videoEl.style.display = 'block';
        reticleEl.style.display = 'block';
        statusEl.style.display = 'none';
        flipBtn.style.display = 'inline-flex';

        const track = stream.getVideoTracks()[0];
        if (track && typeof track.getCapabilities === 'function') {
          const caps = track.getCapabilities();
          if (caps && caps.torch) torchBtn.style.display = 'inline-flex';
          if (caps && caps.focusMode && caps.focusMode.includes('continuous')) {
            try { await track.applyConstraints({ advanced: [{ focusMode: 'continuous' }] }); } catch (_) {}
          }
        }

        if (!active()) return;
        if ('BarcodeDetector' in window) {
          detector = new window.BarcodeDetector({
            formats: ['qr_code', 'code_128', 'ean_13', 'ean_8', 'code_39', 'upc_a'],
          });
          // Frame throttling: 150ms (~6.6 FPS) to protect Android battery & thermals
          scanTimer = setInterval(async () => {
            if (busy || videoEl.readyState < 2) return;
            try {
              const found = await detector.detect(videoEl);
              if (active() && found && found.length && found[0].rawValue) {
                await handleScannedCode(found[0].rawValue);
              }
            } catch (_) {}
          }, 150);
        } else {
          statusEl.style.display = 'block';
          statusEl.style.position = 'absolute';
          statusEl.style.bottom = '8px';
          statusEl.style.background = 'rgba(2,6,23,0.78)';
          statusEl.style.borderRadius = '8px';
          statusEl.style.padding = '6px 10px';
          statusEl.innerHTML = 'الكاميرا تعمل — افتح على <strong>Chrome Android</strong> للتعرف التلقائي أو استخدم قارئ USB/الإدخال اليدوي.';
        }
      } catch (err) {
        if (!active()) return;
        stopStream();
        statusEl.style.display = 'block';
        statusEl.innerHTML = '⚠️ تعذّر فتح الكاميرا (تحقق من صلاحية الكاميرا ومن تشغيل <code>start_server_https.bat</code>).<br>يمكنك الاستمرار فوراً بقارئ الباركود USB أو كتابة الكود بالأسفل.';
      }
    }

    torchBtn.addEventListener('click', async () => {
      if (!stream) return;
      const track = stream.getVideoTracks()[0];
      if (!track) return;
      const next = !torchOn;
      const token = generation;
      torchBtn.disabled = true;
      try {
        await track.applyConstraints({ advanced: [{ torch: next }] });
        if (token !== generation) return;
        torchOn = next;
        torchBtn.classList.toggle('btn-primary', torchOn);
      } catch (_) {
        if (token === generation) window.showToast?.('تعذّر تغيير حالة الفلاش.', 'error');
      } finally {
        if (token === generation) torchBtn.disabled = false;
      }
    });

    flipBtn.addEventListener('click', () => {
      facingMode = facingMode === 'environment' ? 'user' : 'environment';
      torchOn = false;
      startCamera();
    });

    startCamera();
    setTimeout(() => { try { manualInp.focus(); } catch (_) {} }, 120);
    return { close };
  }

  window.CameraScanner = {
    openScannerModal,
    playBeep,
    vibrate,
  };
})();
