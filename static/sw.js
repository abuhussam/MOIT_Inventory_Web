const CACHE_NAME = 'inv-sys-__ASSET_VERSION__';
const LEGACY = new Set(['inv-sys-v15-0-tier1-gold-master']);
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) =>
      LEGACY.has(k) || /^inv-sys-19\.0\.2-rc[0-9]+-[a-f0-9]{16}$/.test(k)
    ).filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))).then(() => self.clients.claim())
  );
});
// Network only: do not cache authenticated API, documents or financial writes.
self.addEventListener('fetch', () => {});
