// Offline copy of the Pakistan website. Your money data is not stored here.
const CACHE = "pk-finance-v1";
const FILES = [
  "./",
  "https://cdn.jsdelivr.net/npm/xlsx@0.18.5/dist/xlsx.full.min.js",
  "https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js",
  "https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js",
  "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth-compat.js",
  "https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore-compat.js"
];
const HOSTS = ["cdn.jsdelivr.net","cdnjs.cloudflare.com","unpkg.com","cdn.sheetjs.com","www.gstatic.com","fonts.googleapis.com","fonts.gstatic.com"];
self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => Promise.allSettled(FILES.map(u => c.add(u)))));
  self.skipWaiting();
});
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== "GET") return;
  const own = url.origin === location.origin;
  if (!own && !HOSTS.includes(url.hostname)) return;   // database traffic is left alone
  const save = res => { if (res.ok || res.type === "opaque") { const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)); } return res; };
  if (own) e.respondWith(fetch(req).then(save).catch(() => caches.match(req, {ignoreSearch: true}).then(r => r || caches.match("./"))));
  else e.respondWith(caches.match(req).then(r => r || fetch(req).then(save)));
});
