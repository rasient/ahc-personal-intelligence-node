import { h, mount } from "./dom.js";
import { t } from "./i18n.js";

export function announce(msg) { const el = document.getElementById("live"); if (el) { el.textContent = ""; setTimeout(() => { el.textContent = msg; }, 30); } }

export function toast(msg, bad = false) {
  const box = document.getElementById("toasts");
  const el = h("div", { class: "toast" + (bad ? " bad" : ""), role: bad ? "alert" : "status" }, msg);
  box.append(el); announce(msg);
  setTimeout(() => el.remove(), bad ? 9000 : 4500);
}

export function errText(e) {
  if (!e) return t("err.unknown");
  const key = "err." + (e.code || "unknown");
  const base = t(key) === key ? t("err.unknown") : t(key);
  if (e.reason) { const rk = "reason." + e.reason; if (t(rk) !== rk) return base + " (" + t(rk) + ")"; }
  return base;
}

export function confirmDialog({ title, body, confirmLabel, danger = false, typed = null }) {
  return new Promise((resolve) => {
    const input = typed ? h("input", { type: "text", id: "dlg-typed", autocomplete: "off", spellcheck: "false", "aria-describedby": "dlg-typed-help" }) : null;
    const ok = h("button", { class: danger ? "danger" : "primary", type: "button", disabled: !!typed }, confirmLabel || t("common.confirm"));
    const cancel = h("button", { type: "button" }, t("common.cancel"));
    const dlg = h("dialog", { "aria-labelledby": "dlg-title" },
      h("h2", { id: "dlg-title" }, title),
      h("div", { class: "stack" }, ...(Array.isArray(body) ? body : [body]),
        typed ? h("div", {}, h("label", { for: "dlg-typed", id: "dlg-typed-help" }, t("confirm.type_exact", { text: typed })), h("p", { class: "mono" }, typed), input) : null),
      h("div", { class: "row" }, ok, cancel));
    const done = (v) => { dlg.close(); dlg.remove(); resolve(v); };
    if (input) input.addEventListener("input", () => { ok.disabled = input.value !== typed; });
    ok.addEventListener("click", () => { if (!typed || input.value === typed) done(true); });
    cancel.addEventListener("click", () => done(false));
    dlg.addEventListener("cancel", (e) => { e.preventDefault(); done(false); });
    document.body.append(dlg); dlg.showModal(); (input || cancel).focus();
  });
}

export function badge(text, cls, title) { return h("span", { class: "badge " + cls, title: title || null }, text); }
export function confirmationBadge(status) {
  if (status === "HUMAN_CONFIRMED") return badge("✔ " + t("conf.HUMAN_CONFIRMED"), "b-human", t("conf.HUMAN_CONFIRMED.help"));
  if (status === "AI_MODIFIED") return badge("◇ " + t("conf.AI_MODIFIED"), "b-ai", t("conf.AI_MODIFIED.help"));
  return badge("◇ " + t("conf.AI_PROPOSED"), "b-ai", t("conf.AI_PROPOSED.help"));
}
export function typeBadge(mt) {
  const cls = mt === "AI_INFERENCE" ? "b-ai" : mt === "VERIFIED_FACT" ? "b-warn" : "b-muted";
  const known = ["HUMAN_CLAIM", "AI_INFERENCE", "VERIFIED_FACT"].includes(mt);
  return badge(known ? t("mtype." + mt) : String(mt ?? "?"), cls, known ? t("mtype." + mt + ".help") : null);
}
export function levelBadge(level) {
  const map = { AUTONOMOUS: ["L1", "b-human"], DELEGATED_DOCUMENTED: ["L2", "b-warn"], HUMAN_APPROVAL_REQUIRED: ["L3", "b-bad"] };
  const [short, cls] = map[level] || ["L?", "b-muted"];
  return badge(short + " " + t("level." + level), cls, t("level." + level + ".help"));
}
export function classBadge(c) { return badge(t("class." + c), c === "CONSTITUTIONAL" ? "b-bad" : c === "HUMAN_REQUIRED" ? "b-warn" : "b-muted"); }
export function sensBadge(n) { return badge(t("sens.label", { n }), n >= 3 ? "b-bad" : n === 2 ? "b-warn" : "b-muted", t("sens." + n)); }
export function statusBadge(s) { return badge(t("dstatus." + s), s === "APPROVED" ? "b-human" : s === "PROPOSED" ? "b-warn" : s === "REJECTED" || s === "REVOKED" ? "b-bad" : "b-muted"); }
export function confidence(c) {
  if (c === null || c === undefined) return h("span", { class: "muted" }, t("confidence.none"));
  return h("span", {}, h("meter", { min: 0, max: 1, value: c, "aria-label": t("confidence.label") }), " ", Math.round(c * 100) + " %");
}
export function loading() { return h("p", { class: "muted", role: "status" }, t("common.loading")); }
export function errorBox(e) { return h("p", { class: "error", role: "alert" }, errText(e)); }
export function field(label, control, help, id) {
  return h("div", {}, h("label", { for: id }, label), control, help ? h("div", { class: "muted small" }, help) : null);
}
export function view(root, ...c) { mount(root, ...c); }
