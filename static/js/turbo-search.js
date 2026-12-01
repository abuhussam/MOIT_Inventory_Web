/* Client-Side Turbo Search Engine (v7.1):
 * - Automatic AbortController cancellation (zero stale race conditions)
 * - 60-entry LRU response cache (15s TTL -> 0ms instant backspace/re-query)
 * - Arabic orthographic normalization helper
 * Exposes window.TurboSearch = { fetchCached, clearCache, normalizeAr }
 */
(() => {
  'use strict';

  const MAX_CACHE = 60;
  const TTL_MS = 15000;
  const cache = new Map();
  const inflight = new Map(); // channel -> AbortController

  function normalizeAr(str) {
    return String(str || '')
      .trim()
      .toLowerCase()
      .replace(/[\u064B-\u065F\u0670\u0640]/g, '')
      .replace(/[أإآ]/g, 'ا')
      .replace(/ة/g, 'ه')
      .replace(/ى/g, 'ي');
  }

  function clearCache(prefix = '') {
    if (!prefix) { cache.clear(); return; }
    for (const k of Array.from(cache.keys())) {
      if (k.startsWith(prefix)) cache.delete(k);
    }
  }

  async function fetchCached(url, channel = 'default') {
    const now = Date.now();
    const hit = cache.get(url);
    if (hit && (now - hit.ts) < TTL_MS) {
      // Refresh LRU position
      cache.delete(url);
      cache.set(url, hit);
      return hit.data;
    }

    // Abort any older in-flight request on the same search channel
    const prev = inflight.get(channel);
    if (prev) {
      try { prev.abort(); } catch (_) {}
    }
    const ctrl = new AbortController();
    inflight.set(channel, ctrl);

    try {
      const res = await fetch(url, { credentials: 'same-origin', signal: ctrl.signal });
      if (res.status === 401) {
        window.location.href = '/login';
        throw new Error('Unauthorized');
      }
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'تعذر تنفيذ البحث.');

      if (cache.size >= MAX_CACHE) {
        const oldestKey = cache.keys().next().value;
        cache.delete(oldestKey);
      }
      cache.set(url, { ts: Date.now(), data });
      return data;
    } catch (err) {
      if (err && err.name === 'AbortError') return null; // superseded by newer keystroke
      throw err;
    } finally {
      if (inflight.get(channel) === ctrl) inflight.delete(channel);
    }
  }

  // Auto-clear search cache whenever alerts/data mutate
  window.addEventListener('moit:alerts-refresh', () => clearCache());

  window.TurboSearch = { fetchCached, clearCache, normalizeAr };
})();
