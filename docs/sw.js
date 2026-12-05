/* Offline: serve anything already saved (app shell, trip data, audio); fall back to network. */
const CACHE = 'road-storyteller-v1';
self.addEventListener('install', (e) => {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(['./', 'index.html', 'app.js', 'style.css', 'manifest.webmanifest'])));
});
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {
  if (e.request.method !== 'GET') return;
  const url = new URL(e.request.url);
  const shell = url.pathname.endsWith('/') || /\.(html|js|css|json|webmanifest)$/.test(url.pathname);
  if (shell) {
    // network first for the app and trip data (so updates arrive), cache when offline
    e.respondWith(fetch(e.request).then((r) => {
      const copy = r.clone();
      caches.open(CACHE).then((c) => c.put(e.request, copy));
      return r;
    }).catch(() => caches.match(e.request, { ignoreSearch: true })));
  } else {
    // audio: cache first; Safari sends Range requests for media, so answer from the full cached file
    e.respondWith(caches.match(e.request, { ignoreSearch: true }).then((hit) => hit || fetch(e.request)));
  }
});
