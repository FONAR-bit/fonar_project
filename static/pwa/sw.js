/* Network-only: no Cache API, IndexedDB, background sync or saved financial data. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate' || event.request.method !== 'GET' ||
      new URL(event.request.url).origin !== self.location.origin) return;
  event.respondWith(fetch(event.request, {cache: 'no-store'}).catch(() => new Response(
    '<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sin conexión · FONAR</title><body style="font-family:system-ui;background:#f7f9fa;color:#15334b;padding:2rem;max-width:36rem;margin:10vh auto"><h1>Estás sin conexión</h1><p>Conéctate a internet para consultar o guardar tu información en FONAR.</p><p>Esta pantalla no muestra información de tu cuenta.</p><button onclick="location.reload()" style="padding:.8rem 1rem">Volver a intentar</button></body></html>',
    {status: 503, headers: {'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store'}}
  )));
});
