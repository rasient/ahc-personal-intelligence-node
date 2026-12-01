import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t, getLang } from "../i18n.js";
import { state } from "../state.js";
import { has, navigate } from "../main.js";
import { fmtDate } from "../util.js";
import { errorBox, loading, toast, errText, confirmDialog, statusBadge, levelBadge, classBadge, sensBadge, field } from "../widgets.js";
import { versionList } from "./memories.js";
import { intelPanel } from "./intel.js";

const STATUSES = ["PROPOSED", "APPROVED", "REJECTED", "WITHDRAWN", "REVOKED"];
const NEXT = { PROPOSED: ["APPROVED", "REJECTED", "WITHDRAWN"], APPROVED: ["REVOKED"], REJECTED: [], WITHDRAWN: [], REVOKED: [] };

export function decisionsView(root, arg) {
  if (arg === "new") return decisionForm(root, null);
  if (arg) return decisionDetail(root, arg);
  const list = h("div", { "aria-live": "polite" });
  const sel = h("select", { id: "dstat", "aria-label": t("dec.filter"), onchange: () => load() },
    h("option", { value: "" }, t("dec.all")), STATUSES.map((s) => h("option", { value: s }, t("dstatus." + s))));
  async function load() {
    mount(list, loading());
    try {
      let cursor = 0, items = [];
      for (let i = 0; i < 20; i++) { const r = await api.listDecisions(cursor, sel.value || undefined, 100); items = items.concat(r.items); if (r.next_cursor == null) break; cursor = r.next_cursor; }
      mount(list, items.length ? items.map((d) => h("article", { class: "item" },
        h("h3", {}, h("a", { href: "#/decisions/" + encodeURIComponent(d.id) }, d.title)),
        h("div", { class: "row" }, statusBadge(d.status), classBadge(d.decision_class), levelBadge(d.governance_level), sensBadge(d.sensitivity)),
        h("p", { class: "small muted" }, d.category + " · " + fmtDate(d.updated_at, getLang())))) : h("p", { class: "muted" }, t("common.empty")));
    } catch (e) { mount(list, errorBox(e)); }
  }
  mount(root, h("div", { class: "row" }, h("h1", {}, t("nav.decisions")), has("decision", "write") ? h("a", { class: "btn primary", href: "#/decisions/new" }, t("dec.new")) : null),
    h("p", { class: "muted" }, t("dec.intro")), h("div", { class: "row" }, h("label", { for: "dstat" }, t("dec.filter")), sel), list);
  load();
}

function decisionForm(root, d) {
  const editing = !!d;
  const f = {
    title: h("input", { type: "text", id: "d-title", maxlength: 200, required: true, value: d?.title || "" }),
    rationale: h("textarea", { id: "d-rat" }, d?.rationale || ""),
    category: h("input", { type: "text", id: "d-cat", maxlength: 64, required: true, value: d?.category || "" }),
    sens: h("select", { id: "d-sens" }, [0, 1, 2, 3].map((n) => h("option", { value: n, selected: n === (d?.sensitivity ?? 1) }, t("sens." + n)))),
    cls: h("select", { id: "d-cls" }, h("option", { value: "" }, t("dec.class.auto")),
      ["AUTONOMOUS_ALLOWED", "HUMAN_REQUIRED", "CONSTITUTIONAL"].map((c) => h("option", { value: c }, t("class." + c)))),
  };
  const err = h("p", { class: "error", role: "alert" });
  const form = h("form", { class: "stack", novalidate: true, onsubmit: async (e) => {
    e.preventDefault(); err.textContent = "";
    const body = { title: f.title.value.trim(), rationale: f.rationale.value.trim(), category: f.category.value.trim(), sensitivity: Number(f.sens.value) };
    if (f.cls.value) body.requested_class = f.cls.value;
    if (!body.title || !body.rationale || !body.category) { err.textContent = t("err.validation_error"); return; }
    try { const r = editing ? await api.updateDecision(d.id, { ...body, expected_version: d.version }) : await api.createDecision(body); toast(t("common.saved")); navigate("#/decisions/" + encodeURIComponent(r.id)); }
    catch (ex) { err.textContent = errText(ex); }
  } }, field(t("dec.title"), f.title, null, "d-title"), field(t("dec.rationale"), f.rationale, null, "d-rat"),
    h("div", { class: "grid" }, field(t("mem.category"), f.category, t("dec.category.help"), "d-cat"), field(t("mem.sensitivity"), f.sens, null, "d-sens"), field(t("dec.class"), f.cls, t("dec.class.help"), "d-cls")),
    err, h("div", { class: "row" }, h("button", { class: "primary", type: "submit" }, t("common.save")), h("a", { class: "btn", href: "#/decisions" }, t("common.cancel"))));
  mount(root, h("h1", {}, editing ? t("dec.edit") : t("dec.new")), form);
  f.title.focus();
}

function decisionDetail(root, id) {
  mount(root, h("h1", {}, t("nav.decisions")), loading());
  (async () => {
    let d, vers = null, verr = null;
    try { d = await api.getDecision(id); } catch (e) { mount(root, h("h1", {}, t("nav.decisions")), errorBox(e), h("a", { href: "#/decisions" }, t("common.back"))); return; }
    try { vers = await api.decisionVersions(id); } catch (e) { verr = e; }
    const acts = h("div", { class: "row" });
    if (has("decision", "approve")) for (const to of NEXT[d.status] || []) {
      acts.append(h("button", { class: to === "APPROVED" ? "primary" : "", type: "button", onclick: async () => {
        const noteIn = h("input", { type: "text", id: "tr-note", maxlength: 1000 });
        const ok = await confirmDialog({ title: t("dec.transition.title", { to: t("dstatus." + to) }), danger: to === "REVOKED" || to === "REJECTED", confirmLabel: t("dstatus." + to),
          body: [h("p", {}, d.title), d.governance_level === "HUMAN_APPROVAL_REQUIRED" ? h("p", { class: "notice small" }, t("dec.l3.note")) : null,
            state.me.actor_type === "AI" ? null : h("p", { class: "small muted" }, t("dec.human_decision")),
            h("div", {}, h("label", { for: "tr-note" }, t("dec.note")), noteIn)] });
        if (!ok) return;
        try { await api.transitionDecision(d.id, { expected_version: d.version, to_status: to, note: noteIn.value.trim() || null }); toast(t("common.saved")); decisionDetail(root, id); }
        catch (e) { toast(errText(e), true); }
      } }, t("dstatus." + to)));
    }
    if (has("decision", "write") && d.status === "PROPOSED") acts.append(h("button", { type: "button", onclick: () => decisionForm(root, d) }, t("common.edit")));
    mount(root, h("p", {}, h("a", { href: "#/decisions" }, "← " + t("common.back"))), h("h1", {}, d.title),
      h("div", { class: "card stack" }, h("div", { class: "row" }, statusBadge(d.status), classBadge(d.decision_class), levelBadge(d.governance_level), sensBadge(d.sensitivity)),
        d.constitutional ? h("p", { class: "notice bad small" }, t("dec.constitutional")) : null,
        h("p", { class: "content" }, d.rationale),
        h("dl", { class: "kv" }, h("dt", {}, t("mem.category")), h("dd", {}, d.category),
          h("dt", {}, t("dec.created")), h("dd", {}, fmtDate(d.created_at, getLang()) + " · " + d.created_by),
          h("dt", {}, t("dec.decided")), h("dd", {}, d.decided_at ? fmtDate(d.decided_at, getLang()) + " · " + d.decided_by : t("common.none")),
          h("dt", {}, t("dec.note")), h("dd", {}, d.decision_note || t("common.none")),
          h("dt", {}, t("mem.version")), h("dd", {}, String(d.version))),
        acts),
      h("h2", {}, t("pi.intel")), intelPanel(d),
      h("h2", {}, t("mem.history")), verr ? errorBox(verr) : versionList(vers));
  })();
}
