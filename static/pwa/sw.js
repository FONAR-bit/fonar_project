/* Version 2: leave all requests, authentication redirects and POSTs to the
   browser. No fetch interception, Cache API, IndexedDB or background sync.
   This replaces version 1's synthetic offline response on navigation errors. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
