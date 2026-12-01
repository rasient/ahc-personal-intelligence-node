import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t } from "../i18n.js";
import { state } from "../state.js";
import { has } from "../main.js";
import { badge, errorBox, loading, toast, errText } from "../widgets.js";

// Heuristic contradiction candidates (local, deterministic). A human decides; "mark" only records a link.
function rows(items, reload) {
  return items.length ? h("ul", { class: "plain" }, items.map((c) => h("li", {},
    h("a", { href: "#/memories/" + encodeURIComponent(c.a.id) }, c.a.title), " ⇄ ", h("a", { href: "#/memories/" + encodeURIComponent(c.b.id) }, c.b.title), " ",
    c.reasons.map((r) => badge(t("creason." + r), "b-warn")), " ", badge(Math.round(c.similarity * 100) + " %", "b-muted"), " ",
    c.acknowledged ? badge(t("pi.contra.marked"), "b-human") : (state.me.actor_type === "HUMAN" && has("memory", "write") ? h("button", { type: "button", onclick: async () => {
      try { await api.createLink({ src_kind: "memory", src_id: c.a.id, dst_kind: "memory", dst_id: c.b.id, relation: "contradicts" }); toast(t("common.saved")); reload(); } catch (e) { toast(errText(e), true); } } }, t("pi.contra.mark")) : null))))
    : h("p", { class: "muted" }, t("pi.contra.none"));
}
export function contradictionList(memoryId) {
  const box = h("div", { class: "stack" });
  const load = async () => {
    mount(box, loading());
    try { const r = await api.contradictions(memoryId); mount(box, h("p", { class: "small muted" }, t("pi.contra.method")), rows(r.items, load)); } catch (e) { mount(box, errorBox(e)); }
  };
  load();
  return box;
}
export function contradictionPanel(memoryId) {
  return h("details", {}, h("summary", {}, t("pi.contradictions")), contradictionList(memoryId));
}
