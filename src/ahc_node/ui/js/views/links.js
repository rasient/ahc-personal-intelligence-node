import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t } from "../i18n.js";
import { state } from "../state.js";
import { has, navigate } from "../main.js";
import { randomId } from "../util.js";
import { badge, errorBox, loading, toast, errText } from "../widgets.js";

const HREF = { memory: "#/memories/", decision: "#/decisions/", task: "#/tasks/", project: "#/projects/" };
const LISTERS = {
  memory: async () => (await api.listMemories(0, 100)).items,
  decision: async () => (await api.listDecisions(0, undefined, 100)).items,
  task: async () => (await api.listTasks()).items,
};
const RESOURCE = { memory: "memory", decision: "decision", task: "task" };

export function recordHref(kind, id) { return HREF[kind] ? HREF[kind] + encodeURIComponent(id) : null; }

// Provenance / evidence links of one record, plus a picker to add one (no ids are ever typed or pasted).
export function linksPanel(kind, id, { onChange } = {}) {
  const box = h("div", { class: "stack" });
  const human = state.me.actor_type === "HUMAN";
  async function load() {
    mount(box, loading());
    try {
      const items = await api.links(kind, id);
      const rows = items.length ? items.map((l) => h("li", {},
        badge(t("rel." + l.relation), l.relation === "contradicts" ? "b-bad" : "b-muted"), " ",
        l.direction === "in" ? "← " : "→ ", badge(t("kind." + l.kind), "b-muted"), " ",
        recordHref(l.kind, l.ref_id) ? h("a", { href: recordHref(l.kind, l.ref_id) }, l.title || l.ref_id) : h("span", { class: "mono" }, l.ref_id),
        l.created_by_type === "AI" ? " " : "", l.created_by_type === "AI" ? badge("AI", "b-ai") : "",
        human && l.direction === "out" ? h("button", { type: "button", class: "small", onclick: async () => { try { await api.revokeLink(l.id); toast(t("common.saved")); load(); onChange?.(); } catch (e) { toast(errText(e), true); } } }, t("pi.link.revoke")) : null))
        : [h("li", { class: "muted" }, t("pi.link.none"))];
      mount(box, h("ul", {}, rows), has(kind === "project" ? "task" : (RESOURCE[kind] || "memory"), "write") ? addForm() : null);
    } catch (e) { mount(box, errorBox(e)); }
  }
  function addForm() {
    const kindSel = h("select", { "aria-label": t("pi.link.kind") }, Object.keys(LISTERS).filter((k) => has(RESOURCE[k], "read")).map((k) => h("option", { value: k }, t("kind." + k))));
    const relSel = h("select", { "aria-label": t("pi.link.relation") }, ["evidence", "source", "relates", "derived_from", "contradicts", "supersedes"].map((r) => h("option", { value: r }, t("rel." + r))));
    const target = h("select", { "aria-label": t("pi.link.target") });
    async function fill() {
      mount(target, h("option", { value: "" }, t("common.loading")));
      try {
        const items = (await LISTERS[kindSel.value]()).filter((x) => !(kindSel.value === kind && x.id === id));
        mount(target, h("option", { value: "" }, t("pi.link.pick")), items.map((x) => h("option", { value: x.id }, (x.title || x.id).slice(0, 80))));
      } catch (e) { mount(target, h("option", { value: "" }, errText(e))); }
    }
    kindSel.addEventListener("change", fill); if (kindSel.options.length) fill();
    return h("form", { class: "row", onsubmit: async (e) => {
      e.preventDefault(); if (!target.value) return;
      try { await api.createLink({ src_kind: kind, src_id: id, dst_kind: kindSel.value, dst_id: target.value, relation: relSel.value }); toast(t("common.saved")); load(); onChange?.(); }
      catch (err) { toast(errText(err), true); }
    } }, relSel, kindSel, target, h("button", { type: "submit" }, t("pi.link.add")));
  }
  load();
  return box;
}

// Context-aware retrieval: local full-text search for records related to a title; one click links one as evidence.
export function relatedMemories(kind, id, text, { relation = "evidence", onChange } = {}) {
  const box = h("div", { class: "stack" });
  if (!has("memory", "read")) return box;
  (async () => {
    try {
      const hits = (await api.search(String(text).slice(0, 120), 5)).filter((m) => m.confirmation_status === "HUMAN_CONFIRMED");
      mount(box, hits.length ? h("ul", {}, hits.map((m) => h("li", {}, h("a", { href: "#/memories/" + encodeURIComponent(m.id) }, m.title), " ",
        has(kind === "project" ? "task" : kind, "write") ? h("button", { type: "button", onclick: async () => { try { await api.createLink({ src_kind: kind, src_id: id, dst_kind: "memory", dst_id: m.id, relation }); toast(t("common.saved")); onChange?.(); } catch (e) { toast(errText(e), true); } } }, t("pi.related.link")) : null)))
        : h("p", { class: "muted small" }, t("pi.related.none")));
    } catch { mount(box); }
  })();
  return box;
}

// Workflow buttons: derive a task / decision from a record, or ask a LOCAL model for task suggestions.
export function deriveBar(kind, rec) {
  const row = h("div", { class: "row" });
  const go = async (dst_kind) => {
    try { const r = await api.derive({ src_kind: kind, src_id: rec.id, dst_kind }); toast(t("common.saved")); navigate((dst_kind === "task" ? "#/tasks/" : "#/decisions/") + encodeURIComponent(r.id)); }
    catch (e) { toast(errText(e), true); }
  };
  const confirmed = kind === "decision" || rec.confirmation_status === "HUMAN_CONFIRMED";
  if (!confirmed) return h("p", { class: "muted small" }, t("pi.derive.needs_confirm"));
  if (has("task", "write")) row.append(h("button", { type: "button", onclick: () => go("task") }, "→ " + t("pi.derive.task")));
  if (kind === "memory" && has("decision", "write")) row.append(h("button", { type: "button", onclick: () => go("decision") }, "→ " + t("pi.derive.decision")));
  if (state.me.actor_id === "owner" && state.me.actor_type === "HUMAN" && has("task", "write")) {
    const prov = h("select", { "aria-label": "AI" }, ["ollama", "llamacpp"].map((x) => h("option", { value: x }, x)));
    const model = h("input", { type: "text", value: "qwen2.5:1.5b", maxlength: 120, "aria-label": t("chat.model") });
    const b = h("button", { type: "button", onclick: async () => {
      b.disabled = true;
      try { const r = await api.suggestTasks({ source_kind: kind, source_id: rec.id, provider: prov.value, model: model.value }); toast(t("pi.suggest.done", { n: r.tasks.length })); }
      catch (e) { toast(errText(e), true); } finally { b.disabled = false; }
    } }, t("pi.suggest.btn"));
    row.append(h("span", { class: "row" }, prov, model, b));
  }
  return row;
}

export function newConversationId() { return randomId(8); }
