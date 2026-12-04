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

  let generation = 0;
  function clearCache(prefix = '') {
    ++generation;
    for (const [channel, entry] of inflight) {
      entry.ctrl.abort();
      inflight.delete(channel);
    }
    for (const key of cache.keys()) if (!prefix || key.startsWith(prefix)) cache.delete(key);
  }

  async function fetchCached(url, channel = 'default') {
    const prev = inflight.get(channel);
    if (prev && prev.url === url && prev.generation === generation) return prev.promise;
    if (prev) {
      prev.ctrl.abort();
      inflight.delete(channel);
    }
    const hit = cache.get(url);
    if (hit && Date.now() - hit.ts < TTL_MS) {
      cache.delete(url);
      cache.set(url, hit);
      return hit.data;
    }
    cache.delete(url);
    const ctrl = new AbortController();
    const entry = {ctrl, url, generation, promise:null};
    inflight.set(channel, entry);
    const current = () => generation === entry.generation && inflight.get(channel) === entry && !ctrl.signal.aborted;
    entry.promise = (async () => {
      try {
        const res = await fetch(url, { credentials:'same-origin', signal:ctrl.signal, cache:'no-store' });
        if (!current()) return null;
        if (res.status === 401) {
          clearCache();
          window.location.href = '/login';
          throw new Error('Unauthorized');
        }
        const data = await res.json();
        if (!current()) return null;
        if (!res.ok) throw new Error(data.detail || 'تعذر تنفيذ البحث.');
        if (cache.size >= MAX_CACHE) cache.delete(cache.keys().next().value);
        cache.set(url, {ts:Date.now(),data});
        return data;
      } catch (err) {
        if (ctrl.signal.aborted || (err && err.name === 'AbortError')) return null;
        throw err;
      } finally {
        if (inflight.get(channel) === entry) inflight.delete(channel);
      }
    })();
    return entry.promise;
  }

  // Auto-clear search cache whenever alerts/data mutate
  window.addEventListener('moit:alerts-refresh', () => clearCache());

  window.addEventListener('pagehide', () => clearCache());
  window.TurboSearch = { fetchCached, clearCache, normalizeAr };
})();
