import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t, getLang } from "../i18n.js";
import { state } from "../state.js";
import { has } from "../main.js";
import { fmtDate } from "../util.js";
import { errorBox, loading, toast, errText, confirmDialog, statusBadge, levelBadge, classBadge } from "../widgets.js";
import { memoryCard } from "./memories.js";
import { taskCard } from "./tasks.js";
import { contradictionList } from "./contra.js";

// Human approval queue: AI-proposed / AI-modified memories and PROPOSED decisions.
// "Confirm" is offered to HUMAN actors only; the backend independently refuses AI actors (AI_FORBIDDEN memory:confirm).
export function reviewView(root) {
  mount(root, h("h1", {}, t("nav.review")), loading());
  (async () => {
    const human = state.me.actor_type === "HUMAN";
    let mems = [], decs = [], tasks = [], err = null, more = false;
    try {
      if (has("memory", "read")) {
        let cursor = 0;
        for (let i = 0; i < 20; i++) { const r = await api.listMemories(cursor, 100); mems = mems.concat(r.items.filter((m) => m.confirmation_status !== "HUMAN_CONFIRMED")); if (r.next_cursor == null) break; cursor = r.next_cursor; if (i === 19) more = true; }
      }
      if (has("decision", "read")) { const r = await api.listDecisions(0, "PROPOSED", 100); decs = r.items; }
      if (has("task", "read")) { tasks = (await api.listTasks({ confirmation: "AI_PROPOSED" })).items.filter((x) => x.status !== "CANCELLED"); }
    } catch (e) { err = e; }
    const memList = h("div", {});
    mems.forEach((m) => {
      const acts = [];
      if (human && has("memory", "confirm")) acts.push(h("button", { class: "primary", type: "button", onclick: async () => {
        const ok = await confirmDialog({ title: t("mem.confirm.title"), body: [h("p", {}, t("mem.confirm.body")), h("p", { class: "content" }, m.title)], confirmLabel: t("mem.confirm.btn") });
        if (!ok) return;
        try { await api.confirmMemory(m.id, m.version); toast(t("mem.confirmed")); reviewView(root); } catch (e) { toast(errText(e), true); }
      } }, t("mem.confirm.btn")));
      acts.push(h("a", { class: "btn", href: "#/memories/" + encodeURIComponent(m.id) }, t("common.open")));
      memList.append(memoryCard(m, acts));
    });
    const decList = h("div", {});
    decs.forEach((d) => decList.append(h("article", { class: "item" }, h("h3", {}, h("a", { href: "#/decisions/" + encodeURIComponent(d.id) }, d.title)),
      h("div", { class: "row" }, statusBadge(d.status), classBadge(d.decision_class), levelBadge(d.governance_level)),
      h("p", { class: "small muted" }, fmtDate(d.created_at, getLang()) + " · " + d.created_by))));
    mount(root, h("h1", {}, t("nav.review")), h("p", { class: "muted" }, t("review.intro")),
      !human ? h("p", { class: "notice" }, t("review.ai_cannot")) : null, err ? errorBox(err) : null,
      h("h2", {}, t("review.memories", { n: mems.length })), more ? h("p", { class: "notice small" }, t("review.truncated")) : null,
      mems.length ? memList : h("p", { class: "muted" }, t("review.none")),
      h("h2", {}, t("review.decisions", { n: decs.length })), decs.length ? decList : h("p", { class: "muted" }, t("review.none")),
      has("task", "read") ? [h("h2", {}, t("pi.review.tasks", { n: tasks.length })), tasks.length ? tasks.map((x) => taskCard(x)) : h("p", { class: "muted" }, t("review.none"))] : null,
      has("memory", "read") ? [h("h2", {}, t("pi.contradictions")), contradictionList()] : null);
  })();
}
