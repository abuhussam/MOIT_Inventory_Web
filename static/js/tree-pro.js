/* Futuristic Cyber-Glass RTL Interactive Tree Component (v6.7)
 * Used across Archive Folders (DMS), Stores Hierarchy, and Categories Hierarchy.
 * Exposes window.TreePro = { render, buildTree }
 */
(() => {
  'use strict';

  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function buildTree(flatItems, idKey, parentKey) {
    const map = new Map();
    const roots = [];
    (flatItems || []).forEach((item) => {
      map.set(item[idKey], { ...item, _children: [] });
    });
    map.forEach((node) => {
      const pid = node[parentKey];
      if (pid != null && map.has(pid) && pid !== node[idKey]) {
        map.get(pid)._children.push(node);
      } else {
        roots.push(node);
      }
    });
    return roots;
  }

  function render(container, opts) {
    const {
      items = [],
      idKey = 'id',
      parentKey = 'parent_id',
      labelKey = 'name',
      codeKey = '',
      badgeFn = null,
      iconFn = null,
      isLockedFn = null,
      activeId = null,
      onSelect = null,
      actionsFn = null, // (node) => [{ label, cls, title, onClick }]
      emptyText = 'لا توجد عناصر للعرض.',
      storageKey = 'moit_tree_collapsed',
      showControls = true,
      headerActionsHtml = '',
      topNode = null, // optional virtual root button e.g. "كل الأرشيف"
    } = opts || {};

    let collapsed = new Set();
    try {
      let saved = []; try { saved = JSON.parse(sessionStorage.getItem(storageKey) || '[]'); } catch (_) {}
      if (Array.isArray(saved)) collapsed = new Set(saved);
    } catch (_) {}

    const saveCollapsed = () => {
      try {
        try { sessionStorage.setItem(storageKey, JSON.stringify(Array.from(collapsed))); } catch (_) {}
      } catch (_) {}
    };

    const roots = buildTree(items, idKey, parentKey);

    function draw() {
      const controlsHtml = showControls
        ? `<div class="ftree-controls">
             <div style="display:flex;gap:6px;align-items:center;">
               <button type="button" class="ftree-ctrl-btn" data-act="expand-all" title="توسيع كل الفروع">⤢ توسيع الكل</button>
               <button type="button" class="ftree-ctrl-btn" data-act="collapse-all" title="طي كل الفروع">⤡ طي الكل</button>
             </div>
             ${headerActionsHtml}
           </div>`
        : '';

      let topHtml = '';
      if (topNode) {
        const isAct = activeId == null || activeId === '';
        topHtml = `
          <div class="ftree-node-row ftree-root-all ${isAct ? 'is-active' : ''}" data-top-node="1">
            <span class="ftree-node-icon">${topNode.icon || '🌐'}</span>
            <span class="ftree-node-label">${esc(topNode.label)}</span>
            ${topNode.badge !== undefined ? `<span class="ftree-badge">${esc(topNode.badge)}</span>` : ''}
          </div>`;
      }

      if (!roots.length && !topNode) {
        container.innerHTML = controlsHtml + `<div class="ftree-empty">${esc(emptyText)}</div>`;
        return;
      }

      function renderBranch(nodes, depth) {
        return `<ul class="ftree-list" data-depth="${depth}">` +
          nodes.map((node) => {
            const nid = node[idKey];
            const hasKids = node._children && node._children.length > 0;
            const isCol = collapsed.has(nid);
            const isAct = activeId != null && String(activeId) === String(nid);
            const locked = isLockedFn ? Boolean(isLockedFn(node)) : false;
            const icon = iconFn ? iconFn(node, hasKids, !isCol) : (hasKids ? (isCol ? '📁' : '📂') : '💠');
            const badge = badgeFn ? badgeFn(node) : '';
            const code = codeKey && node[codeKey] ? `<span class="ftree-code mono">${esc(node[codeKey])}</span>` : '';
            const acts = actionsFn ? actionsFn(node) : [];
            const actsHtml = acts.length
              ? `<div class="ftree-actions">${acts.map((a, idx) =>
                  `<button type="button" class="ftree-act-btn ${a.cls || ''}" data-nid="${esc(nid)}" data-aidx="${idx}" title="${esc(a.title || a.label)}">${a.label}</button>`
                ).join('')}</div>`
              : '';

            return `
              <li class="ftree-item ${hasKids ? 'has-children' : 'is-leaf'} ${isCol ? 'is-collapsed' : 'is-expanded'}" style="--depth:${depth};">
                <div class="ftree-node-row ${isAct ? 'is-active' : ''} ${locked ? 'is-locked' : ''}" data-nid="${esc(nid)}">
                  ${hasKids
                    ? `<button type="button" class="ftree-toggle" data-toggle-id="${esc(nid)}" aria-label="توسيع/طي"><span class="ftree-chev">▾</span></button>`
                    : `<span class="ftree-leaf-dot"></span>`
                  }
                  <span class="ftree-node-icon">${icon}</span>
                  ${code}
                  <span class="ftree-node-label" title="${esc(node[labelKey])}">${esc(node[labelKey])}</span>
                  ${locked ? '<span class="ftree-lock-pill" title="محمي بكلمة مرور">🔒</span>' : ''}
                  ${badge !== '' && badge !== null && badge !== undefined ? `<span class="ftree-badge">${badge}</span>` : ''}
                  ${actsHtml}
                </div>
                ${hasKids ? `<div class="ftree-children">${renderBranch(node._children, depth + 1)}</div>` : ''}
              </li>`;
          }).join('') +
        `</ul>`;
      }

      container.innerHTML = `<div class="ftree-wrap">${controlsHtml}${topHtml}${renderBranch(roots, 0)}</div>`;

      // Bind expand/collapse all
      const expBtn = container.querySelector('[data-act="expand-all"]');
      if (expBtn) expBtn.addEventListener('click', () => { collapsed.clear(); saveCollapsed(); draw(); });
      const colBtn = container.querySelector('[data-act="collapse-all"]');
      if (colBtn) colBtn.addEventListener('click', () => {
        items.forEach((it) => collapsed.add(it[idKey]));
        saveCollapsed();
        draw();
      });

      // Bind topNode
      const topEl = container.querySelector('[data-top-node="1"]');
      if (topEl && topNode && topNode.onClick) {
        topEl.addEventListener('click', () => topNode.onClick());
      }

      // Bind toggles
      container.querySelectorAll('.ftree-toggle').forEach((btn) => {
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          const rawId = btn.dataset.toggleId;
          const match = items.find((x) => String(x[idKey]) === String(rawId));
          const key = match ? match[idKey] : rawId;
          if (collapsed.has(key)) collapsed.delete(key);
          else collapsed.add(key);
          saveCollapsed();
          draw();
        });
      });

      // Bind node select
      if (onSelect) {
        container.querySelectorAll('.ftree-node-row[data-nid]').forEach((row) => {
          row.addEventListener('click', (e) => {
            if (e.target.closest('.ftree-act-btn') || e.target.closest('.ftree-toggle')) return;
            const node = items.find((x) => String(x[idKey]) === String(row.dataset.nid));
            if (node) onSelect(node);
          });
        });
      }

      // Bind inline node action buttons
      if (actionsFn) {
        container.querySelectorAll('.ftree-act-btn').forEach((btn) => {
          btn.addEventListener('click', (e) => {
            e.stopPropagation();
            const node = items.find((x) => String(x[idKey]) === String(btn.dataset.nid));
            if (!node) return;
            const acts = actionsFn(node);
            const act = acts[Number(btn.dataset.aidx)];
            if (act && act.onClick) act.onClick(node);
          });
        });
      }
    }

    draw();
  }

  window.TreePro = { render, buildTree };
})();
