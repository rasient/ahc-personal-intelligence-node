import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t, getLang } from "../i18n.js";
import { fmtDate } from "../util.js";
import { errorBox, loading, badge, errText, toast } from "../widgets.js";

export function auditView(root) {
  const body = h("tbody", {});
  const filter = h("input", { type: "search", id: "afilter", "aria-label": t("audit.filter"), placeholder: t("audit.filter") });
  const verifyOut = h("div", { "aria-live": "polite" });
  let cursor = 0, rows = [];
  const more = h("button", { type: "button", hidden: true, onclick: () => load() }, t("common.more"));
  function draw() {
    const f = filter.value.trim().toLowerCase();
    mount(body, rows.filter((e) => !f || (e.action + " " + e.actor_id + " " + (e.resource_id || "") + " " + e.outcome).toLowerCase().includes(f)).map((e) => h("tr", {},
      h("td", {}, String(e.seq)), h("td", {}, fmtDate(e.ts, getLang())), h("td", {}, e.actor_id + " (" + e.actor_type + ")"), h("td", { class: "mono" }, e.action),
      h("td", {}, e.resource_type ? e.resource_type + (e.resource_id ? ":" + String(e.resource_id).slice(0, 12) : "") : "–"),
      h("td", {}, badge(e.outcome, e.outcome === "SUCCESS" ? "b-human" : "b-bad")),
      h("td", { class: "mono small" }, String(e.hash || "").slice(0, 10)))));
  }
  async function load() {
    try { const r = await api.audit(cursor, 100); rows = rows.concat(r.items); cursor = r.next_cursor; more.hidden = cursor == null; draw(); }
    catch (e) { mount(verifyOut, errorBox(e)); }
  }
  filter.addEventListener("input", draw);
  mount(root, h("h1", {}, t("nav.audit")), h("p", { class: "notice small" }, t("audit.honesty")),
    h("div", { class: "row" }, h("button", { class: "primary", type: "button", onclick: async () => {
      mount(verifyOut, loading());
      try { const r = await api.auditVerify();
        mount(verifyOut, h("div", { class: r.ok ? "notice" : "notice bad", role: "status" }, h("strong", {}, r.ok ? t("audit.verify.ok", { n: r.checked }) : t("audit.verify.bad", { seq: r.error_seq ?? "?" })),
          h("p", { class: "small mono" }, "head #" + (r.head?.seq ?? "–") + " " + (r.head?.hash || "")), r.note ? h("p", { class: "small" }, r.note) : null)); }
      catch (e) { mount(verifyOut, errorBox(e)); }
    } }, t("audit.verify")), filter), verifyOut,
    h("div", { class: "tablewrap" }, h("table", {}, h("caption", { class: "sr-only" }, t("nav.audit")),
      h("thead", {}, h("tr", {}, ["#", t("audit.time"), t("audit.actor"), t("audit.action"), t("audit.resource"), t("audit.outcome"), "hash"].map((x) => h("th", { scope: "col" }, x)))), body)), more);
  load();
}
