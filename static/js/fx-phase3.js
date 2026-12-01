(() => {
  'use strict';

  const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---------------- 1. SUBTLE 3D PERSPECTIVE TILT ON KPI CARDS ----------------
  if (!prefersReduced) {
    document.addEventListener('pointermove', (e) => {
      const card = e.target.closest && e.target.closest('.kpi-card');
      document.querySelectorAll('.kpi-card.fx-tilted').forEach((el) => {
        if (el !== card) {
          el.classList.remove('fx-tilted');
          el.style.transform = '';
        }
      });
      if (!card) return;
      const r = card.getBoundingClientRect();
      const nx = ((e.clientX - r.left) / r.width) - 0.5;
      const ny = ((e.clientY - r.top) / r.height) - 0.5;
      const rx = (-ny * 7).toFixed(2);
      const ry = (nx * 7).toFixed(2);
      card.classList.add('fx-tilted');
      card.style.transform = `perspective(900px) rotateX(${rx}deg) rotateY(${ry}deg) translateY(-3px)`;
    }, { passive: true });
  }

  // ---------------- 2. ZEN FOCUS MODE (Alt+Z or Topbar Button) ----------------
  function initZenMode() {
    const btn = document.getElementById('zenToggle');
    if (!btn) return;
    const apply = (on) => {
      document.body.classList.toggle('zen-mode', on);
      try { localStorage.setItem('moit_inv_zen', on ? '1' : '0'); } catch (_) {}
      btn.textContent = on ? '◧ إظهار القائمة' : '⛶ تركيز';
      btn.title = on ? 'إظهار القائمة الجانبية (Alt+Z)' : 'وضع التركيز الكامل (Alt+Z)';
    };
    let _z = false; try { _z = localStorage.getItem('moit_inv_zen') === '1'; } catch (_) {} apply(_z);
    btn.addEventListener('click', () => apply(!document.body.classList.contains('zen-mode')));
    document.addEventListener('keydown', (e) => {
      if (e.altKey && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        apply(!document.body.classList.contains('zen-mode'));
      }
    });
  }

  // ---------------- 3. CRYPTOGRAPHIC VAULT UNLOCK MODAL (PBKDF2 100K) ----------------
  window.openVaultUnlockModal = function ({ title = 'خزنة الأرشيف المحمية', subtitle = 'تحقق أمني PBKDF2-SHA1 (100,000 دورة)', onVerify }) {
    return new Promise((resolve) => {
      let bd = document.getElementById('fxVaultBackdrop');
      if (bd) bd.remove();
      bd = document.createElement('div');
      bd.id = 'fxVaultBackdrop';
      bd.className = 'modal-backdrop open';
      bd.innerHTML = `
        <div class="panel modal-box fx-vault-box" style="max-width:440px;text-align:center;">
          <div class="fx-vault-dial" id="fxVaultDial">
            <svg viewBox="0 0 120 120" width="112" height="112" aria-hidden="true">
              <circle class="v-ring-outer" cx="60" cy="60" r="52" fill="none" stroke="var(--primary)" stroke-width="2" stroke-dasharray="14 8"/>
              <circle class="v-ring-mid" cx="60" cy="60" r="40" fill="none" stroke="var(--emerald)" stroke-width="2.5" stroke-dasharray="28 10 6 10"/>
              <circle class="v-ring-inner" cx="60" cy="60" r="26" fill="rgba(56,189,248,0.10)" stroke="var(--border-strong)" stroke-width="1.5"/>
              <path d="M52 58 v-5 a8 8 0 0 1 16 0 v5 M48 58 h24 v16 h-24 z" fill="none" stroke="var(--text)" stroke-width="2.2" stroke-linejoin="round"/>
            </svg>
          </div>
          <h3 style="margin-top:10px;font-size:19px;"></h3>
          <div style="font-size:12.5px;color:var(--muted);margin:4px 0 16px;" data-vault-subtitle></div>
          <div id="fxVaultErr" class="alert alert-error" style="text-align:right;"></div>
          <form id="fxVaultForm" autocomplete="off">
            <div class="field" style="text-align:right;">
              <label for="fxVaultPwd">كلمة مرور فك التشفير</label>
              <input id="fxVaultPwd" type="password" class="input mono" placeholder="••••••••" required autofocus>
            </div>
            <div style="display:flex;gap:10px;margin-top:14px;">
              <button type="button" id="fxVaultCancel" class="btn" style="flex:1;">إلغاء</button>
              <button type="submit" id="fxVaultSubmit" class="btn btn-primary" style="flex:1.6;">فتح الخزنة 🔓</button>
            </div>
          </form>
        </div>`;
      bd.querySelector('h3').textContent = title;
      bd.querySelector('[data-vault-subtitle]').textContent = subtitle;
      document.body.appendChild(bd);

      const close = (val) => { bd.remove(); resolve(val); };
      document.getElementById('fxVaultCancel').addEventListener('click', () => close(null));
      bd.addEventListener('click', (e) => { if (e.target === bd) close(null); });

      document.getElementById('fxVaultForm').addEventListener('submit', async (e) => {
        e.preventDefault();
        const pwd = document.getElementById('fxVaultPwd').value;
        const errEl = document.getElementById('fxVaultErr');
        const dial = document.getElementById('fxVaultDial');
        const box = bd.querySelector('.fx-vault-box');
        errEl.classList.remove('show');

        try {
          if (onVerify) {
            await onVerify(pwd);
          }
          dial.classList.add('fx-vault-open');
          if (window.fxCelebrateSave) window.fxCelebrateSave('تم فك قفل الخزنة بنجاح');
          setTimeout(() => close(pwd), 520);
        } catch (err) {
          box.classList.remove('fx-vault-deny');
          void box.offsetWidth;
          box.classList.add('fx-vault-deny');
          errEl.textContent = (err && err.message) || 'كلمة المرور غير صحيحة.';
          errEl.classList.add('show');
        }
      });
    });
  };

  // ---------------- 4. HOLOGRAPHIC LASER SCAN ON FILE INPUTS ----------------
  document.addEventListener('change', (e) => {
    const inp = e.target;
    if (!inp || inp.tagName !== 'INPUT' || inp.type !== 'file' || !inp.files || !inp.files[0]) return;
    const f = inp.files[0];
    let badge = inp.parentElement.querySelector('.fx-scan-badge');
    if (!badge) {
      badge = document.createElement('div');
      badge.className = 'fx-scan-badge';
      inp.parentElement.appendChild(badge);
    }
    const kb = (f.size / 1024).toFixed(1);
    const safeName = String(f.name || "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
    badge.innerHTML = `<span class="fx-scan-bar"></span><span>✓ تم مسح الملف هولوغرافياً: <strong class="mono">${safeName}</strong> (${kb} KB)</span>`;
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initZenMode);
  } else {
    initZenMode();
  }
})();
