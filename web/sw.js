// Bump the shell version whenever a shell asset changes.
const CACHE_PREFIX = 'wandbild-shell-';
const CACHE_NAME = CACHE_PREFIX + 'v0.1.75-version-footer';
const PRECACHE = [
  '/', '/index.html', '/app.css', '/app.js', '/menu.js', '/menu.json', '/api.js', '/api-access.js', '/people.js', '/tags.js', '/selection.js', '/art-settings.js', '/vault.js', '/retag.js', '/thumb.js', '/wall-thumb.js', '/vault-preview.js', '/tag-chips.js', '/picture.js', '/picture-pin.js', '/show-card.js', '/review.js', '/import.js', '/signin.js', '/displays.js', '/show-now.js', '/daytypes.js', '/templates.js', '/plugins.js', '/plugin-designs.js', '/plan-editor.js', '/plan-model.js', '/start.js', '/settings.js', '/preview-pane.js', '/tv-status.js', '/manifest.webmanifest', '/sw.js',
  '/vendor/htm-preact-3.1.1.module.js', '/design/tokens/tokens.css', '/design/tokens/wandbild-tokens.css',
  '/design/components/components.css', '/design/components/admin.css', '/design/logo/lockup.svg', '/design/logo/mark.svg', '/design/logo/mark-on-dark.svg', '/design/logo/lockup-on-dark.svg', '/design/fonts/hanken-grotesk-latin-400-italic.woff2',
  '/design/fonts/hanken-grotesk-latin-400-normal.woff2',
  '/design/fonts/hanken-grotesk-latin-600-normal.woff2',
  '/design/fonts/hanken-grotesk-latin-800-normal.woff2',
  '/design/app-icon/icon-180.png', '/design/app-icon/icon-192.png', '/design/app-icon/icon-512.png',
  '/design/app-icon/icon-512-maskable.png', '/design/app-icon/favicon.svg', '/design/app-icon/favicon-32.png',
  '/design/app-icon/splash-light.png', '/design/app-icon/splash-dark.png',
];
self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    // A missing icon must not prevent offline shell installation.
    await Promise.all(PRECACHE.map(async path => {
      const response = await fetch(path, { cache: 'reload' });
      if (response.ok) await cache.put(path, response);
      else if (!path.startsWith('/design/app-icon/')) throw new Error(`Missing shell asset: ${path}`);
    }));
  })());
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin ||
      url.search || !PRECACHE.includes(url.pathname)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE_NAME);
    try {
      const response = await fetch(event.request);
      if (!response.ok) throw new Error('Shell fetch failed');
      await cache.put(url.pathname, response.clone());
      return response;
    } catch (_) {
      return (await cache.match(url.pathname)) || Response.error();
    }
  })());
});
