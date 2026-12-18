/*
 * Infonusolutions Billing PWA — service worker
 * Cache-first for app shell/static assets, network-first for navigations so
 * the POS keeps working (and shows cached invoices) when the device is offline.
 */
const CACHE = "infonus-billing-v4";

const PRECACHE = [
  "/",
  "/manifest.json",
  "/static/css/app.css",
  "/static/js/app.js",
  "/static/js/pos.js",
  "/static/js/reports.js",
  "/static/js/pdf_viewer.js",
  "/static/js/quotation_form.js",
  "/static/vendor/chart.umd.js",
  "/static/vendor/pdfjs/pdf.min.mjs",
  "/static/vendor/pdfjs/pdf.worker.min.mjs",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) =>
        Promise.all(
          PRECACHE.map((url) =>
            cache.add(url).catch(() => {
              /* a single missing asset must not break installation */
            })
          )
        )
      )
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // Never cache invoice PDFs or JSON APIs — they must always be fresh.
  if (url.pathname.includes("/api/") || url.pathname.endsWith("/pdf/")) return;

  // Navigations: network first, fall back to the cached app shell.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put("/", copy)).catch(() => {});
          return response;
        })
        .catch(() => caches.match("/"))
    );
    return;
  }

  // Static assets & pages: stale-while-revalidate — the cached copy paints
  // instantly, while the network copy replaces it in the background so code
  // changes are picked up on the next reload (never a permanently stale PWA).
  event.respondWith(
    caches.match(request).then((cached) => {
      const network = fetch(request)
        .then((response) => {
          if (response && response.status === 200 && response.type === "basic") {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy)).catch(() => {});
          }
          return response;
        })
        .catch(() => cached);
      return cached || network;
    })
  );
});
