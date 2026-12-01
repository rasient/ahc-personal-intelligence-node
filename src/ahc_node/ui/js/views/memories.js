import { h, mount, clear } from "../dom.js";
import { api } from "../api.js";
import { t, getLang } from "../i18n.js";
import { state } from "../state.js";
import { has, navigate } from "../main.js";
import { fmtDate, parseTags, localToIso, isoToLocal } from "../util.js";
import { badge, confirmationBadge, typeBadge, sensBadge, levelBadge, confidence, errorBox, loading, toast, errText, confirmDialog, field } from "../widgets.js";
import { linksPanel, deriveBar } from "./links.js";
import { contradictionPanel } from "./contra.js";

export function memoryCard(m, actions) {
  const ai = m.confirmation_status !== "HUMAN_CONFIRMED";
  return h("article", { class: "item " + (ai ? "ai" : "human") },
    h("h3", {}, h("a", { href: "#/memories/" + encodeURIComponent(m.id) }, m.title)),
    h("div", { class: "row" }, confirmationBadge(m.confirmation_status), m.memory_type ? typeBadge(m.memory_type) : null,
      sensBadge(m.sensitivity), m.governance_level ? levelBadge(m.governance_level) : null, badge(m.category, "b-muted")),
    m.snippet ? h("p", { class: "content small" }, m.snippet.replace(/[\[\]]/g, "")) : (m.content ? h("p", { class: "content small" }, m.content.length > 240 ? m.content.slice(0, 240) + "…" : m.content) : null),
    m.confidence !== undefined ? h("div", { class: "small" }, t("mem.confidence"), ": ", confidence(m.confidence)) : null,
    actions ? h("div", { class: "row" }, actions) : null);
}

export function memoriesView(root, arg) {
  if (arg === "new") return memoryForm(root, null);
  if (arg) return memoryDetailView(root, arg);
  const list = h("div", { "aria-live": "polite" });
  const q = h("input", { type: "search", id: "q", maxlength: 200, autocomplete: "off", "aria-label": t("mem.search") });
  const cat = h("input", { type: "text", id: "cat", maxlength: 64, "aria-label": t("mem.category"), placeholder: t("mem.category") });
  let cursor = 0;
  const more = h("button", { type: "button", hidden: true }, t("common.more"));
  async function load(reset) {
    if (reset) { cursor = 0; clear(list); }
    list.append(loading());
    try {
      const term = q.value.trim();
      let items, next = null;
      if (term) { items = await api.search(term, 50, cat.value.trim() || undefined); }
      else { const r = await api.listMemories(cursor, 50, cat.value.trim() || undefined); items = r.items; next = r.next_cursor; }
      list.querySelector("[role=status]")?.remove();
      if (reset && !items.length) list.append(h("p", { class: "muted" }, t("common.empty")));
      items.forEach((m) => list.append(memoryCard(m)));
      cursor = next; more.hidden = next == null;
    } catch (e) { list.querySelector("[role=status]")?.remove(); list.append(errorBox(e)); }
  }
  more.addEventListener("click", () => load(false));
  const form = h("form", { class: "row", role: "search", onsubmit: (e) => { e.preventDefault(); load(true); } },
    h("div", {}, h("label", { for: "q", class: "sr-only" }, t("mem.search")), q), cat,
    h("button", { class: "primary", type: "submit" }, t("mem.search.btn")));
  mount(root, h("div", { class: "row" }, h("h1", {}, t("nav.memories")),
      has("memory", "write") ? h("a", { class: "btn primary", href: "#/memories/new" }, t("mem.new")) : null),
    h("p", { class: "muted small" }, t("mem.search.help")), form, list, more);
  load(true);
}

function lines(text) { return String(text || "").split("\n").map((s) => s.trim()).filter(Boolean); }

export function memoryForm(root, m) {
  const editing = !!m;
  const isAi = state.me.actor_type === "AI";
  const f = {
    title: h("input", { type: "text", id: "f-title", maxlength: 200, required: true, value: m?.title || "" }),
    content: h("textarea", { id: "f-content", maxlength: 100000 }, m?.content || ""),
    category: h("input", { type: "text", id: "f-cat", maxlength: 64, required: true, value: m?.category || "" }),
    tags: h("input", { type: "text", id: "f-tags", value: (m?.tags || []).join(", ") }),
    sens: h("select", { id: "f-sens" }, [0, 1, 2, 3].map((n) => h("option", { value: n, selected: n === (m?.sensitivity ?? 1) }, t("sens." + n)))),
    mtype: h("select", { id: "f-mtype", disabled: isAi }, (isAi ? ["AI_INFERENCE"] : ["HUMAN_CLAIM", "VERIFIED_FACT", "AI_INFERENCE"]).map((k) =>
      h("option", { value: k, selected: k === (m?.memory_type || (isAi ? "AI_INFERENCE" : "HUMAN_CLAIM")) }, t("mtype." + k)))),
    source: h("input", { type: "text", id: "f-source", maxlength: 1000, value: m?.source && !String(m.source).startsWith("actor:") ? m.source : "" }),
    conf: h("input", { type: "number", id: "f-conf", min: 0, max: 1, step: 0.05, value: m?.confidence ?? "" }),
    from: h("input", { type: "datetime-local", id: "f-from", value: isoToLocal(m?.valid_from) }),
    until: h("input", { type: "datetime-local", id: "f-until", value: isoToLocal(m?.valid_until) }),
    refs: h("textarea", { id: "f-refs" }, (m?.provenance?.evidence_refs || []).join("\n")),
  };
  const err = h("p", { class: "error", role: "alert" });
  const submit = h("button", { class: "primary", type: "submit" }, t("common.save"));
  const form = h("form", { class: "stack", novalidate: true, onsubmit: async (e) => {
    e.preventDefault(); err.textContent = "";
    const body = { title: f.title.value.trim(), content: f.content.value, category: f.category.value.trim(), tags: parseTags(f.tags.value), sensitivity: Number(f.sens.value) };
    if (!body.title || !body.category) { err.textContent = t("err.validation_error"); return; }
    if (!isAi) body.memory_type = f.mtype.value;
    if (f.source.value.trim()) body.source = f.source.value.trim();
    if (f.conf.value !== "") body.confidence = Number(f.conf.value);
    if (f.from.value) body.valid_from = localToIso(f.from.value);
    if (f.until.value) body.valid_until = localToIso(f.until.value);
    const refs = lines(f.refs.value);
    if (refs.length) body.provenance = { evidence_refs: refs };
    if (body.memory_type === "VERIFIED_FACT" && !refs.length) { err.textContent = t("mem.verified.needs_refs"); f.refs.focus(); return; }
    submit.disabled = true;
    try {
      const r = editing ? await api.updateMemory(m.id, { ...body, expected_version: m.version }) : await api.createMemory(body);
      toast(t("common.saved")); navigate("#/memories/" + encodeURIComponent(r.id));
    } catch (ex) {
      err.textContent = errText(ex) + (ex.code === "version_conflict" ? " – " + t("mem.conflict") : ""); submit.disabled = false;
    }
  } },
    field(t("mem.title"), f.title, null, "f-title"), field(t("mem.content"), f.content, null, "f-content"),
    h("div", { class: "grid" }, field(t("mem.category"), f.category, null, "f-cat"), field(t("mem.tags"), f.tags, t("mem.tags.help"), "f-tags"),
      field(t("mem.sensitivity"), f.sens, null, "f-sens")),
    h("h2", {}, t("mem.provenance")),
    h("div", { class: "notice small" }, isAi ? t("mem.ai.note") : t("mem.human.note")),
    h("div", { class: "grid" }, field(t("mem.type"), f.mtype, null, "f-mtype"), field(t("mem.source"), f.source, t("mem.source.help"), "f-source"),
      field(t("mem.confidence"), f.conf, t("mem.confidence.help"), "f-conf")),
    field(t("mem.refs"), f.refs, t("mem.refs.help"), "f-refs"),
    h("div", { class: "grid" }, field(t("mem.valid_from"), f.from, null, "f-from"), field(t("mem.valid_until"), f.until, null, "f-until")),
    err, h("div", { class: "row" }, submit, h("a", { class: "btn", href: editing ? "#/memories/" + encodeURIComponent(m.id) : "#/memories" }, t("common.cancel"))));
  mount(root, h("h1", {}, editing ? t("mem.edit") : t("mem.new")), editing ? h("p", { class: "notice small" }, t("mem.edit.note")) : null, form);
  f.title.focus();
}

export function memoryDetailView(root, id) {
  mount(root, h("h1", {}, t("nav.memories")), loading());
  (async () => {
    let m, vers = null, verr = null;
    try { m = await api.getMemory(id); } catch (e) { mount(root, h("h1", {}, t("nav.memories")), errorBox(e), h("a", { href: "#/memories" }, t("common.back"))); return; }
    try { vers = await api.memoryVersions(id); } catch (e) { verr = e; }
    const pv = m.provenance || {};
    const body = h("div", { class: "stack" });
    const actions = h("div", { class: "row" });
    if (m.confirmation_status !== "HUMAN_CONFIRMED" && has("memory", "confirm") && state.me.actor_type === "HUMAN")
      actions.append(h("button", { class: "primary", type: "button", onclick: async () => {
        const ok = await confirmDialog({ title: t("mem.confirm.title"), body: [h("p", {}, t("mem.confirm.body")), h("p", { class: "content" }, m.title)], confirmLabel: t("mem.confirm.btn") });
        if (!ok) return;
        try { await api.confirmMemory(m.id, m.version); toast(t("mem.confirmed")); navigate("#/memories/" + encodeURIComponent(m.id)); memoryDetailView(root, id); } catch (e) { toast(errText(e), true); }
      } }, t("mem.confirm.btn")));
    if (has("memory", "write")) actions.append(h("button", { type: "button", onclick: () => memoryForm(root, m) }, t("common.edit")));
    if (has("memory", "delete")) actions.append(h("button", { class: "danger", type: "button", onclick: async () => {
      const ok = await confirmDialog({ title: t("mem.delete.title"), danger: true, confirmLabel: t("mem.delete.btn"),
        body: [h("p", {}, t("mem.delete.body")), h("p", { class: "notice bad small" }, t("honesty.softdelete")), h("p", { class: "content" }, m.title)] });
      if (!ok) return;
      try { await api.deleteMemory(m.id, m.version); toast(t("mem.deleted")); navigate("#/memories"); } catch (e) { toast(errText(e), true); }
    } }, t("mem.delete.btn")));
    body.append(
      h("div", { class: "row" }, confirmationBadge(m.confirmation_status), typeBadge(m.memory_type), sensBadge(m.sensitivity), levelBadge(m.governance_level), badge(m.category, "b-muted")),
      m.confirmation_status !== "HUMAN_CONFIRMED" ? h("p", { class: "notice small" }, t("conf.not_human_note")) : null,
      h("p", { class: "content" }, m.content),
      h("h2", {}, t("mem.provenance")),
      h("dl", { class: "kv" },
        h("dt", {}, t("mem.type")), h("dd", {}, t("mtype." + m.memory_type + ".help")),
        h("dt", {}, t("mem.source")), h("dd", {}, m.source),
        h("dt", {}, t("mem.confidence")), h("dd", {}, confidence(m.confidence)),
        h("dt", {}, t("mem.valid_from")), h("dd", {}, fmtDate(m.valid_from, getLang())),
        h("dt", {}, t("mem.valid_until")), h("dd", {}, fmtDate(m.valid_until, getLang())),
        h("dt", {}, t("mem.recorded_by")), h("dd", {}, (pv.recorded_by ?? m.created_by) + " (" + (pv.actor_type ?? "?") + ")"),
        h("dt", {}, t("mem.evidence")), h("dd", {}, Array.isArray(pv.evidence_refs) && pv.evidence_refs.length ? h("ul", {}, pv.evidence_refs.map((r) => h("li", {}, r))) : t("common.none")),
        h("dt", {}, t("mem.tags")), h("dd", {}, (m.tags || []).join(", ") || t("common.none")),
        h("dt", {}, t("mem.created")), h("dd", {}, fmtDate(m.created_at, getLang()) + " · " + m.created_by),
        h("dt", {}, t("mem.updated")), h("dd", {}, fmtDate(m.updated_at, getLang()) + " · " + m.updated_by),
        h("dt", {}, t("mem.version")), h("dd", {}, String(m.version))),
      h("details", {}, h("summary", {}, t("mem.provenance.raw")), h("pre", { class: "mono" }, JSON.stringify(pv, null, 2))),
      actions,
      h("h2", {}, t("pi.links")), linksPanel("memory", m.id), contradictionPanel(m.id),
      h("h2", {}, t("pi.workflow")), deriveBar("memory", m),
      h("h2", {}, t("mem.history")), verr ? errorBox(verr) : versionList(vers));
    mount(root, h("p", {}, h("a", { href: "#/memories" }, "← " + t("common.back"))), h("h1", {}, m.title), h("div", { class: "card" }, body));
  })();
}

export function versionList(vers, fields = ["title", "content", "category", "tags", "sensitivity", "memory_type", "confirmation_status", "status", "rationale"]) {
  if (!vers || !vers.length) return h("p", { class: "muted" }, t("common.empty"));
  return h("ol", {}, vers.map((v, i) => {
    const prev = i ? vers[i - 1] : null;
    const changed = fields.filter((k) => k in v && (!prev || JSON.stringify(prev[k]) !== JSON.stringify(v[k])));
    return h("li", { class: "item" },
      h("div", { class: "row" }, badge("v" + v.version, "b-muted"), badge(v.change_type || "?", "b-muted"),
        h("span", { class: "small muted" }, fmtDate(v.created_at || v.updated_at, getLang()) + " · " + (v.actor_id ?? v.updated_by ?? "?") + (v.actor_type ? " (" + v.actor_type + ")" : ""))),
      h("dl", { class: "kv small" }, changed.map((k) => [h("dt", {}, k), h("dd", { class: "content" }, typeof v[k] === "object" ? JSON.stringify(v[k]) : String(v[k]))])));
  }));
}

// Trash: the API has no "list deleted" endpoint (and 0.1.3 adds none). Deleted memories are derived from the
// audit log (memory.delete without a later memory.purge). Requires audit:read; purge is owner-only server-side.
export function trashView(root) {
  mount(root, h("h1", {}, t("nav.trash")), h("p", { class: "notice small" }, t("trash.note")), loading());
  (async () => {
    if (!has("audit", "read")) { mount(root, h("h1", {}, t("nav.trash")), h("p", { class: "notice" }, t("trash.needs_audit"))); return; }
    const deleted = new Map(); let cursor = 0, truncated = false;
    try {
      for (let i = 0; i < 100; i++) {
        const r = await api.audit(cursor, 100);
        for (const e of r.items) {
          if (e.resource_type !== "memory" || e.outcome !== "SUCCESS") continue;
          if (e.action === "memory.delete") deleted.set(e.resource_id, { id: e.resource_id, at: e.ts, by: e.actor_id, version: (typeof e.detail === "string" ? safe(e.detail) : e.detail)?.version });
          if (e.action === "memory.purge") deleted.delete(e.resource_id);
        }
        if (r.next_cursor == null) break; cursor = r.next_cursor; if (i === 99) truncated = true;
      }
    } catch (e) { mount(root, h("h1", {}, t("nav.trash")), errorBox(e)); return; }
    const rows = [...deleted.values()];
    const body = h("div", {});
    mount(root, h("h1", {}, t("nav.trash")), h("p", { class: "notice small" }, t("trash.note")), h("p", { class: "notice bad small" }, t("honesty.softdelete")),
      truncated ? h("p", { class: "error" }, t("trash.truncated")) : null, body);
    if (!rows.length) { body.append(h("p", { class: "muted" }, t("common.empty"))); return; }
    for (const r of rows) {
      const card = h("article", { class: "item" }, h("div", { class: "mono small" }, r.id), h("div", { class: "small muted" }, fmtDate(r.at, getLang()) + " · " + r.by));
      body.append(card);
      api.memoryVersions(r.id).then((vs) => {
        const last = vs[vs.length - 1]; const first = [...vs].reverse().find((v) => v.change_type !== "DELETE") || last;
        card.prepend(h("h3", {}, first?.title || r.id));
        if (!has("memory", "delete") || state.me.actor_id !== "owner") { card.append(h("p", { class: "muted small" }, t("trash.owner_only"))); return; }
        const ver = last?.version ?? r.version;
        card.append(h("button", { class: "danger", type: "button", onclick: async () => {
          const ok = await confirmDialog({ title: t("purge.title"), danger: true, confirmLabel: t("purge.btn"), typed: "PURGE:" + r.id,
            body: [h("p", {}, t("purge.body")), h("p", { class: "notice bad small" }, t("honesty.purge")), h("p", { class: "content" }, first?.title || r.id)] });
          if (!ok) return;
          try { await api.purgeMemory(r.id, ver, "PURGE:" + r.id); toast(t("purge.done")); trashView(root); } catch (e) { toast(errText(e), true); }
        } }, t("purge.btn")));
      }).catch((e) => card.append(h("p", { class: "error" }, errText(e))));
    }
  })();
}
function safe(s) { try { return JSON.parse(s); } catch { return null; } }
