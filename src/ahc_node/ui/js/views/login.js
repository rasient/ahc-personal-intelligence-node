import { h } from "../dom.js";
import { t, getLang } from "../i18n.js";
import { login } from "../main.js";
import { errText } from "../widgets.js";

export function loginView() {
  const err = h("p", { class: "error", role: "alert", id: "login-err" });
  const tok = h("input", { type: "password", id: "token", autocomplete: "off", spellcheck: "false", required: true, "aria-describedby": "token-help" });
  const remember = h("input", { type: "checkbox", id: "remember" });
  const btn = h("button", { class: "primary", type: "submit" }, t("login.submit"));
  const form = h("form", { class: "stack", novalidate: true, onsubmit: async (e) => {
    e.preventDefault();
    if (!tok.value.trim()) { err.textContent = t("login.empty"); tok.focus(); return; }
    btn.disabled = true; err.textContent = "";
    try { await login(tok.value, remember.checked); tok.value = ""; }
    catch (ex) { err.textContent = errText(ex); btn.disabled = false; tok.focus(); }
  } },
    h("div", {}, h("label", { for: "token" }, t("login.token")), tok, h("div", { id: "token-help", class: "muted small" }, t("login.help"))),
    h("div", { class: "check" }, remember, h("label", { for: "remember" }, t("login.remember")), h("div", { class: "muted small" }, t("login.remember.warn"))),
    err, btn);
  return h("div", { class: "card" }, h("h1", {}, t("login.title")), h("details", {}, h("summary", {}, getLang()==="hu"?"Első lépések":"Getting started"), h("ol", {}, (getLang()==="hu"?["Indítsd el a helyi node-ot: ahc-node init", "Indítsd a szolgáltatást: ahc-node serve", "A helyi tulajdonosi tokent add meg. Ne oszd meg másokkal."]:["Initialize the local node: ahc-node init", "Start the service: ahc-node serve", "Enter the local owner token. Never share it."]).map(x=>h("li",{},x)))), form,
    h("p", { class: "notice small" }, t("banner.preview")),
    h("p", { class: "muted small" }, t("login.noreset")));
}
