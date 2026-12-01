import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t, getLang } from "../i18n.js";
import { state } from "../state.js";
import { has } from "../main.js";
import { fmtDate } from "../util.js";
import { badge, errorBox, loading, levelBadge } from "../widgets.js";
import { prioB, statusB } from "./tasks.js";

const link = (href, text) => h("a", { href }, text);
const none = () => h("p", { class: "muted small" }, t("common.empty"));
function section(id, title, body, href) {
  return h("section", { class: "card stack dash-card", "aria-labelledby": "ds-" + id },
    h("h2", { id: "ds-" + id }, title), body, href ? h("a", { href }, t("common.open")) : null);
}
const noAccess = () => h("p", { class: "muted small" }, t("dash.noaccess"));
const list = (items, render) => (items.length ? h("ul", { class: "plain" }, items.map((x) => h("li", {}, render(x)))) : none());

export function dashboardView(root) {
  mount(root, h("h1", {}, t("nav.dashboard")), loading());
  (async () => {
    let d, health = null;
    try { health = await api.health(); } catch { /* shown as unreachable */ }
    try { d = await api.dashboard(); } catch (e) { mount(root, h("h1", {}, t("nav.dashboard")), errorBox(e)); return; }
    const mem = d.memory.available ? section("mem", t("pi.dash.memory"), h("div", { class: "stack" },
      h("p", {}, t("pi.dash.memory.counts", { c: d.memory.counts.HUMAN_CONFIRMED || 0, p: (d.memory.counts.AI_PROPOSED || 0) + (d.memory.counts.AI_MODIFIED || 0) })),
      list(d.memory.recent, (m) => link("#/memories/" + encodeURIComponent(m.id), m.title))), "#/memories") : section("mem", t("pi.dash.memory"), noAccess());
    const tasks = d.tasks.available ? section("tasks", t("pi.dash.tasks"), h("div", { class: "stack" },
      d.tasks.overdue ? h("p", {}, badge(t("pi.overdue") + ": " + d.tasks.overdue, "b-bad")) : null,
      list(d.tasks.active, (x) => [link("#/tasks/" + encodeURIComponent(x.id), x.title), " ", statusB(x.status), " ", prioB(x.priority)]),
      h("h3", {}, t("nav.projects")), list(d.projects.active, (p) => [link("#/projects/" + encodeURIComponent(p.id), p.title), " ", badge(t("pi.open_tasks", { n: p.open_tasks }), "b-muted")])), "#/tasks") : section("tasks", t("pi.dash.tasks"), noAccess());
    const dec = d.decisions.available ? section("dec", t("pi.dash.decisions"), h("div", { class: "stack" },
      list(d.decisions.pending, (x) => [link("#/decisions/" + encodeURIComponent(x.id), x.title), " ", x.requires_human ? badge(t("pi.human_needed"), "b-warn") : badge(t("pi.l1_ok"), "b-muted")]),
      d.decisions.review_due.length ? h("h3", {}, t("pi.dash.review_due")) : null,
      d.decisions.review_due.length ? list(d.decisions.review_due, (x) => [link("#/decisions/" + encodeURIComponent(x.id), x.title), " · ", fmtDate(x.review_due_at, getLang())]) : null), "#/decisions") : section("dec", t("pi.dash.decisions"), noAccess());
    const s = d.ai_suggestions;
    const sug = s.available ? section("sug", t("pi.dash.suggestions"), h("div", { class: "stack" },
      h("h3", {}, t("nav.tasks")), list(s.tasks, (x) => [link("#/tasks/" + encodeURIComponent(x.id), x.title), " ", badge(x.ai_source || "AI", "b-ai")]),
      h("h3", {}, t("nav.memories")), list(s.memories, (x) => link("#/memories/" + encodeURIComponent(x.id), x.title)),
      s.recent_runs.length ? h("h3", {}, t("pi.dash.runs")) : null,
      s.recent_runs.length ? list(s.recent_runs, (r) => [r.purpose + " · " + fmtDate(r.created_at, getLang()), " ", r.divergence ? badge(t("pi.divergent.short"), "b-warn") : null]) : null), "#/review") : section("sug", t("pi.dash.suggestions"), noAccess());
    const r = d.review;
    const rev = r.available ? section("rev", t("pi.dash.review", { n: r.count }), h("div", { class: "stack" },
      s.reviews.length ? list(s.reviews, (x) => [link("#/decisions/" + encodeURIComponent(x.decision_id), t("pi.review.of")), " ", badge(t("verdict." + x.verdict), "b-muted"), " ", x.role || ""]) : null,
      r.contradictions.length ? h("h3", {}, t("pi.contradictions")) : null,
      r.contradictions.length ? list(r.contradictions, (c) => [link("#/memories/" + encodeURIComponent(c.a.id), c.a.title), " ⇄ ", link("#/memories/" + encodeURIComponent(c.b.id), c.b.title), " ", c.reasons.map((x) => badge(t("creason." + x), "b-warn"))]) : null,
      r.count === 0 ? none() : null), "#/review") : section("rev", t("pi.dash.review", { n: 0 }), noAccess());
    const dl = d.deadlines.available ? section("dl", t("pi.dash.deadlines"), list(d.deadlines.items, (x) => [badge(t("kind." + x.kind), "b-muted"), " ", link((x.kind === "task" ? "#/tasks/" : "#/projects/") + encodeURIComponent(x.id), x.title), " · ", fmtDate(x.due_at, getLang()), " ", x.overdue ? badge(t("pi.overdue"), "b-bad") : null])) : section("dl", t("pi.dash.deadlines"), noAccess());
    const dv = d.devices.available ? section("dev", t("pi.dash.devices"), h("div", { class: "stack" },
      h("p", {}, t(d.devices.identity_created ? "pi.dev.identity" : "pi.dev.noidentity"), " · ", t("pi.dev.peers", { a: d.devices.active_peers, n: d.devices.peers }), " · ", t("pi.dev.inbox", { n: d.devices.pending_inbox })),
      h("p", { class: "small muted" }, t("pi.dev.scope"))), "#/devices") : section("dev", t("pi.dash.devices"), noAccess());
    const ap = d.ai_providers.available ? section("ai", t("pi.dash.providers"), h("div", { class: "stack" },
      list(d.ai_providers.local, (p) => [h("strong", {}, p.name), " ", h("span", { class: "mono small" }, p.endpoint), " ", badge(t("pi.local"), "b-human")]),
      h("p", { class: "small" }, t("pi.ai.external", { v: d.ai_providers.external_enabled ? t("common.yes") : t("common.no") }), " · ", t("pi.ai.budget", { u: d.ai_providers.runs_today, b: d.ai_providers.runs_budget })),
      h("p", { class: "small muted" }, t("pi.ai.note"))), "#/chat") : section("ai", t("pi.dash.providers"), noAccess());
    const sc = d.security;
    const sec = sc.available ? section("sec", t("pi.dash.security"), h("div", { class: "stack" },
      h("p", {}, sc.audit_ok ? badge("✔ " + t("dash.audit.ok", { n: sc.audit_entries }), "b-human") : badge(t("dash.audit.bad"), "b-bad")),
      h("p", { class: "small" }, t("pi.sec.remote"), " · ", t("pi.sec.ai_actors", { n: sc.ai_actors }), " · ", t("pi.sec.pending_l3", { n: sc.pending_human_decisions ?? 0 })),
      h("p", { class: "small" }, ["AUTONOMOUS", "DELEGATED_DOCUMENTED", "HUMAN_APPROVAL_REQUIRED"].map((l) => [levelBadge(l), " "]))), "#/audit") : section("sec", t("pi.dash.security"), noAccess());
    const quick = h("div", { class: "row" },
      has("task", "write") ? h("a", { class: "btn primary", href: "#/tasks/new" }, t("pi.task.new")) : null,
      has("decision", "write") ? h("a", { class: "btn", href: "#/decisions/new" }, t("dec.new")) : null,
      has("memory", "write") ? h("a", { class: "btn", href: "#/memories/new" }, t("mem.new")) : null,
      state.me.actor_id === "owner" && state.me.actor_type === "HUMAN" ? h("a", { class: "btn", href: "#/chat" }, t("nav.chat")) : null);
    mount(root, h("h1", {}, t("nav.dashboard")),
      h("div", { class: "notice" }, h("strong", {}, t("banner.preview.short")), " – ", t("banner.preview")),
      h("p", { class: "small muted" }, t("dash.api") + ": " + (health ? t("dash.ok", { v: health.version }) : t("dash.unreachable")) + " · " + state.me.name + " (" + state.me.actor_type + ")"),
      quick, h("div", { class: "grid wide", id: "dash-grid" }, tasks, dl, dec, rev, sug, mem, dv, ap, sec));
  })();
}
