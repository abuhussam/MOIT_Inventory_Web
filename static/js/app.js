(() => {
  'use strict';

  const state = {
    user: null,
    navigation: [],
    flatNav: [],
    activeScreen: 'Dashboard',
  };

  const MONTHS_AR = [
    'يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو',
    'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر'
  ];


  window.localizeErrorAr = function (rawMsg) {
    const m = String(rawMsg || '').trim();
    if (!m) return 'حدث خطأ غير متوقع أثناء تنفيذ العملية.';
    const l = m.toLowerCase();
    if (l.includes('failed to fetch') || l.includes('networkerror') || l.includes('load failed')) {
      return 'تعذر الاتصال بالخادم المحلي. تأكد من أن النظام يعمل في الخلفية.';
    }
    if (l === 'not found') return 'السجل أو المسار المطلوب غير موجود.';
    if (l === 'method not allowed') return 'الإجراء غير مدعوم لهذا المسار.';
    if (l === 'internal server error') return 'حدث خطأ داخلي في الخادم، يرجى المحاولة مرة أخرى.';
    if (l.includes('latin-1') || l.includes('codec') || l.includes('unexpected token')) {
      return 'حدث خطأ في قراءة استجابة الخادم، يرجى تحديث الصفحة والمحاولة مرة أخرى.';
    }
    return m;
  };

  window.addEventListener('unhandledrejection', (ev) => {
    const reason = ev && ev.reason;
    const msg = (reason && reason.message) ? reason.message : (typeof reason === 'string' ? reason : '');
    if (msg && msg !== 'Unauthorized' && typeof window.showToast === 'function') {
      ev.preventDefault();
      window.showToast(window.localizeErrorAr(msg), 'error');
    }
  });

  window.showToast = function (msg, type = 'ok') {
    const stack = document.getElementById('toastStack');
    if (!stack) return;
    const el = document.createElement('div');
    el.className = 'toast-item ' + (type === 'error' ? 'toast-err' : 'toast-ok');
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => { el.style.opacity = '0'; setTimeout(() => el.remove(), 260); }, 3400);
  };

  const THEME_CATALOG = [
    { id: 'dark',           icon: '🌙', short: 'المظلم',    name: 'الوضع المظلم القياسي',   sub: 'زجاج ليلي سيادي متوازن',           dots: ['#0a1624', '#2dd4bf', '#38bdf8'] },
    { id: 'light',          icon: '☀️', short: 'النهاري',   name: 'الوضع النهاري القياسي',  sub: 'أبيض زجاجي نقي عالي الوضوح',       dots: ['#ffffff', '#0d9488', '#0284c7'] },
    { id: 'quantum-aurora', icon: '🌌', short: 'الشفق',     name: 'الشفق الكمومي (2030)',   sub: 'نيلي كوني · بنفسجي · سيان مشع',    dots: ['#050414', '#a855f7', '#22d3ee'] },
    { id: 'sovereign-gold', icon: '👑', short: 'الذهبي',    name: 'الذهب السيادي الفاخر',   sub: 'أوبسيديان فحمي · ذهب عيار 24',     dots: ['#0b0906', '#f5c451', '#d97706'] },
    { id: 'cyber-prism',    icon: '❄️', short: 'الكريستال', name: 'الكريستال السيبراني',    sub: 'لؤلؤي مستقبلي مضيء · ياقوتي',      dots: ['#eef4ff', '#4f46e5', '#0284c7'] },
  ];

  function applyTheme(theme) {
    const meta = THEME_CATALOG.find((t) => t.id === theme) || THEME_CATALOG[0];
    document.documentElement.setAttribute('data-theme', meta.id);
    try { localStorage.setItem('moit_inv_theme', meta.id); } catch (_) {}
    const btn = document.getElementById('themeToggle');
    if (btn) btn.textContent = `${meta.icon} ${meta.short} ▾`;
    document.querySelectorAll('.theme-opt-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.themeId === meta.id);
    });
  }

  function mountThemeStudio() {
    const btn = document.getElementById('themeToggle');
    if (!btn || document.getElementById('themeStudioPop')) return;
    const wrap = document.createElement('div');
    wrap.className = 'theme-studio-wrap';
    btn.parentNode.insertBefore(wrap, btn);
    wrap.appendChild(btn);
    btn.setAttribute('aria-haspopup', 'true');
    btn.setAttribute('aria-expanded', 'false');
    btn.title = 'اختيار الثيم (5 ثيمات)';

    const pop = document.createElement('div');
    pop.id = 'themeStudioPop';
    pop.className = 'theme-studio-popover';
    pop.setAttribute('role', 'menu');
    pop.innerHTML = `
      <div class="theme-studio-title"><span>🎨 استوديو الثيمات</span><span>5 ثيمات</span></div>
      ${THEME_CATALOG.map((t) => `
        <button type="button" class="theme-opt-btn" data-theme-id="${t.id}" role="menuitem">
          <div class="theme-opt-meta">
            <span class="theme-opt-name">${t.icon} ${t.name}</span>
            <span class="theme-opt-sub">${t.sub}</span>
          </div>
          <span class="theme-swatches">${t.dots.map((c) => `<span class="theme-dot" style="background:${c};"></span>`).join('')}</span>
        </button>`).join('')}`;
    // Portal outside the horizontally scrolling topbar, whose fixed mobile
    // offset previously covered the theme button itself.
    document.body.appendChild(pop);
    const positionPopover = () => {
      if (!pop.classList.contains('open')) return;
      const r = btn.getBoundingClientRect();
      const margin = 8, gap = 10;
      const w = Math.min(288, window.innerWidth - 2 * margin);
      const below = window.innerHeight - r.bottom - gap - margin;
      const above = r.top - gap - margin;
      const useAbove = below < 240 && above > below;
      pop.style.width = `${w}px`;
      pop.style.left = `${Math.max(margin, Math.min(r.left, window.innerWidth - w - margin))}px`;
      pop.style.maxHeight = `${Math.max(0, useAbove ? above : below)}px`;
      pop.style.top = useAbove ? 'auto' : `${r.bottom + gap}px`;
      pop.style.bottom = useAbove ? `${window.innerHeight - r.top + gap}px` : 'auto';
    };
    const closePopover = () => {
      pop.classList.remove('open');
      btn.setAttribute('aria-expanded', 'false');
    };
    window.addEventListener('resize', positionPopover);
    window.addEventListener('scroll', positionPopover, true);
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && pop.classList.contains('open')) {
        closePopover();
        btn.focus();
      }
    });

    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const open = pop.classList.toggle('open');
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      if (open) positionPopover();
    });
    pop.querySelectorAll('.theme-opt-btn').forEach((opt) => {
      opt.addEventListener('click', () => {
        applyTheme(opt.dataset.themeId);
        pop.classList.remove('open');
        btn.setAttribute('aria-expanded', 'false');
        const meta = THEME_CATALOG.find((x) => x.id === opt.dataset.themeId);
        if (meta && window.showToast) window.showToast(`تم تفعيل ثيم: ${meta.icon} ${meta.name}`, 'success');
      });
    });
    document.addEventListener('click', (e) => {
      if (!wrap.contains(e.target) && !pop.contains(e.target)) closePopover();
    });
  }

  function initTheme() {
    mountThemeStudio();
    let _th = 'dark'; try { _th = localStorage.getItem('moit_inv_theme') || 'dark'; } catch (_) {}
    applyTheme(_th);
  }

  function initPeriodSelectors() {
    const now = new Date();
    const mSel = document.getElementById('monthSelect');
    const ySel = document.getElementById('yearSelect');

    MONTHS_AR.forEach((name, idx) => {
      const opt = document.createElement('option');
      opt.value = String(idx + 1);
      opt.textContent = `${idx + 1} - ${name}`;
      if (idx === now.getMonth()) opt.selected = true;
      mSel.appendChild(opt);
    });

    for (let y = now.getFullYear(); y >= now.getFullYear() - 5; y--) {
      const opt = document.createElement('option');
      opt.value = String(y);
      opt.textContent = String(y);
      ySel.appendChild(opt);
    }

    mSel.addEventListener('change', loadDashboard);
    ySel.addEventListener('change', loadDashboard);
  }

  window.newPostingId = function () {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
    return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-');
  };

  window.loadInvoiceItems = async function (fetchApi) {
    const items = [];
    let page = 1;
    let pages;
    do {
      const result = await fetchApi(`/api/master/items?page=${page}&page_size=500&include_inactive=false`);
      items.push(...result.items);
      pages = result.total_pages;
      page += 1;
    } while (page <= pages);
    return {items};
  };

  // Build a single searchable catalog per composer. Small catalogs retain
  // the existing native select, large catalogs render at most 40 matches
  // plus the currently selected item and the empty option.
  window.createInvoiceCatalog = function(items, unitOf) {
    if (items.length <= 200) return null;
    const normalize = value => String(value ?? '').trim().toLocaleLowerCase();
    const entries = items.map(item => ({
      id: String(item.item_id),
      label: String(item.item_code ?? '') + ' — ' + String(item.item_name ?? ''),
      search: normalize(String(item.item_code ?? '') + ' ' + String(item.item_name ?? '')),
      unit: String(unitOf(item) || ''),
    }));
    const byId = new Map(entries.map(entry => [entry.id, entry]));
    const limit = 40;
    return {
      attach(select) {
        const search = document.createElement('input');
        search.type = 'search';
        search.className = 'input invoice-item-search';
        search.placeholder = 'بحث بالكود أو اسم الصنف';
        search.setAttribute('aria-label', 'البحث عن صنف في الكتالوج');
        search.autocomplete = 'off';
        search.style.cssText = 'width:100%;min-width:190px;margin-bottom:4px;';
        const status = document.createElement('small');
        status.className = 'invoice-item-status';
        status.style.cssText = 'display:block;color:var(--muted);margin-top:3px;';
        status.setAttribute('aria-live','polite');
        select.before(search);
        select.after(status);
        select.setAttribute('aria-label','اختيار الصنف من نتائج البحث');
        const draw = () => {
          const current = select.value;
          const tokens = normalize(search.value).split(/\s+/).filter(Boolean);
          const hits = [];
          let matched = 0;
          for (const entry of entries) {
            if (tokens.every(token => entry.search.includes(token))) {
              matched++;
              if (hits.length < limit) hits.push(entry);
            }
          }
          const selected = byId.get(current);
          if (selected && !hits.some(entry => entry.id === current)) hits.unshift(selected);
          const fragment = document.createDocumentFragment();
          fragment.appendChild(new Option('— اختر صنفاً —',''));
          for (const entry of hits) {
            const option = new Option(entry.label,entry.id);
            option.dataset.unit = entry.unit;
            fragment.appendChild(option);
          }
          select.replaceChildren(fragment);
          select.value = selected ? current : '';
          status.textContent = matched === 0 ? 'لا توجد نتائج مطابقة' :
            'النتائج: ' + Math.min(limit,matched) + ' من ' + matched + (matched > limit ? ' — ضيّق البحث' : '');
        };
        search.addEventListener('input', draw);
        search.addEventListener('keydown', event => {
          if (event.key === 'Enter') {
            event.preventDefault();
            // Never silently choose a result; keyboard enters the native list.
            select.focus();
          }
        });
        draw();
      },
    };
  };

  async function apiFetch(url, options = {}) {
    let res;
    try {
      res = await fetch(url, {
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
        ...options,
      });
    } catch (netErr) {
      if(netErr?.name==='AbortError')throw netErr;
      throw new Error(window.localizeErrorAr(netErr && netErr.message));
    }
    if (res.status === 401) {
      window.location.href = '/login';
      throw new Error('Unauthorized');
    }
    let data = {};
    try {
      data = await res.json();
    } catch (_) {
      if (!res.ok) throw new Error(window.localizeErrorAr(res.statusText || 'حدث خطأ غير متوقع'));
    }
    if (!res.ok) {
      const error = new Error(window.localizeErrorAr(data.detail || res.statusText || 'حدث خطأ غير متوقع'));
      error.httpStatus = res.status;
      throw error;
    }
    return data;
  }

  const SCREEN_ICONS = {
    Dashboard: '🏠', ExecutiveKPIs: '📊', ChartOfAccounts: '🌳', GeneralJournal: '📒',
    AccountLedger: '📑', FinancialStatements: '🏛️', AgingReports: '⏳', FiscalClosing: '🔒',
    CostCenters: '🎯', Currencies: '💱', FiscalPeriods: '📅', Branches: '🏢',
    TreasurySetup: '🏦', TreasuryVouchers: '💵', ChequesRegister: '🧾',
    Suppliers: '🚚', PurchaseInvoices: '🛍️', Customers: '👥', SalesInvoices: '💳', QuickPOS: '🛒',
    Transactions: '⇄', AnnualInventory: '📋', Reports: '📈', AdvancedQuery: '🔎',
    Stores: '🏭', Categories: '🏷️', Items: '📦', Units: '⚖️', TransactionDefs: '🚗',
    Archive: '🔐', ArchiveReports: '🗂️', Users: '👤', SecurityGroups: '🛡️',
    AuditLog: '📜', BackupRestore: '💾', Settings: '⚙️',
  };

  const SCREEN_TITLE_POLISH = {
    ExecutiveKPIs: 'المؤشرات التنفيذية (ERP)',
    AccountLedger: 'دفتر الأستاذ وكشف الحساب',
    AgingReports: 'أعمار الذمم (AR / AP)',
    PurchaseInvoices: 'فواتير المشتريات والتوريد',
    SalesInvoices: 'فواتير المبيعات والتسعير',
    QuickPOS: 'نقطة البيع السريع (POS)',
    FiscalPeriods: 'السنوات والفترات المالية',
    Branches: 'الفروع وربط المخازن',
    Archive: 'الأرشفة الإلكترونية (DMS)',
  };

  const GROUP_META = {
    'العمليات اليومية': { domain: 'inventory', icon: '📦', label: 'المخازن والعمليات اليومية' },
    'النظام المحاسبي والمالي': { domain: 'finance', icon: '📒', label: 'الحسابات والأستاذ العام' },
    'الخزينة والبنوك': { domain: 'finance', icon: '🏦', label: 'الخزينة والبنوك والشيكات' },
    'المشتريات والموردون': { domain: 'finance', icon: '🚚', label: 'المشتريات والموردون' },
    'المبيعات والعملاء': { domain: 'finance', icon: '🛒', label: 'المبيعات ونقطة البيع' },
    'التقارير والتحليلات': { domain: 'inventory', icon: '📈', label: 'تقارير المخازن والزيوت' },
    'البيانات الأساسية': { domain: 'inventory', icon: '🗂️', label: 'دليل المخازن والأصناف' },
    'الأرشفة الإلكترونية': { domain: 'archive', icon: '🔐', label: 'الأرشفة الإلكترونية (DMS)' },
    'الأمان والإدارة': { domain: 'admin', icon: '🛡️', label: 'الإدارة والأمان والنسخ' },
    'الإدارة والنظام': { domain: 'admin', icon: '⚙️', label: 'الإدارة والأمان والنسخ' },
  };

  const navUiState = {
    domain: 'all',
    filter: '',
    openGroups: new Set(['العمليات اليومية', 'النظام المحاسبي والمالي']),
  };

  function getGroupMeta(groupAr) {
    if (GROUP_META[groupAr]) return GROUP_META[groupAr];
    const g = String(groupAr || '');
    if (/محاسب|مال|خزين|بنك|مشتري|مبيع|عمل|فروع/.test(g)) return { domain: 'finance', icon: '💰', label: g };
    if (/أرشيف|أرشف|وثائق/.test(g)) return { domain: 'archive', icon: '🔐', label: g };
    if (/أمان|إدار|مستخدم|تدقيق|نسخ|إعداد/.test(g)) return { domain: 'admin', icon: '🛡️', label: g };
    return { domain: 'inventory', icon: '📦', label: g };
  }

  function renderSidebar() {
    const navEl = document.getElementById('navContainer');
    const prevFilterFocus = document.activeElement && document.activeElement.id === 'navQuickFilter';
    const prevSelStart = prevFilterFocus ? document.activeElement.selectionStart : null;
    navEl.innerHTML = '';
    state.flatNav = [];

    const ctrlWrap = document.createElement('div');
    ctrlWrap.className = 'nav-luxury-controls';
    const domains = [
      { key: 'all', label: 'الكل' },
      { key: 'finance', label: '💰 المالية' },
      { key: 'inventory', label: '📦 المخازن' },
      { key: 'archive', label: '🔐 الأرشيف' },
      { key: 'admin', label: '⚙️ الإدارة' },
    ];
    ctrlWrap.innerHTML = `
      <div class="nav-domain-bar" role="tablist" aria-label="تصفية الوحدات">
        ${domains.map((d) => `<button type="button" class="nav-domain-pill ${navUiState.domain === d.key ? 'active' : ''}" data-dom="${d.key}">${d.label}</button>`).join('')}
      </div>
      <div class="nav-filter-wrap">
        <input id="navQuickFilter" type="search" class="nav-quick-filter" placeholder="🔍 تصفية سريعة للشاشات..." value="${escapeHtml(navUiState.filter)}">
      </div>`;
    navEl.appendChild(ctrlWrap);

    ctrlWrap.querySelectorAll('.nav-domain-pill').forEach((b) => {
      b.addEventListener('click', () => {
        navUiState.domain = b.dataset.dom;
        if (navUiState.domain !== 'all') {
          state.navigation.forEach((gr) => {
            if (getGroupMeta(gr.group_ar).domain === navUiState.domain) navUiState.openGroups.add(gr.group_ar);
          });
        }
        renderSidebar();
      });
    });

    const fInp = ctrlWrap.querySelector('#navQuickFilter');
    fInp.addEventListener('input', (e) => {
      navUiState.filter = e.target.value;
      renderSidebar();
    });

    const norm = window.TurboSearch ? window.TurboSearch.normalizeAr : ((s) => String(s || '').toLowerCase());
    const qNorm = norm(navUiState.filter.trim());

    state.navigation.forEach((group) => {
      const meta = getGroupMeta(group.group_ar);
      const groupItems = (group.items || []).map((item) => {
        const polished = Object.assign({}, item, {
          title_ar: SCREEN_TITLE_POLISH[item.screen_name] || item.title_ar,
        });
        state.flatNav.push(polished);
        return polished;
      });

      if (navUiState.domain !== 'all' && meta.domain !== navUiState.domain) return;

      const visibleItems = qNorm
        ? groupItems.filter((it) => norm(it.title_ar).includes(qNorm) || norm(it.screen_name).includes(qNorm) || norm(meta.label).includes(qNorm))
        : groupItems;

      if (!visibleItems.length) return;

      const hasActive = visibleItems.some((it) => it.screen_name === state.activeScreen);
      const isOpen = Boolean(qNorm) || navUiState.domain !== 'all' || hasActive || navUiState.openGroups.has(group.group_ar);

      const grpEl = document.createElement('div');
      grpEl.className = 'nav-acc-group' + (isOpen ? ' open' : '');

      const headBtn = document.createElement('button');
      headBtn.type = 'button';
      headBtn.className = 'nav-acc-head';
      headBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
      headBtn.innerHTML = `
        <span class="nav-acc-title"><span class="nav-acc-ico">${meta.icon}</span><span>${escapeHtml(meta.label)}</span></span>
        <span class="nav-acc-meta"><span class="nav-acc-count">${visibleItems.length}</span><span class="nav-acc-chev">▾</span></span>`;
      headBtn.addEventListener('click', () => {
        if (navUiState.openGroups.has(group.group_ar)) navUiState.openGroups.delete(group.group_ar);
        else navUiState.openGroups.add(group.group_ar);
        grpEl.classList.toggle('open');
        headBtn.setAttribute('aria-expanded', grpEl.classList.contains('open') ? 'true' : 'false');
      });
      grpEl.appendChild(headBtn);

      const bodyEl = document.createElement('div');
      bodyEl.className = 'nav-acc-body';

      visibleItems.forEach((item) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'nav-item' + (state.activeScreen === item.screen_name ? ' active' : '');
        btn.dataset.screen = item.screen_name;

        const ico = SCREEN_ICONS[item.screen_name] || '▫️';
        btn.innerHTML = `<span class="nav-item-ico">${ico}</span><span class="nav-item-txt">${escapeHtml(item.title_ar)}</span>`;

        btn.addEventListener('click', () => {
          navUiState.openGroups.add(group.group_ar);
          selectScreen(item);
          document.getElementById('sidebar').classList.remove('open');
        });
        bodyEl.appendChild(btn);
      });

      grpEl.appendChild(bodyEl);
      navEl.appendChild(grpEl);
    });

    if (prevFilterFocus) {
      const nextInp = document.getElementById('navQuickFilter');
      if (nextInp) {
        nextInp.focus();
        if (prevSelStart !== null) {
          try { nextInp.setSelectionRange(prevSelStart, prevSelStart); } catch (_) {}
        }
      }
    }
  }

  let activeViewController = null;
  function selectScreen(item, record = null, discardConfirmed = false) {
    const previous = document.getElementById('masterView');
    if (!discardConfirmed && previous?.dataset.posDirty === '1') {
      if (typeof window.openGlassConfirmModal !== 'function') return false;
      return window.openGlassConfirmModal('توجد سلة بيع غير محفوظة. هل تريد تجاهلها والانتقال؟', 'تجاهل والانتقال')
        .then(ok => ok === true ? selectScreen(item, record, true) : false);
    }
    if(!state.flatNav.some(x=>x.screen_name===item.screen_name))return false;
    if (window.WorkspacePro && !window.WorkspacePro.registerOpenTab(item.screen_name, item.title_ar)) return false;
    if (activeViewController) activeViewController.abort();
    const viewController = new AbortController();
    activeViewController = viewController;
    state.activeScreen = item.screen_name;
    document.querySelectorAll('.nav-item').forEach((el) => {
      el.classList.toggle('active', el.dataset.screen === item.screen_name);
    });

    const dashView = document.getElementById('dashboardView');
    const previousView = document.getElementById('masterView');
    const masterView = previousView.cloneNode(false);
    delete masterView.dataset.posDirty;
    masterView.classList.add('enterprise-workspace');
    masterView.removeAttribute('aria-busy');
    previousView.replaceWith(masterView);
    const isCurrentView = () => activeViewController === viewController && masterView.isConnected;
    const viewFetch = async (url, options = {}) => {
      const read = !options.method || /^(GET|HEAD)$/i.test(options.method);
      if (read && !isCurrentView()) throw new DOMException('View closed', 'AbortError');
      const result = await apiFetch(url, read && !options.signal ? {...options, signal:viewController.signal} : options);
      if (read && !isCurrentView()) throw new DOMException('View closed', 'AbortError');
      return result;
    };
    const runRender = fn => {
      const status = document.createElement('div');
      status.className = 'enterprise-load-status';
      status.setAttribute('role','status');
      status.textContent = 'جارٍ تحميل الشاشة...';
      masterView.replaceChildren(status);
      masterView.setAttribute('aria-busy','true');
      const cancelSkeleton = window.moitDeferSkeleton?.(masterView, status, viewController.signal);
      Promise.resolve().then(() => { if (isCurrentView()) return fn(); }).catch(err => {
        if (!isCurrentView() || err.name === 'AbortError') return;
        // A retry reloads only the screen, never replays a financial mutation.
        if (masterView.contains(status)) {
          status.setAttribute('role','alert');
          status.textContent = 'تعذر تحميل الشاشة. أعد فتحها للمحاولة.';
          const retry = document.createElement('button');
          retry.type='button'; retry.className='btn'; retry.textContent='إعادة المحاولة';
          retry.onclick=()=>{ if(isCurrentView()) selectScreen(item,record); };
          masterView.append(retry);
        } else {
          // Preserve any existing form inputs after a partial render failure.
          const warning=document.createElement('p');
          warning.className='enterprise-load-status';
          warning.setAttribute('role','alert');
          warning.textContent='لم يكتمل تحميل الشاشة؛ تحقق من المدخلات قبل المتابعة.';
          masterView.prepend(warning);
        }
        if (window.showToast) window.showToast(err.message || 'تعذر تحميل الشاشة.', 'error');
      }).finally(()=>{
        cancelSkeleton?.();
        if(isCurrentView()) {
          masterView.removeAttribute('aria-busy');
          if(status.getAttribute('role')==='status')status.remove();
        }
      });
    };
    const stageView = document.getElementById('moduleStageView');
    masterView.style.display = 'none';

    if (item.screen_name === 'AuditLog' && window.AuditUI) {
      document.getElementById('viewTitle').textContent = item.title_ar;
      document.getElementById('viewSubtitle').textContent = 'سجل التدقيق والرقابة الشامل وتصدير Excel RTL — المرحلة الثالثة';
      dashView.style.display = 'none';
      stageView.style.display = 'none';
      masterView.style.display = 'block';
      runRender(() => window.AuditUI.render(masterView, { apiFetch: viewFetch, escapeHtml, item }));
      return;
    }

    if (item.phase === 5) {
      document.getElementById('viewTitle').textContent = item.title_ar;
      document.getElementById('viewSubtitle').textContent = item.screen_name === 'BackupRestore' ? 'النسخ الاحتياطي والاستعادة لـ SQL Server — المرحلة الخامسة' : 'منظومة الأرشفة الإلكترونية والأمان (FinalDMS) — المرحلة الخامسة';
      dashView.style.display = 'none';
      stageView.style.display = 'none';
      masterView.style.display = 'block';
      if (item.screen_name === 'BackupRestore' && window.BackupUI) { runRender(() => window.BackupUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml })); return; }
      if (window.ArchiveUI) { runRender(() => window.ArchiveUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml, record })); return; }
    }

    if (item.phase === 4 && window.ReportsUI) {
      document.getElementById('viewTitle').textContent = item.title_ar;
      document.getElementById('viewSubtitle').textContent = 'مركز التقارير الرسمية، صيانة الزيوت، وتصدير Excel — المرحلة الرابعة';
      dashView.style.display = 'none';
      stageView.style.display = 'none';
      masterView.style.display = 'block';
      runRender(() => window.ReportsUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
      return;
    }

    if (item.phase === 3 && window.OpsUI) {
      document.getElementById('viewTitle').textContent = item.title_ar;
      document.getElementById('viewSubtitle').textContent = 'العمليات المخزنية اليومية والجرد السنوي — المرحلة الثالثة';
      dashView.style.display = 'none';
      stageView.style.display = 'none';
      masterView.style.display = 'block';
      runRender(() => window.OpsUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml, actorId: state.user && state.user.user_id, record }));
      return;
    }

  if (window.AccountingUI && window.AccountingUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'النظام المحاسبي والمالي — المرحلة الأولى (v13.0)';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.AccountingUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
    return;
  }
  if (window.GeneralLedgerUI && window.GeneralLedgerUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'اليومية العامة والأستاذ العام — المرحلة الثانية (v13.1)';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.GeneralLedgerUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
    return;
  }
  if (window.TreasuryUI && window.TreasuryUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'الخزينة والبنوك وسندات القبض والصرف والشيكات — المرحلة الثالثة (v13.2)';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.TreasuryUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
    return;
  }
  if (window.PurchasingUI && window.PurchasingUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'الموردون والمشتريات وتكاليف التوريد ومتوسط التكلفة (WAC) — المرحلة الرابعة (v13.3)';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.PurchasingUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
    return;
  }
  if (window.SalesUI && window.SalesUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'العملاء والمبيعات والتسعير متعدد الوحدات ونقطة البيع (POS) — المرحلة الخامسة (v13.4)';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.SalesUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml, signal: viewController.signal, actorId: state.user && state.user.user_id }));
    return;
  }
  if (window.FinReportsUI && window.FinReportsUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'القوائم المالية الختامية وأعمار الذمم — المرحلة السادسة (v13.5)';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.FinReportsUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml, isActive:isCurrentView, financialReport:record?.financialReport }));
    return;
  }
  if (window.ApprovalsCenterUI && window.ApprovalsCenterUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'مركز الاعتماد المزدوج وفصل المهام (Maker-Checker) — v19.0';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.ApprovalsCenterUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
    return;
  }
  if (window.AccountantGuideUI && window.AccountantGuideUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'دليل تشغيل المحاسب المبسط المخصص حسب إعدادات المنشأة — v19.0';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.AccountantGuideUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
    return;
  }
  if (window.FixedAssetsUI && window.FixedAssetsUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'سجل الأصول الثابتة والإهلاك الشهري والاستبعاد (IAS 16) — v19.0';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.FixedAssetsUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
    return;
  }
  if (window.PartialReturnsUI && window.PartialReturnsUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'المرتجعات الجزئية والكلية وعكس الضريبة والمخزون — v19.0';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.PartialReturnsUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml, actorId: state.user && state.user.user_id }));
    return;
  }
  if (window.VatReturnUI && window.VatReturnUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'إقرار ضريبة القيمة المضافة ومطابقة الأستاذ العام — v19.0';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.VatReturnUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
    return;
  }
  if (window.OrganizationSettingsUI && window.OrganizationSettingsUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'تخصيص المنشأة والقوالب والسياسات التشغيلية والمحاسبية — v19.0';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.OrganizationSettingsUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
    return;
  }
  if (window.FiscalClosingUI && window.FiscalClosingUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'إعادة تقييم العملات والإقفال السنوي — المرحلة السابعة (v13.6)';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    runRender(() => window.FiscalClosingUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml }));
    return;
  }
  if (window.ExecutiveKPIUI && window.ExecutiveKPIUI.canHandle(item.screen_name)) {
    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = 'مركز القيادة التنفيذي ومؤشرات الأداء المالية والمبيعات (v14.0 ERP)';
    document.getElementById('dashboardView').style.display = 'none';
    document.getElementById('moduleStageView').style.display = 'none';
    masterView.style.display = 'block';
    const kpiViewToken = {};
    masterView._kpiViewToken = kpiViewToken;
    runRender(() => window.ExecutiveKPIUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml,
      isActive: () => isCurrentView() && state.activeScreen === 'ExecutiveKPIs' && masterView._kpiViewToken === kpiViewToken,
      canNavigate: screen => state.flatNav.some(x=>x.screen_name===screen),
      openFinancialReport: (screen, financialReport) => {
        if(!isCurrentView())return false;
        const target=state.flatNav.find(x=>x.screen_name===screen);
        return target ? selectScreen(target,{financialReport}) : false;
      } }));
    return;
  }
    if (item.phase === 2 && window.MasterUI) {
      document.getElementById('viewTitle').textContent = item.title_ar;
      document.getElementById('viewSubtitle').textContent = 'إدارة البيانات الأساسية والتعريفات — المرحلة الثانية';
      dashView.style.display = 'none';
      stageView.style.display = 'none';
      masterView.style.display = 'block';
      runRender(() => window.MasterUI.render(item, masterView, { apiFetch: viewFetch, escapeHtml, record }));
      return;
    }

    if (item.screen_name === 'Dashboard') {
      document.getElementById('viewTitle').textContent = 'لوحة القيادة الرئيسية';
      document.getElementById('viewSubtitle').textContent = 'مراقبة حية للمخازن والحركات وسجل التدقيق';
      dashView.style.display = 'block';
      stageView.style.display = 'none';
      loadDashboard();
      return;
    }

    document.getElementById('viewTitle').textContent = item.title_ar;
    document.getElementById('viewSubtitle').textContent = `صلاحياتك مفعّلة لهذه الشاشة ضمن المرحلة ${item.phase}`;
    dashView.style.display = 'none';
    stageView.style.display = 'block';

    document.getElementById('stagePhasePill').textContent = `مجدولة في المرحلة ${item.phase}`;
    document.getElementById('stageTitle').textContent = item.title_ar;
    document.getElementById('stageDesc').textContent =
      `تم التحقق من صلاحيتك في الخادم عبر UserPermissions للشاشة (${item.screen_name}). جاهزة للتركيب المباشر داخل هذا القالب عند تنفيذ المرحلة ${item.phase}.`;

    const matrix = document.getElementById('stagePermMatrix');
    const flags = [
      ['عرض (CanView)', true],
      ['إضافة (CanAdd)', item.can_add],
      ['تعديل (CanEdit)', item.can_edit],
      ['حذف (CanDelete)', item.can_delete],
      ['طباعة (CanPrint)', item.can_print],
    ];
    matrix.innerHTML = flags
      .map(([lbl, ok]) => `<span class="pill ${ok ? 'pill-ok' : 'pill-phase'}">${ok ? '✓' : '✕'} ${lbl}</span>`)
      .join('');
  }

  function renderDailyChart(dailyMovements) {
    const box = document.getElementById('dailyChartBox');
    if (!dailyMovements || dailyMovements.length === 0) {
      box.innerHTML = '<div style="padding:48px 16px;text-align:center;color:var(--muted);">لا توجد حركات مسجلة خلال الشهر المحدد.</div>';
      return;
    }

    const byDay = new Map();
    dailyMovements.forEach((pt) => {
      if (!byDay.has(pt.day_no)) byDay.set(pt.day_no, { IN: 0, OUT: 0, TRANSFER: 0 });
      const rec = byDay.get(pt.day_no);
      if (pt.trans_type in rec) rec[pt.trans_type] = pt.count;
    });

    const days = Array.from(byDay.keys()).sort((a, b) => a - b);
    const maxVal = Math.max(
      4,
      ...days.map((d) => {
        const r = byDay.get(d);
        return Math.max(r.IN, r.OUT, r.TRANSFER);
      })
    );

    const W = 680, H = 240, padL = 36, padR = 16, padT = 18, padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const groupW = plotW / Math.max(days.length, 1);
    const barW = Math.min(14, Math.max(6, (groupW - 14) / 3));

    let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" style="display:block;overflow:visible;">`;
    for (let i = 0; i <= 4; i++) {
      const y = padT + (plotH * i) / 4;
      const val = Math.round(maxVal * (1 - i / 4));
      svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--border)" stroke-width="1"/>`;
      svg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="var(--muted)" font-size="11.5" font-family="IBM Plex Mono, monospace">${val}</text>`;
    }

    days.forEach((day, idx) => {
      const r = byDay.get(day);
      const cx = padL + idx * groupW + groupW / 2;
      const series = [
        { key: 'IN', color: 'var(--emerald)', offset: -barW - 2 },
        { key: 'OUT', color: 'var(--rose)', offset: 0 },
        { key: 'TRANSFER', color: 'var(--primary)', offset: barW + 2 },
      ];
      series.forEach((s) => {
        const v = r[s.key] || 0;
        const bh = (v / maxVal) * plotH;
        const bx = cx + s.offset - barW / 2;
        const by = padT + plotH - bh;
        if (v > 0) {
          svg += `<rect x="${bx.toFixed(1)}" y="${by.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="3" fill="${s.color}"><title>يوم ${day}: ${v}</title></rect>`;
        }
      });
      svg += `<text x="${cx.toFixed(1)}" y="${H - 10}" text-anchor="middle" fill="var(--muted)" font-size="12" font-family="IBM Plex Mono, monospace">${day}</text>`;
    });

    svg += '</svg>';
    box.innerHTML = svg;
  }

  window.withSubmitLock = async function (formOrBtn, asyncFn, busyText = 'جاري الحفظ...') {
    const btn = formOrBtn && formOrBtn.tagName === 'FORM'
      ? formOrBtn.querySelector('button[type="submit"], button.btn-primary')
      : formOrBtn;
    if (btn && btn.dataset.submitting === '1') return;
    const origText = btn ? btn.textContent : '';
    if (btn) {
      btn.dataset.submitting = '1';
      btn.disabled = true;
      btn.classList.add('is-busy');
      if (busyText) btn.textContent = busyText;
    }
    try {
      return await asyncFn();
    } finally {
      if (btn) {
        btn.dataset.submitting = '0';
        btn.disabled = false;
        btn.classList.remove('is-busy');
        btn.textContent = origText;
      }
    }
  };

  window.openGlassPromptModal = function ({
    title = 'إدخال قيمة',
    label = '',
    placeholder = '',
    inputType = 'text',
    minLength = 1,
    confirmText = 'تأكيد',
  } = {}) {
    return new Promise((resolve) => {
      // Reject overlapping legacy requests rather than orphaning a promise.
      if(document.getElementById('glassPromptBackdrop')||document.getElementById('glassConfirmBackdrop')){resolve(null);return;}
      const prior=document.activeElement;
      const bd = document.createElement('div');
      bd.setAttribute('role','dialog');bd.setAttribute('aria-modal','true');bd.tabIndex=-1;
      bd.setAttribute('aria-labelledby','gpTitle');
      bd.id = 'glassPromptBackdrop';
      bd.className = 'modal-backdrop open';
      bd.style.zIndex = '1700';
      const esc = (v) => String(v || '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
      bd.innerHTML = `
        <div class="panel modal-box" style="max-width:460px;">
          <div class="section-head" style="margin-bottom:12px;">
            <h3 id="gpTitle">${esc(title)}</h3>
            <button id="gpClose" type="button" class="btn btn-ghost btn-sm" aria-label="إغلاق">✕</button>
          </div>
          <form id="gpForm">
            <div class="field">
              ${label ? `<label for="gpInput">${esc(label)}</label>` : ''}
              <input id="gpInput" class="input" type="${esc(inputType)}" placeholder="${esc(placeholder)}" ${minLength > 0 ? `minlength="${minLength}" required` : ''} autocomplete="off">
            </div>
            <div id="gpErr" class="alert alert-error" role="alert"></div>
            <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px;">
              <button id="gpCancel" type="button" class="btn">إلغاء</button>
              <button type="submit" class="btn btn-primary">${esc(confirmText)}</button>
            </div>
          </form>
        </div>`;
      document.body.appendChild(bd);
      const inp = document.getElementById('gpInput');
      const err = document.getElementById('gpErr');
      let settled=false;
      const top=()=>Array.from(document.querySelectorAll('.modal-backdrop.open,dialog[open],[role="dialog"][aria-modal="true"]'))
        .filter(el=>el.isConnected&&el.getClientRects().length&&getComputedStyle(el).visibility==='visible')
        .sort((a,b)=>(Number(getComputedStyle(a).zIndex)||0)-(Number(getComputedStyle(b).zIndex)||0)).at(-1)===bd;
      const nodes=()=>Array.from(bd.querySelectorAll('button,input,select,textarea,a[href],[tabindex]'))
        .filter(el=>!el.disabled&&el.tabIndex>=0&&el.getClientRects().length&&getComputedStyle(el).visibility==='visible');
      const focus=el=>{try{(el||bd).focus({preventScroll:true});}catch(_){}};
      const done = val => {
        if(settled)return; settled=true;
        document.removeEventListener('keydown',onKey,true);
        bd.remove();
        if(prior?.isConnected&&prior.getClientRects().length)focus(prior);
        resolve(val);
      };
      const onKey=ev=>{
        if(!top()||ev.defaultPrevented||ev.isComposing)return;
        if(ev.key==='Escape'){ev.preventDefault();ev.stopImmediatePropagation();done(null);return;}
        if(ev.key==='Tab'){
          const list=nodes(),first=list[0],last=list.at(-1),active=document.activeElement;
          if(!first||!bd.contains(active)||(ev.shiftKey?active===first:active===last)){
            ev.preventDefault();ev.stopImmediatePropagation();focus(ev.shiftKey?last:first);
          }
        }
      };
      document.addEventListener('keydown',onKey,true);
      focus(bd.querySelector('#gpInput'));
      document.getElementById('gpClose').addEventListener('click', () => done(null));
      document.getElementById('gpCancel').addEventListener('click', () => done(null));
      bd.addEventListener('click', (ev) => { if (ev.target === bd) done(null); });
      document.getElementById('gpForm').addEventListener('submit', (ev) => {
        ev.preventDefault();
        const v = inp.value.trim();
        if (minLength > 0 && v.length < minLength) {
          err.textContent = `يرجى إدخال ${minLength} أحرف على الأقل.`;
          err.classList.add('show');
          return;
        }
        done(v);
      });

    });
  };

  window.openGlassConfirmModal = function (message, confirmText = 'تأكيد') {
    return new Promise((resolve) => {
      // Reject overlapping legacy requests rather than orphaning a promise.
      if(document.getElementById('glassPromptBackdrop')||document.getElementById('glassConfirmBackdrop')){resolve(false);return;}
      const prior=document.activeElement;
      const bd = document.createElement('div');
      bd.setAttribute('role','dialog');bd.setAttribute('aria-modal','true');bd.tabIndex=-1;
      bd.setAttribute('aria-labelledby','gcTitle');
      bd.id = 'glassConfirmBackdrop';
      bd.className = 'modal-backdrop open';
      bd.style.zIndex = '1750';
      const esc = (v) => String(v || '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
      bd.innerHTML = `
        <div class="panel modal-box" style="max-width:440px;">
          <div class="section-head" style="margin-bottom:12px;">
            <h3 id="gcTitle">تأكيد الإجراء</h3>
            <button id="gcClose" type="button" class="btn btn-ghost btn-sm" aria-label="إغلاق">✕</button>
          </div>
          <p style="color:var(--text-2);margin:0 0 18px;line-height:1.65;white-space:pre-line;overflow-wrap:anywhere;max-height:55vh;overflow:auto;">${esc(message)}</p>
          <div style="display:flex;gap:8px;justify-content:flex-end;">
            <button id="gcNo" type="button" class="btn">إلغاء</button>
            <button id="gcYes" type="button" class="btn btn-danger">${esc(confirmText)}</button>
          </div>
        </div>`;
      document.body.appendChild(bd);
      let settled=false;
      const top=()=>Array.from(document.querySelectorAll('.modal-backdrop.open,dialog[open],[role="dialog"][aria-modal="true"]'))
        .filter(el=>el.isConnected&&el.getClientRects().length&&getComputedStyle(el).visibility==='visible')
        .sort((a,b)=>(Number(getComputedStyle(a).zIndex)||0)-(Number(getComputedStyle(b).zIndex)||0)).at(-1)===bd;
      const nodes=()=>Array.from(bd.querySelectorAll('button,input,select,textarea,a[href],[tabindex]'))
        .filter(el=>!el.disabled&&el.tabIndex>=0&&el.getClientRects().length&&getComputedStyle(el).visibility==='visible');
      const focus=el=>{try{(el||bd).focus({preventScroll:true});}catch(_){}};
      const done = val => {
        if(settled)return; settled=true;
        document.removeEventListener('keydown',onKey,true);
        bd.remove();
        if(prior?.isConnected&&prior.getClientRects().length)focus(prior);
        resolve(val);
      };
      const onKey=ev=>{
        if(!top()||ev.defaultPrevented||ev.isComposing)return;
        if(ev.key==='Escape'){ev.preventDefault();ev.stopImmediatePropagation();done(false);return;}
        if(ev.key==='Tab'){
          const list=nodes(),first=list[0],last=list.at(-1),active=document.activeElement;
          if(!first||!bd.contains(active)||(ev.shiftKey?active===first:active===last)){
            ev.preventDefault();ev.stopImmediatePropagation();focus(ev.shiftKey?last:first);
          }
        }
      };
      document.addEventListener('keydown',onKey,true);
      focus(bd.querySelector('#gcNo'));
      document.getElementById('gcClose').addEventListener('click', () => done(false));
      document.getElementById('gcNo').addEventListener('click', () => done(false));
      document.getElementById('gcYes').addEventListener('click', () => done(true));
      bd.addEventListener('click', (e) => { if (e.target === bd) done(false); });
    });
  };

  window.validateDateRangeUI = function (dateFrom, dateTo) {
    if (dateFrom && dateTo && dateFrom > dateTo) {
      if (window.showToast) window.showToast('تاريخ البداية يجب أن يسبق تاريخ النهاية أو يساويه.', 'error');
      return false;
    }
    return true;
  };

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  let dashboardGeneration = 0;
  async function loadDashboard() {
    if(!state.user||!state.flatNav.some(x=>x.screen_name==='Dashboard'))return;
    const generation = ++dashboardGeneration;
    const status = document.getElementById('dashboardLoadStatus') || document.createElement('div');
    status.id = 'dashboardLoadStatus';
    status.setAttribute('role', 'status');
    const label = document.getElementById('chartPeriodLabel');
    if (!status.isConnected) label.insertAdjacentElement('afterend', status);
    status.textContent = 'جارٍ تحميل الفترة المحددة — القيم السابقة غير محدثة';
    const current = () => generation === dashboardGeneration &&
      document.getElementById('monthSelect')?.value === month &&
      document.getElementById('yearSelect')?.value === year;
    const countText = value => value == null || value === '' || !Number.isFinite(Number(value))
      ? 'غير متوفر' : Number(value).toLocaleString('en-US');
    const month = document.getElementById('monthSelect').value;
    const year = document.getElementById('yearSelect').value;
    try {
      const data = await apiFetch(`/api/dashboard/stats?year=${year}&month=${month}`);
      if (!current()) return;
      const k = data.stats.kpis;
      document.getElementById('kpiActiveItems').textContent = countText(k.active_items_count);
      document.getElementById('kpiLeafStores').textContent = countText(k.leaf_stores_count);
      document.getElementById('kpiMonthTrans').textContent = countText(k.month_transactions_count);
      document.getElementById('kpiMonthTransfers').textContent = countText(k.month_transfers_count);

      document.getElementById('chartPeriodLabel').textContent =
        `توزيع السندات خلال ${MONTHS_AR[Number(month) - 1]} ${year}`;
      if (window.ChartsPro) {
        window.ChartsPro.renderDailySplineChart(document.getElementById('dailyChartBox'), data.stats.daily_movements);
        const totals = { IN: 0, OUT: 0, TRANSFER: 0 };
        (data.stats.daily_movements || []).forEach((m) => { if (m.trans_type in totals) totals[m.trans_type] += Number(m.count); });
        window.ChartsPro.renderDonutChart(document.getElementById('transDonutBox'), [
          { label: 'سندات القبض (IN)', value: totals.IN, color: '#10B981' },
          { label: 'سندات الصرف (OUT)', value: totals.OUT, color: '#F43F5E' },
          { label: 'سندات التحويل (TRANSFER)', value: totals.TRANSFER, color: '#0EA5E9' },
        ], 'حركة');
        const ratio = (n, d) => n != null && d != null && n !== '' && d !== '' &&
          Number.isFinite(Number(n)) && Number.isFinite(Number(d)) && Number(d) > 0 &&
          Number(n) >= 0 && Number(n) <= Number(d) ? Math.round(Number(n) / Number(d) * 100) : null;
        window.ChartsPro.renderArcGauges(document.getElementById('readinessGaugesBox'), [
          { title: 'توازن التوريد للصرف', sub: 'نسبة القبض من الإجمالي', pct: ratio(totals.IN, totals.IN + totals.OUT), color: '#10B981' },
          { title: 'نشاط التحويلات الداخلية', sub: 'من إجمالي حركات الشهر', pct: ratio(k.month_transfers_count, k.month_transactions_count), color: '#0EA5E9' },
          { title: 'جاهزية المخازن والأمان', sub: 'غير مفحوصة', pct: null, color: '#8B5CF6' },
        ]);
        document.querySelectorAll('#dashboardView .kpi-card').forEach(card => {
          card.querySelector('.kpi-spark')?.remove();
          const history = document.createElement('div');
          history.className = 'kpi-spark';
          history.textContent = 'السجل التاريخي غير متوفر';
          card.appendChild(history);
        });
      } else {
        renderDailyChart(data.stats.daily_movements);
      }

      const tbody = document.getElementById('latestTransBody');
      const rows = data.stats.latest_transactions || [];
      if (rows.length === 0) {
        tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;color:var(--muted);padding:24px;">لا توجد حركات مسجلة حتى الآن.</td></tr>';
      } else {
        tbody.innerHTML = rows.map((r) => {
          const pillCls = r.trans_type === 'IN' ? 'pill-in' : r.trans_type === 'OUT' ? 'pill-out' : 'pill-transfer';
          return `
            <tr>
              <td class="mono">${escapeHtml(r.trans_no)}</td>
              <td><span class="pill ${pillCls}">${escapeHtml(r.trans_type_ar)}</span></td>
              <td class="mono">${escapeHtml(r.trans_date)}</td>
              <td>${escapeHtml(r.from_store || '—')}</td>
              <td>${escapeHtml(r.to_store || '—')}</td>
              <td>${escapeHtml(r.ordered_by || '—')}</td>
              <td>${escapeHtml(r.user_name || '—')}</td>
            </tr>`;
        }).join('');
      }

      const feed = document.getElementById('auditFeed');
      const logs = data.recent_audit || [];
      feed.innerHTML = logs.length
        ? logs.map((a) => `
            <div class="audit-item">
              <div class="audit-top">
                <strong style="font-size:13px;">${escapeHtml(a.entity_name)} · ${escapeHtml(a.action_type)}</strong>
                <span class="mono" style="font-size:11.5px;color:var(--muted);">${escapeHtml(a.performed_at)}</span>
              </div>
              <div class="audit-desc">${escapeHtml(a.description)}</div>
              <div class="audit-meta">بواسطة: ${escapeHtml(a.performed_by)}</div>
            </div>`).join('')
        : '<div style="color:var(--muted);font-size:13.5px;">لا توجد سجلات تدقيق حديثة.</div>';
      status.textContent = 'تم تحديث الفترة المحددة';
      if (window.AlertsUI && window.AlertsUI.getState()) { window.AlertsUI.refresh(); }
    } catch (err) {
      if (!current()) return;
      status.textContent = 'تعذّر تحديث الفترة — البيانات المعروضة غير محدثة. ';
      const retry = document.createElement('button');
      retry.type = 'button'; retry.className = 'btn btn-sm'; retry.textContent = 'إعادة المحاولة';
      retry.addEventListener('click', loadDashboard, { once: true }); status.appendChild(retry);
      console.error(err);
    }
  }

  function initModals() {
    const pwdModal = document.getElementById('pwdModal');
    const pwdAlert = document.getElementById('pwdAlert');
    const openPwd = () => {
      pwdAlert.classList.remove('show');
      document.getElementById('pwdForm').reset();
      pwdModal.classList.add('open');
    };
    const closePwd = () => pwdModal.classList.remove('open');

    document.getElementById('openPwdModalBtn').addEventListener('click', openPwd);
    document.getElementById('closePwdModal').addEventListener('click', closePwd);
    document.getElementById('cancelPwdBtn').addEventListener('click', closePwd);

    document.getElementById('pwdForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      pwdAlert.classList.remove('show');
      try {
        const res = await apiFetch('/api/auth/change-password', {
          method: 'POST',
          body: JSON.stringify({
            current_password: document.getElementById('curPwd').value,
            new_password: document.getElementById('newPwd').value,
          }),
        });
        pwdAlert.className = 'alert alert-ok show';
        pwdAlert.textContent = res.message || 'تم تحديث كلمة المرور بنجاح.';
        setTimeout(closePwd, 1200);
      } catch (err) {
        pwdAlert.className = 'alert alert-error show';
        pwdAlert.textContent = err.message;
      }
    });

    // Ctrl+K Command Palette
    const palModal = document.getElementById('paletteModal');
    const palInput = document.getElementById('paletteInput');
    const palList = document.getElementById('paletteList');

    let paletteGeneration = 0;
    let paletteTimer;
    async function renderPalette(query, generation) {
      const qRaw = (query || '').trim();
      const norm = window.TurboSearch ? window.TurboSearch.normalizeAr : ((s) => String(s || '').toLowerCase());
      const q = norm(qRaw);
      const matches = state.flatNav.filter(
        (item) => norm(item.title_ar).includes(q) || norm(item.screen_name).includes(q)
      );
      const screensHtml = matches.map((item) => `
        <div class="palette-item" data-screen="${escapeHtml(item.screen_name)}">
          <span>🧭 ${escapeHtml(item.title_ar)}</span>
          <span class="pill pill-phase">شاشة</span>
        </div>`).join('');

      let liveHtml = '';
      let searchFailed = false;
      const current = () => generation === paletteGeneration && palModal.classList.contains('open');
      if (!current()) return;
      if (qRaw.length >= 2 && window.TurboSearch) {
        try {
          const res = await window.TurboSearch.fetchCached(`/api/search/instant?q=${encodeURIComponent(qRaw)}&limit=10`, 'palette');
          if (!current()) return;
          if (res && res.items && res.items.length) {
            liveHtml = `<div style="font-size:11.5px;color:var(--muted);padding:8px 10px 4px;border-top:1px dashed var(--border);margin-top:6px;">⚡ نتائج الفهرس الفوري (${res.elapsed_ms} مللي ثانية)</div>` +
              res.items.map((it) => `
                <div class="palette-item" data-screen="${escapeHtml(it.screen)}" data-result-id="${escapeHtml(it.id)}" data-result-type="${escapeHtml(it.type)}" data-result-code="${escapeHtml(it.code || '')}">
                  <div style="min-width:0;">
                    <div style="font-weight:700;font-size:13px;">${escapeHtml(it.title)}</div>
                    <div style="font-size:11.5px;color:var(--muted);">${escapeHtml(it.subtitle || '')}</div>
                  </div>
                  <span class="pill pill-ok">${escapeHtml(it.type_ar)}</span>
                </div>`).join('');
          }
        } catch (_) { searchFailed = true; }
      }

      let erpLiveHtml = '';
      if (qRaw.length >= 2 && window.ErpDrawer360 && typeof window.ErpDrawer360.searchPaletteItems === 'function') {
        try {
          erpLiveHtml = await window.ErpDrawer360.searchPaletteItems(qRaw, escapeHtml, state.flatNav.map(i=>i.screen_name));
        } catch (_) { searchFailed = true; }
      }

      if (!current()) return;
      const notice = searchFailed ? '<div role="status" class="erp-callout erp-callout--danger">تعذر إكمال البحث — بعض النتائج غير متاحة.</div>' : '';
      const scopeNote = qRaw.length >= 2 ? '<div role="note" style="padding:8px;color:var(--muted)">فهرس السندات الفوري يغطي أحدث 1500 حركة؛ استخدم شاشة الحركات للبحث التاريخي.</div>' : '';
      palList.innerHTML = (notice + screensHtml + liveHtml + erpLiveHtml) || '<div style="padding:14px;color:var(--muted);text-align:center;">لا توجد نتائج مطابقة</div>';
      if (scopeNote) palList.insertAdjacentHTML('beforeend', scopeNote);

      palList.querySelectorAll('.palette-item').forEach((el) => {
        el.addEventListener('click', () => {
          palModal.classList.remove('open');
          const dType = el.getAttribute('data-d360-type');
          if (dType && window.ErpDrawer360) {
            if (dType === 'account') { window.ErpDrawer360.openAccount(Number(el.getAttribute('data-d360-id')), { apiFetch, escapeHtml }); return; }
            if (dType === 'customer') { try { window.ErpDrawer360.openCustomer(JSON.parse(el.getAttribute('data-d360-json')), { apiFetch, escapeHtml }); return; } catch (_) {} }
            if (dType === 'supplier') { try { window.ErpDrawer360.openSupplier(JSON.parse(el.getAttribute('data-d360-json')), { apiFetch, escapeHtml }); return; } catch (_) {} }
          }
          const found = state.flatNav.find((x) => x.screen_name === el.dataset.screen);
          if (found) {
            const recordId = Number(el.dataset.resultId);
            const record = Number.isSafeInteger(recordId) && recordId > 0 ? {id:recordId,type:el.dataset.resultType,code:el.dataset.resultCode} : null;
            if (record?.type === 'item' && window.ItemDrawer360) { window.ItemDrawer360.open(record.id, apiFetch); return; }
            selectScreen(found, record);
          }
        });
      });
    }

    function openPalette() {
      palModal.classList.add('open');
      palInput.value = '';
      clearTimeout(paletteTimer);
      renderPalette('', ++paletteGeneration);
      palInput.focus();
    }

    document.getElementById('openPaletteBtn').addEventListener('click', openPalette);
    palInput.addEventListener('input', (e) => {
      const query = e.target.value;
      const generation = ++paletteGeneration;
      clearTimeout(paletteTimer);
      palList.textContent = 'جارٍ البحث…';
      paletteTimer = setTimeout(() => renderPalette(query, generation), 250);
    });
    palModal.addEventListener('click', (e) => { if (e.target === palModal) palModal.classList.remove('open'); });

    document.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        openPalette();
      } else if (e.key === 'Escape') {
        palModal.classList.remove('open');
        closePwd();
      }
    });
  }

  async function bootstrap() {
    initTheme();
    initPeriodSelectors();
    initModals();

    document.getElementById('mobileMenuBtn').addEventListener('click', () => {
      document.getElementById('sidebar').classList.toggle('open');
    });
    document.getElementById('refreshBtn').addEventListener('click', loadDashboard);
    document.getElementById('backToDashBtn').addEventListener('click', () => {
      const dash = state.flatNav.find((x) => x.screen_name === 'Dashboard');
      if (dash) selectScreen(dash);
    });
    document.getElementById('logoutBtn').addEventListener('click', async () => {
      await fetch('/api/auth/logout', { method: 'POST' });
      window.WorkspacePro?.resetSession();
      window.TurboSearch?.clearCache();
      window.location.href = '/login';
    });

    try {
      const me = await apiFetch('/api/auth/me');
      state.user = me.user;
      state.navigation = me.navigation || [];
      const perms = me.permissions || {};
      const canAudit = Boolean(perms.AuditLog && perms.AuditLog.can_view);
      if (canAudit) {
        let sysGrp = state.navigation.find((g) => g.group_ar === 'إدارة النظام');
        if (!sysGrp) {
          sysGrp = { group_ar: 'إدارة النظام', items: [] };
          state.navigation.push(sysGrp);
        }
        if (!sysGrp.items.some((x) => x.screen_name === 'AuditLog')) {
          sysGrp.items.unshift({
            screen_name: 'AuditLog',
            title_ar: 'سجل التدقيق والرقابة',
            phase: 6,
            icon: 'shield',
            is_ready: true,
            can_add: false,
            can_edit: false,
            can_delete: false,
            can_print: Boolean(perms.AuditLog.can_print),
          });
        }
      }
      document.getElementById('brandTitle').textContent = me.app_name || 'الحسابات والمخازن والأرشفة';
      document.getElementById('brandOrg').textContent = me.org_name || '';
      document.getElementById('userFullName').textContent = me.user.full_name;
      document.getElementById('userHandle').textContent = `@${me.user.username}`;
      document.getElementById('userAvatar').textContent = (me.user.full_name || 'م').trim().charAt(0);
      const pill = document.getElementById('connPill');
      pill.innerHTML = `<span class="dot"></span> ${me.mode === 'demo' ? 'وضع المعاينة' : 'SQL Server متصل'}`;

      renderSidebar();
      window.WorkspacePro?.configureSession(JSON.stringify([me.user.user_id,me.org_name,me.mode]), state.flatNav);
      window.TurboSearch?.clearCache();
      window.moitCanNavigateToScreen = screenName => state.flatNav.some(x=>x.screen_name===screenName);
      window.moitNavigateToScreen = function (screenName, opts = {}) {
        const found = state.flatNav.find((x) => x.screen_name === screenName);
        if(!found)return false;
        if(opts?.quickNewTxType){
          if(screenName!=='Transactions'||found.can_add!==true||!['ANY','IN','OUT','TRANSFER'].includes(opts.quickNewTxType))return false;
          return selectScreen(found,{quickNewTxType:opts.quickNewTxType});
        }
        if (opts && opts.tab) window.__moitPendingReportTab = opts.tab;
        return selectScreen(found);
      };
      document.dispatchEvent(new Event('moit:authorized-navigation'));
      const fullAuditBtn = document.getElementById('openFullAuditBtn');
      
      // v11.0 Mobile Bottom Navigation Bar wiring
      document.querySelectorAll('#mobileBottomNav .mbn-btn').forEach((btn) => {
        if(btn.dataset.mbn!=='__MENU__')btn.disabled=!window.moitCanNavigateToScreen(btn.dataset.mbn);
        btn.addEventListener('click', () => {
          const target = btn.dataset.mbn;
          if (target === '__MENU__') {
            const sb = document.getElementById('sidebar') || document.querySelector('.sidebar');
            if (sb) sb.classList.toggle('open');
            return;
          }
          if (typeof window.moitNavigateToScreen === 'function') {
            Promise.resolve(window.moitNavigateToScreen(target)).then(ok=>{
              if(ok!==false&&state.activeScreen===target)document.querySelectorAll('#mobileBottomNav .mbn-btn').forEach(x=>x.classList.toggle('active', x===btn));
            });
          }
        });
      });

      if (fullAuditBtn) {
        fullAuditBtn.hidden = !canAudit;
        fullAuditBtn.addEventListener('click', () => window.moitNavigateToScreen('AuditLog'));
      }
      const refAlertsBtn = document.getElementById('refreshAlertsDashBtn');
      if (refAlertsBtn) {
        refAlertsBtn.addEventListener('click', () => { if (window.AlertsUI) window.AlertsUI.refresh(); });
      }
      if(window.moitCanNavigateToScreen('Dashboard'))await loadDashboard();
      else if(state.flatNav.length)selectScreen(state.flatNav[0]);
      else{
        document.getElementById('dashboardView').style.display='none';
        document.getElementById('moduleStageView').style.display='none';
        const empty=document.getElementById('masterView');
        empty.style.display='block';
        empty.textContent='لا توجد شاشات متاحة لهذا الحساب. راجع مسؤول الصلاحيات.';
      }
      if (window.AlertsUI) await window.AlertsUI.init({ apiFetch, escapeHtml });
    } catch (err) {
      console.error(err);
    }

    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js', { updateViaCache: 'none' }).then((registration) => registration.update()).catch(() => {});
    }
  }

  document.addEventListener('DOMContentLoaded', bootstrap);
  // v19.0 Phase 1 — Dynamic Policy UI Sync (Sidebar modules, Live FX Ticker, Org Branding)
  const _POLICY_SCREEN_MAP = {
    QuickPOS: 'mod_pos',
    Currencies: 'mod_multi_currency',
    ChequesRegister: 'mod_cheques',
    Archive: 'mod_dms_archive',
    ArchiveReports: 'mod_dms_archive',
    ArchiveSecurityGroups: 'mod_dms_archive',
    CostCenters: 'mod_cost_centers',
  };
  function applyEffectivePoliciesToUi(pol) {
    if (!pol || !pol.values) return;
    window.ERP_POLICIES = pol;
    const v = pol.values;
    const fxWrap = document.querySelector('.fx-ticker-wrap');
    if (fxWrap) fxWrap.style.display = v.mod_multi_currency === false ? 'none' : '';
    document.querySelectorAll('[data-screen]').forEach((el) => {
      const sc = el.getAttribute('data-screen');
      const mkey = _POLICY_SCREEN_MAP[sc];
      if (mkey && v[mkey] === false) el.style.display = 'none';
      else if (mkey) el.style.display = '';
    });
    if (v.org_display_name) {
      document.querySelectorAll('.brand-name, #orgBrandTitle').forEach((el) => {
        el.textContent = v.org_display_name;
      });
    }
  }
  async function loadEffectivePolicies() {
    try {
      const pol = await apiFetch('/api/policies/effective');
      applyEffectivePoliciesToUi(pol);
    } catch (_e) {}
  }
  window.addEventListener('erp:policies-updated', (ev) => applyEffectivePoliciesToUi(ev.detail));
  setTimeout(loadEffectivePolicies, 600);

})();
