// AHC service worker: caches ONLY the static UI shell (same-origin GET /ui/*).
// It never touches /v1/* (API responses, which contain personal data) and never stores tokens.
const CACHE = "ahc-shell-0.4.10";
const SHELL = [
  "/ui/", "/ui/app.css", "/ui/manifest.webmanifest", "/ui/icon.svg",
  "/ui/js/main.js", "/ui/js/widgets.js", "/ui/js/api.js", "/ui/js/dom.js", "/ui/js/i18n.js", "/ui/js/util.js", "/ui/js/state.js",
  "/ui/js/i18n/en.js", "/ui/js/i18n/hu.js",
  "/ui/js/views/login.js", "/ui/js/views/dashboard.js", "/ui/js/views/memories.js", "/ui/js/views/review.js",
  "/ui/js/views/decisions.js", "/ui/js/views/audit.js", "/ui/js/views/admin.js", "/ui/js/views/data.js",
  "/ui/js/views/settings.js", "/ui/js/views/chat.js", "/ui/js/views/devices.js",
  "/ui/js/views/tasks.js", "/ui/js/views/links.js", "/ui/js/views/intel.js", "/ui/js/views/contra.js"
];
self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k.startsWith("ahc-shell-") && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;       // not ours
  if (!(url.pathname === "/ui" || url.pathname.startsWith("/ui/"))) return;       // /v1/* etc: network only, never cached
  if (url.pathname === "/ui/sw.js") return;
  e.respondWith(
    fetch(req).then((res) => {
      if (res.ok && SHELL.includes(url.pathname)) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
      return res;
    }).catch(() => caches.match(req, { ignoreSearch: true }).then((hit) => hit || new Response("offline", { status: 503 })))
  );
});
