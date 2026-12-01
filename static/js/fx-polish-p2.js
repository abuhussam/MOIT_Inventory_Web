(() => {
  'use strict';

  // Only show shimmer skeleton if screen render takes >180ms (prevents jarring flash on fast loads)
  const SKELETON_HTML = `
    <div class="panel section-card fx-skeleton-wrap" aria-busy="true">
      <div class="fx-skel fx-skel-bar" style="width:42%;height:20px;margin-bottom:18px;"></div>
      <div class="fx-skel fx-skel-bar" style="width:100%;height:42px;margin-bottom:10px;"></div>
      <div class="fx-skel fx-skel-bar" style="width:100%;height:42px;margin-bottom:10px;"></div>
      <div class="fx-skel fx-skel-bar" style="width:86%;height:42px;"></div>
    </div>`;

  let skelTimer = null;
  document.addEventListener('click', (e) => {
    const btn = e.target.closest && e.target.closest('.sidebar .nav-item[data-screen]');
    if (!btn || btn.dataset.screen === 'Dashboard') return;
    if (skelTimer) clearTimeout(skelTimer);
    const mv = document.getElementById('masterView');
    if (!mv) return;
    const prevHtml = mv.innerHTML;
    skelTimer = setTimeout(() => {
      if (mv.innerHTML === prevHtml) mv.innerHTML = SKELETON_HTML;
    }, 180);
  }, true);
})();
