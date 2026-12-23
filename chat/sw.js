// Cache only public, generic assets. Never store pages, API responses or tokens.
const CACHE = 'everyday-public-v1';
const PUBLIC = ['/assets/offline.html', '/assets/everyday-192.png', '/assets/everyday-512.png'];
self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(PUBLIC)));
});
self.addEventListener('message', event => {
  if (event.data === 'ACTIVATE_UPDATE') self.skipWaiting();
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(key => key.startsWith('everyday-public-') && key !== CACHE).map(key => caches.delete(key))
  )).then(() => self.clients.claim()));
});
self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET' || event.request.mode !== 'navigate') return;
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith('/auth/')) return;
  event.respondWith(fetch(event.request).catch(async () =>
    (await caches.match('/assets/offline.html')) || Response.error()
  ));
});
