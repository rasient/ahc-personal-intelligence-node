import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t, getLang, setLang, LANGS } from "../i18n.js";
import { state, pref, setPref, loadTabToken, saveTabToken } from "../state.js";
import { logout } from "../main.js";
import { toast } from "../widgets.js";

export function settingsView(root) {
  const rem = h("input", { type: "checkbox", id: "s-rem", checked: !!loadTabToken(), onchange: (e) => {
    if (e.target.checked) saveTabToken(api.token); else saveTabToken(null);
    toast(t("common.saved"));
  } });
  const health = h("span", {}, "…");
  api.health().then((r) => { health.textContent = r.status + " · " + r.version; }).catch(() => { health.textContent = t("dash.unreachable"); });
  const caps = h("pre", { class: "mono" }, "…");
  if (state.me.actor_id === "owner") api.get("/v1/capabilities").then(r => { caps.textContent = JSON.stringify(r, null, 2); }).catch(() => { caps.textContent = t("dash.unreachable"); });
  const honesty = ["encryption", "softdelete", "purge", "backup", "audit", "remote", "tls", "offline", "export", "import", "adapters", "platforms"];
  mount(root, h("h1", {}, t("nav.settings")),
    h("section", { class: "card stack" }, h("h2", {}, t("set.display")),
      h("div", {}, h("label", { for: "s-lang" }, t("nav.language")), h("select", { id: "s-lang", onchange: (e) => setLang(e.target.value) }, Object.keys(LANGS).map((l) => h("option", { value: l, selected: l === getLang() }, LANGS[l]["lang.name"])))),
      h("div", {}, h("label", { for: "s-theme" }, t("nav.theme")), h("select", { id: "s-theme", onchange: (e) => { setPref("theme", e.target.value); document.documentElement.dataset.theme = e.target.value; } },
        ["auto", "light", "dark"].map((v) => h("option", { value: v, selected: v === pref("theme", "auto") }, t("theme." + v)))))),
    h("section", { class: "card stack" }, h("h2", {}, t("set.session")),
      h("dl", { class: "kv" }, h("dt", {}, t("admin.name")), h("dd", {}, state.me.name), h("dt", {}, "ID"), h("dd", { class: "mono" }, state.me.actor_id), h("dt", {}, t("admin.type")), h("dd", {}, state.me.actor_type),
        h("dt", {}, t("set.api")), h("dd", {}, health)),
      h("p", { class: "small" }, t("set.token.storage")),
      h("div", { class: "check" }, rem, h("label", { for: "s-rem" }, t("login.remember")), h("div", { class: "muted small" }, t("login.remember.warn"))),
      h("p", { class: "small" }, t("set.idle")), h("button", { type: "button", onclick: () => logout(null) }, t("nav.logout")),
      h("h3", {}, t("set.grants")),
      state.me.grants.length ? h("ul", {}, state.me.grants.map((g) => h("li", {}, g.resource + ":" + g.action + " ≤ " + g.max_sensitivity))) : h("p", { class: "muted" }, t("admin.nogrants"))),
    h("section", { class: "card stack" }, h("h2", {}, t("set.privacy")), h("p", {}, t("set.privacy.intro")), h("ul", {}, honesty.map((k) => h("li", {}, t("honesty." + k))))),
    h("section", { class: "card stack" }, h("h2", {}, t("set.cli")), h("p", {}, t("set.cli.text")), h("pre", { class: "mono" }, "ahc-node init\nahc-node reset-owner-token\nahc-node restore <archive>\nahc-node verify-backup <archive>\nahc-node encrypt-file <src> <dst>\nahc-node decrypt-file <src> <dst>")),
    state.me.actor_id === "owner" ? h("section", { class: "card stack" }, h("h2", {}, getLang() === "hu" ? "Platformképességek" : "Platform capabilities"), caps) : null,
    h("section", { class: "card stack" }, h("h2", {}, t("set.pwa")), h("p", {}, t("set.pwa.text"))));
}
