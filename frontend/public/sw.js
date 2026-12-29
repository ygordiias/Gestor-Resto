// v6: apaga as cópias do /pedir guardadas com o HTML do Gestor, de antes de a loja ter HTML próprio.
const CACHE_NAME = 'gestor-resto-v6';
const STATIC_CACHE = 'static-v6';
const DYNAMIC_CACHE = 'dynamic-v6';

// Arquivos para cache estático
const STATIC_ASSETS = [
  '/',
  '/index.html',
  '/manifest.json'
];

// Install event - cache static assets
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE).then((cache) => {
      return cache.addAll(STATIC_ASSETS);
    })
  );
  self.skipWaiting();
});

// Activate event - cleanup old caches
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((cacheNames) => {
      return Promise.all(
        cacheNames
          .filter((name) => name !== STATIC_CACHE && name !== DYNAMIC_CACHE)
          .map((name) => caches.delete(name))
      );
    })
  );
  self.clients.claim();
});

// Fetch event - network first, fallback to cache
self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);

  // Skip non-GET requests
  if (request.method !== 'GET') return;

  // Só o próprio site. Outros endereços (backend em outro domínio, fotos, extensões do
  // navegador como chrome-extension://) ficam com o navegador: interceptá-los gerava
  // "Uncaught (in promise) TypeError: Failed to fetch" no Console quando falhavam.
  if (url.origin !== self.location.origin) return;

  // Loja online: preço, pedido e saldo de pontos nunca vêm do cache nem ficam guardados nele.
  if (url.pathname.startsWith('/api/public/')) return;

  // Skip socket.io requests
  if (url.pathname.includes('socket.io')) return;

  // HTML navigation (index.html) e bundles JS/CSS -> network-first
  // (evita servir bundle antigo apos deploy)
  const isNavigation = request.mode === 'navigate' || url.pathname === '/' || url.pathname.endsWith('.html');
  const isAppBundle = url.pathname.startsWith('/static/js/') || url.pathname.startsWith('/static/css/');
  // Manifestos e ícones do app do cliente: do cache primeiro, uma logo nova nunca chegaria.
  const isAppIdentity = url.pathname.endsWith('manifest.json') || url.pathname.startsWith('/pedir-icones/');
  if (isNavigation || isAppBundle || isAppIdentity) {
    // 'no-cache': confere com o servidor mesmo que o navegador tenha o HTML guardado, senão a
    // versão velha seguiria depois de um deploy. O JS/CSS muda de nome a cada versão e não precisa.
    event.respondWith(
      (isAppBundle ? fetch(request) : fetch(request, { cache: 'no-cache' }))
        .then((response) => {
          if (response.ok) {
            const clone = response.clone();
            caches.open(DYNAMIC_CACHE).then((cache) => cache.put(request, clone)).catch(() => {});
          }
          return response;
        })
        .catch(() => doCache(request))
    );
    return;
  }

  // API requests - network first
  if (url.pathname.startsWith('/api')) {
    event.respondWith(
      fetch(request)
        .then((response) => {
          // Cache successful GET responses
          if (response.ok) {
            const responseClone = response.clone();
            caches.open(DYNAMIC_CACHE).then((cache) => {
              cache.put(request, responseClone);
            }).catch(() => {});
          }
          return response;
        })
        .catch(() => doCache(request))
    );
    return;
  }

  // Static assets - cache first
  event.respondWith(
    caches.match(request).then((cachedResponse) => {
      if (cachedResponse) {
        return cachedResponse;
      }
      return fetch(request).then((response) => {
        if (response.ok) {
          const responseClone = response.clone();
          caches.open(DYNAMIC_CACHE).then((cache) => {
            cache.put(request, responseClone);
          }).catch(() => {});
        }
        return response;
      }).catch(() => Response.error());
    })
  );
});

// Sem rede: só a cópia do mesmo endereço (o /pedir nunca recebe o HTML do Gestor); sem cópia, erro de rede comum (sem promessa rejeitada).
function doCache(request) {
  return caches.match(request).then((r) => r || Response.error());
}

// Background sync for offline orders
self.addEventListener('sync', (event) => {
  if (event.tag === 'sync-orders') {
    event.waitUntil(syncPendingOrders());
  }
});

async function syncPendingOrders() {
  // Will be triggered when connection is restored
  const clients = await self.clients.matchAll();
  clients.forEach(client => {
    client.postMessage({ type: 'SYNC_ORDERS' });
  });
}
