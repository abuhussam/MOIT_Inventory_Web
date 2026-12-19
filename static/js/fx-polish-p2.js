(() => {
  'use strict';

  // Only show shimmer skeleton if screen render takes >180ms (prevents jarring flash on fast loads)
  const SKELETON_HTML = `
    <div class="panel section-card fx-skeleton-wrap" aria-hidden="true">
      <div class="fx-skel fx-skel-bar" style="width:42%;height:20px;margin-bottom:18px;"></div>
      <div class="fx-skel fx-skel-bar" style="width:100%;height:42px;margin-bottom:10px;"></div>
      <div class="fx-skel fx-skel-bar" style="width:100%;height:42px;margin-bottom:10px;"></div>
      <div class="fx-skel fx-skel-bar" style="width:86%;height:42px;"></div>
    </div>`;

  // A requested navigation may still be waiting for a discard decision.
  // Only decorate the renderer-owned status, never replace a form or cart.
  window.moitDeferSkeleton = (view, status, signal) => {
    const timer = setTimeout(() => {
      if (signal.aborted || !view.isConnected || view.getAttribute('aria-busy') !== 'true'
          || view.childElementCount !== 1 || status.parentElement !== view
          || status.getAttribute('role') !== 'status') return;
      status.insertAdjacentHTML('beforeend', SKELETON_HTML);
    }, 180);
    return () => clearTimeout(timer);
  };
})();
