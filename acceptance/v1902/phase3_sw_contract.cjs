const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
(async () => {
  const handlers = {}, deleted = [];
  const current = 'inv-sys-19.0.2-rc1-0123456789abcdef';
  const old = 'inv-sys-19.0.2-rc1-abcdef0123456789';
  const legacy = 'inv-sys-v15-0-tier1-gold-master';
  const unrelated = ['another-app', 'inv-sys-other-app'];
  const src = fs.readFileSync('static/sw.js', 'utf8').replace('__ASSET_VERSION__', current.slice(8));
  vm.runInNewContext(src, {self: {addEventListener: (n, f) => handlers[n] = f,
    skipWaiting() {}, clients: {claim: async () => {}}}, caches: {
    keys: async () => [current, old, legacy, ...unrelated],
    delete: async k => deleted.push(k)
  }});
  let work;
  handlers.activate({waitUntil: p => work = p});
  await work;
  assert.deepEqual(deleted.sort(), [old, legacy].sort());
  handlers.fetch({request: {url: 'https://example.test/api/archive/files/1'}, respondWith() {throw Error('Sensitive fetch intercepted');}});
  console.log('PASS service-worker cache ownership, current cache preservation and network-only fetch contract');
})().catch(e => {console.error(e); process.exitCode=1;});
