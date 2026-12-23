// Keeps the app's shell for a lost connection. The network always comes first, so an update is never held back;
// answers of the API and pictures are not kept here.
const CACHE = 'wandbild-shell-6';
const PRECACHE = [
  '/', '/index.html', '/app.css', '/app.js', '/api.js', '/ui.js', '/words.js', '/welcome.js', '/today.js', '/day.js',
  '/art.js', '/wall.js', '/add.js', '/albums.js', '/suggest.js', '/backup.js', '/setup.js', '/manifest.webmanifest', '/sw.js', '/vendor/htm-preact-3.1.1.module.js',
  '/fonts/bodoni-moda.woff2', '/fonts/bodoni-moda-italic.woff2', '/brand/mark.svg', '/brand/favicon-32.png',
  '/brand/icon-180.png', '/brand/icon-192.png', '/brand/icon-512.png', '/brand/icon-maskable.png',
];
self.addEventListener('install', event => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(PRECACHE.map(path => new Request(path, { cache: 'reload' })))));
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) if (key !== CACHE) await caches.delete(key);
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== location.origin || !PRECACHE.includes(url.pathname)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const response = await fetch(event.request);
      if (response.ok) await cache.put(url.pathname, response.clone());
      return response;
    } catch {
      return (await cache.match(url.pathname)) || Response.error();
    }
  })());
});
