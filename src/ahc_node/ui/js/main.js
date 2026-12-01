import { h, mount } from "./dom.js";
import { api } from "./api.js";
import { state, loadTabToken, saveTabToken, pref, setPref } from "./state.js";
import { t, detectLang, setLang, onLang, getLang, LANGS } from "./i18n.js";
import { announce, toast, errText } from "./widgets.js";
import { loginView } from "./views/login.js";
import { dashboardView } from "./views/dashboard.js";
import { memoriesView, memoryDetailView, trashView } from "./views/memories.js";
import { reviewView } from "./views/review.js";
import { decisionsView } from "./views/decisions.js";
import { auditView } from "./views/audit.js";
import { adminView } from "./views/admin.js";
import { dataView } from "./views/data.js";
import { settingsView } from "./views/settings.js";

import { chatView } from "./views/chat.js";
import { devicesView } from "./views/devices.js";
import { tasksView, projectsView } from "./views/tasks.js";

const IDLE_MS = 15 * 60 * 1000;
let idleTimer = null;
const app = document.getElementById("app");

export function has(resource, action) { return !!state.me?.grants?.some((g) => g.resource === resource && g.action === action); }
export function isHuman() { return state.me?.actor_type === "HUMAN"; }

const ROUTES = [
  { id: "dashboard", path: "dashboard", view: dashboardView },
  { id: "tasks", path: "tasks", view: tasksView, need: () => has("task", "read") },
  { id: "projects", path: "projects", view: projectsView, need: () => has("task", "read") },
  { id: "chat", path: "chat", view: chatView, need: () => state.me?.actor_id === "owner" && isHuman() },
  { id: "devices", path: "devices", view: devicesView, need: () => state.me?.actor_id === "owner" && isHuman() },
  { id: "memories", path: "memories", view: memoriesView },
  { id: "review", path: "review", view: reviewView },
  { id: "decisions", path: "decisions", view: decisionsView },
  { id: "trash", path: "trash", view: trashView },
  { id: "audit", path: "audit", view: auditView, need: () => has("audit", "read") },
  { id: "admin", path: "admin", view: adminView, need: () => has("admin", "manage") },
  { id: "data", path: "data", view: dataView },
  { id: "settings", path: "settings", view: settingsView },
];

export function logout(reason) {
  api.setToken(null); saveTabToken(null); state.me = null; clearTimeout(idleTimer);
  render();
  if (reason) toast(reason, true);
}
export function navigate(hash) { if (location.hash === hash) render(); else location.hash = hash; }

function resetIdle() {
  clearTimeout(idleTimer);
  if (state.me) idleTimer = setTimeout(() => logout(t("session.idle")), IDLE_MS);
}
for (const ev of ["pointerdown", "keydown", "touchstart"]) document.addEventListener(ev, resetIdle, { passive: true });

export async function login(token, remember) {
  const tok = token.trim();
  state.me = await api.probe(tok);   // throws on failure; nothing is stored or re-rendered in that case
  api.setToken(tok);
  saveTabToken(remember ? tok : null);
  resetIdle();
  if (!location.hash || location.hash === "#/login") location.hash = "#/dashboard";
  render();
}

function parseHash() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  return { name: parts[0] || "dashboard", arg: parts[1] || null };
}

function themeSelectApply() { document.documentElement.dataset.theme = pref("theme", "auto"); }

function topbar() {
  const langSel = h("select", { id: "lang-sel", "aria-label": t("nav.language"), onchange: (e) => setLang(e.target.value) },
    ...Object.keys(LANGS).map((l) => h("option", { value: l, selected: l === getLang() }, l.toUpperCase())));
  const themeSel = h("select", { id: "theme-sel", "aria-label": t("nav.theme"), onchange: (e) => { setPref("theme", e.target.value); themeSelectApply(); } },
    ...["auto", "light", "dark"].map((v) => h("option", { value: v, selected: v === pref("theme", "auto") }, t("theme." + v))));
  return h("header", { class: "topbar" },
    h("span", { class: "brand" }, "AHC Node"),
    h("span", { class: "badge b-warn", title: t("banner.preview") }, t("banner.preview.short")),
    state.me ? h("span", { class: "small" }, t("who.as", { name: state.me.name, type: state.me.actor_type })) : null,
    langSel, themeSel,
    state.me ? h("button", { type: "button", onclick: () => logout(null) }, t("nav.logout")) : null);
}

export function render() {
  document.getElementById("skip").textContent = t("nav.skip");
  document.title = "AHC Node";
  themeSelectApply();
  if (!state.me) {
    mount(app, topbar(), h("main", { id: "main", tabindex: "-1", class: "login" }, loginView()));
    return;
  }
  const { name, arg } = parseHash();
  const route = ROUTES.find((r) => r.path === name) || ROUTES[0];
  const allowed = !route.need || route.need();
  const links = ROUTES.filter((r) => !r.need || r.need()).map((r) =>
    h("li", {}, h("a", { href: "#/" + r.path, "aria-current": r.id === route.id ? "page" : null }, t("nav." + r.id))));
  const main = h("main", { id: "main", tabindex: "-1" });
  mount(app, h("div", { class: "shell" }, topbar(), h("nav", { class: "nav", "aria-label": t("nav.main") }, h("ul", {}, links)), main));
  const content = allowed ? route.view(main, arg) : h("p", { class: "error" }, t("err.forbidden"));
  if (!allowed) mount(main, h("h1", {}, t("err.forbidden")), content);
  announce(t("nav." + route.id));
  main.focus({ preventScroll: true });
}

async function boot() {
  setLang(detectLang(), false);
  themeSelectApply();
  api.onUnauthorized = () => logout(t("err.unauthenticated"));
  onLang(() => render());
  window.addEventListener("hashchange", render);
  const tabToken = loadTabToken();
  if (tabToken) { try { await login(tabToken, true); } catch { saveTabToken(null); render(); } } else render();
  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/ui/sw.js", { scope: "/ui/" }).catch(() => { /* offline shell is optional */ });
  }
}
boot();
