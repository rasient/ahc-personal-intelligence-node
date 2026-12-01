import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t, getLang } from "../i18n.js";
import { state } from "../state.js";
import { has, navigate } from "../main.js";
import { fmtDate, isoToLocal, localToIso } from "../util.js";
import { badge, errorBox, loading, toast, errText, confirmDialog, confirmationBadge, sensBadge, field } from "../widgets.js";
import { linksPanel, relatedMemories } from "./links.js";

const NEXT = { TODO: ["IN_PROGRESS", "BLOCKED", "DONE", "CANCELLED"], IN_PROGRESS: ["TODO", "BLOCKED", "DONE", "CANCELLED"], BLOCKED: ["TODO", "IN_PROGRESS", "CANCELLED"], DONE: ["TODO"], CANCELLED: ["TODO"] };
const STATUSES = Object.keys(NEXT);

export function statusB(s) { return badge(t("tstatus." + s), s === "DONE" ? "b-human" : s === "BLOCKED" ? "b-bad" : s === "IN_PROGRESS" ? "b-warn" : "b-muted"); }
export function prioB(p) { return badge(t("prio." + p), p === 1 ? "b-bad" : p === 2 ? "b-warn" : "b-muted"); }
function overdue(task) { return task.due_at && !["DONE", "CANCELLED"].includes(task.status) && new Date(task.due_at) < new Date(); }
function dueText(task) { return task.due_at ? fmtDate(task.due_at, getLang()) : t("common.none"); }

export function taskCard(task, extra) {
  return h("article", { class: "item " + (task.confirmation_status === "HUMAN_CONFIRMED" ? "human" : "ai") },
    h("h3", {}, h("a", { href: "#/tasks/" + encodeURIComponent(task.id) }, task.title)),
    h("div", { class: "row" }, statusB(task.status), prioB(task.priority), confirmationBadge(task.confirmation_status), sensBadge(task.sensitivity),
      overdue(task) ? badge(t("pi.overdue"), "b-bad") : null),
    h("p", { class: "small muted" }, t("pi.due") + ": " + dueText(task)), extra || null);
}

export function tasksView(root, arg) {
  if (arg === "new") return taskForm(root, null);
  if (arg) return taskDetail(root, arg);
  const list = h("div", { "aria-live": "polite" });
  const sel = h("select", { id: "tstat", "aria-label": t("pi.filter.status"), onchange: () => load() },
    h("option", { value: "open" }, t("pi.filter.open")), h("option", { value: "" }, t("dec.all")),
    h("option", { value: "proposed" }, t("pi.filter.proposed")), STATUSES.map((s) => h("option", { value: s }, t("tstatus." + s))));
  async function load() {
    mount(list, loading());
    try {
      const q = sel.value === "open" ? { open_only: "true" } : sel.value === "proposed" ? { confirmation: "AI_PROPOSED" } : sel.value ? { status: sel.value } : {};
      const items = (await api.listTasks(q)).items;
      mount(list, items.length ? items.map((x) => taskCard(x)) : h("p", { class: "muted" }, t("common.empty")));
    } catch (e) { mount(list, errorBox(e)); }
  }
  mount(root, h("div", { class: "row" }, h("h1", {}, t("nav.tasks")),
    has("task", "write") ? h("a", { class: "btn primary", href: "#/tasks/new" }, t("pi.task.new")) : null,
    h("a", { class: "btn", href: "#/projects" }, t("nav.projects"))),
    h("p", { class: "muted" }, t("pi.tasks.intro")), h("div", { class: "row" }, h("label", { for: "tstat" }, t("pi.filter.status")), sel), list);
  load();
}

async function projectOptions(selected) {
  let items = [];
  try { items = (await api.listProjects("ACTIVE")).items; } catch { /* no access: only "no project" */ }
  return [h("option", { value: "" }, t("pi.project.none")), items.map((p) => h("option", { value: p.id, selected: p.id === selected }, p.title))];
}

function taskForm(root, task) {
  const editing = !!task;
  const f = {
    title: h("input", { type: "text", id: "t-title", maxlength: 200, required: true, value: task?.title || "" }),
    desc: h("textarea", { id: "t-desc" }, task?.description || ""),
    prio: h("select", { id: "t-prio" }, [1, 2, 3, 4].map((p) => h("option", { value: p, selected: p === (task?.priority ?? 3) }, t("prio." + p)))),
    due: h("input", { type: "datetime-local", id: "t-due", value: isoToLocal(task?.due_at) }),
    proj: h("select", { id: "t-proj" }, h("option", { value: "" }, t("common.loading"))),
    sens: h("select", { id: "t-sens" }, [0, 1, 2, 3].map((n) => h("option", { value: n, selected: n === (task?.sensitivity ?? 1) }, t("sens." + n)))),
  };
  projectOptions(task?.project_id).then((o) => mount(f.proj, o));
  const err = h("p", { class: "error", role: "alert" });
  const form = h("form", { class: "stack", novalidate: true, onsubmit: async (e) => {
    e.preventDefault(); err.textContent = "";
    const body = { title: f.title.value.trim(), description: f.desc.value, priority: Number(f.prio.value), due_at: localToIso(f.due.value), sensitivity: Number(f.sens.value) };
    if (f.proj.value || editing) body.project_id = f.proj.value || null;
    if (!body.title) { err.textContent = t("err.validation_error"); return; }
    try { const r = editing ? await api.updateTask(task.id, { ...body, expected_version: task.version }) : await api.createTask(body); toast(t("common.saved")); navigate("#/tasks/" + encodeURIComponent(r.id)); }
    catch (ex) { err.textContent = errText(ex); }
  } }, field(t("dec.title"), f.title, null, "t-title"), field(t("pi.description"), f.desc, null, "t-desc"),
    h("div", { class: "grid" }, field(t("pi.priority"), f.prio, null, "t-prio"), field(t("pi.due"), f.due, null, "t-due"), field(t("pi.project"), f.proj, null, "t-proj"), field(t("mem.sensitivity"), f.sens, null, "t-sens")),
    err, h("div", { class: "row" }, h("button", { class: "primary", type: "submit" }, t("common.save")), h("a", { class: "btn", href: "#/tasks" }, t("common.cancel"))));
  mount(root, h("h1", {}, editing ? t("pi.task.edit") : t("pi.task.new")), form);
  f.title.focus();
}

function taskDetail(root, id) {
  mount(root, h("h1", {}, t("nav.tasks")), loading());
  (async () => {
    let task, hist = null, herr = null;
    try { task = await api.getTask(id); } catch (e) { mount(root, h("h1", {}, t("nav.tasks")), errorBox(e), h("a", { href: "#/tasks" }, t("common.back"))); return; }
    try { hist = await api.taskHistory(id); } catch (e) { herr = e; }
    const human = state.me.actor_type === "HUMAN";
    const reload = () => taskDetail(root, id);
    const acts = h("div", { class: "row" });
    if (task.confirmation_status === "AI_PROPOSED" && human && has("task", "confirm")) {
      for (const accept of [true, false]) acts.append(h("button", { class: accept ? "primary" : "danger", type: "button", onclick: async () => {
        const ok = await confirmDialog({ title: t(accept ? "pi.task.accept.title" : "pi.task.reject.title"), body: [h("p", {}, task.title), h("p", { class: "small muted" }, t("pi.task.ai_note"))], confirmLabel: t(accept ? "pi.task.accept" : "pi.task.reject"), danger: !accept });
        if (!ok) return;
        try { await api.confirmTask(task.id, { expected_version: task.version, accept }); toast(t("common.saved")); reload(); } catch (e) { toast(errText(e), true); }
      } }, t(accept ? "pi.task.accept" : "pi.task.reject")));
    } else if (has("task", "write")) {
      for (const to of NEXT[task.status]) acts.append(h("button", { class: to === "DONE" ? "primary" : "", type: "button", disabled: task.confirmation_status !== "HUMAN_CONFIRMED" && !["TODO", "CANCELLED"].includes(to),
        onclick: async () => { try { await api.transitionTask(task.id, { expected_version: task.version, to_status: to }); toast(t("common.saved")); reload(); } catch (e) { toast(errText(e), true); } } }, t("tstatus." + to)));
    }
    if (has("task", "write")) acts.append(h("button", { type: "button", onclick: () => taskForm(root, task) }, t("common.edit")));
    // dependencies
    const depBox = h("div", { class: "stack" });
    const depNames = {};
    try { (await api.listTasks()).items.forEach((x) => { depNames[x.id] = x; }); } catch { /* names optional */ }
    const depRows = task.depends_on.map((d) => h("li", {}, h("a", { href: "#/tasks/" + encodeURIComponent(d) }, depNames[d]?.title || d), " ", task.blocked_by.includes(d) ? badge(t("pi.dep.open"), "b-warn") : badge(t("tstatus.DONE"), "b-human"), " ",
      human && has("task", "write") ? h("button", { type: "button", onclick: async () => { try { await api.removeDependency(task.id, d); reload(); } catch (e) { toast(errText(e), true); } } }, t("pi.link.revoke")) : null));
    const depSel = h("select", { "aria-label": t("pi.dep.add") }, h("option", { value: "" }, t("pi.link.pick")),
      Object.values(depNames).filter((x) => x.id !== task.id && !task.depends_on.includes(x.id) && !["DONE", "CANCELLED"].includes(x.status)).map((x) => h("option", { value: x.id }, x.title.slice(0, 80))));
    mount(depBox, h("ul", {}, depRows.length ? depRows : [h("li", { class: "muted" }, t("pi.link.none"))]),
      has("task", "write") ? h("form", { class: "row", onsubmit: async (e) => { e.preventDefault(); if (!depSel.value) return; try { await api.addDependency(task.id, depSel.value); reload(); } catch (er) { toast(errText(er), true); } } }, depSel, h("button", { type: "submit" }, t("pi.dep.add"))) : null);
    mount(root, h("p", {}, h("a", { href: "#/tasks" }, "← " + t("common.back"))), h("h1", {}, task.title),
      h("div", { class: "card stack" }, h("div", { class: "row" }, statusB(task.status), prioB(task.priority), confirmationBadge(task.confirmation_status), sensBadge(task.sensitivity), overdue(task) ? badge(t("pi.overdue"), "b-bad") : null,
        task.origin === "AI_SUGGESTED" ? badge(t("pi.ai_suggested") + (task.ai_source ? " · " + task.ai_source : ""), "b-ai") : null),
        task.confirmation_status === "AI_PROPOSED" ? h("p", { class: "notice small" }, t("pi.task.ai_note")) : null,
        h("p", { class: "content" }, task.description || t("common.none")),
        h("dl", { class: "kv" }, h("dt", {}, t("pi.due")), h("dd", {}, dueText(task)),
          h("dt", {}, t("pi.project")), h("dd", {}, task.project_id ? h("a", { href: "#/projects/" + encodeURIComponent(task.project_id) }, task.project_id) : t("common.none")),
          h("dt", {}, t("dec.created")), h("dd", {}, fmtDate(task.created_at, getLang()) + " · " + task.created_by),
          h("dt", {}, t("mem.version")), h("dd", {}, String(task.version))), acts),
      h("h2", {}, t("pi.dependencies")), depBox,
      h("h2", {}, t("pi.links")), linksPanel("task", task.id),
      h("h2", {}, t("pi.related")), relatedMemories("task", task.id, task.title, { relation: "source", onChange: reload }),
      h("h2", {}, t("pi.history")), herr ? errorBox(herr) : h("ol", { class: "history" }, (hist || []).map((e) => h("li", {},
        h("strong", {}, t("tevent." + e.event)), e.from_status || e.to_status ? " " + (e.from_status ? t("tstatus." + e.from_status) + " → " : "") + (e.to_status ? t("tstatus." + e.to_status) : "") : "",
        " · v" + e.version + " · " + fmtDate(e.created_at, getLang()) + " · " + e.actor_id + " (" + e.actor_type + ")", e.note ? h("div", { class: "small muted" }, e.note) : null))));
  })();
}

const PSTAT = ["ACTIVE", "ON_HOLD", "DONE", "ARCHIVED"];
export function projectsView(root, arg) {
  if (arg === "new") return projectForm(root, null);
  if (arg) return projectDetail(root, arg);
  const list = h("div", { "aria-live": "polite" });
  mount(root, h("div", { class: "row" }, h("h1", {}, t("nav.projects")), has("task", "write") ? h("a", { class: "btn primary", href: "#/projects/new" }, t("pi.project.new")) : null), list);
  (async () => {
    mount(list, loading());
    try {
      const items = (await api.listProjects()).items;
      mount(list, items.length ? items.map((p) => h("article", { class: "item" }, h("h3", {}, h("a", { href: "#/projects/" + encodeURIComponent(p.id) }, p.title)),
        h("div", { class: "row" }, badge(t("pstatus." + p.status), p.status === "ACTIVE" ? "b-human" : "b-muted"), sensBadge(p.sensitivity), badge(t("pi.open_tasks", { n: p.open_tasks }), "b-muted")),
        h("p", { class: "small muted" }, t("pi.due") + ": " + (p.due_at ? fmtDate(p.due_at, getLang()) : t("common.none"))))) : h("p", { class: "muted" }, t("common.empty")));
    } catch (e) { mount(list, errorBox(e)); }
  })();
}

function projectForm(root, p) {
  const f = { title: h("input", { type: "text", id: "p-title", maxlength: 200, required: true, value: p?.title || "" }), desc: h("textarea", { id: "p-desc" }, p?.description || ""),
    due: h("input", { type: "datetime-local", id: "p-due", value: isoToLocal(p?.due_at) }),
    status: h("select", { id: "p-status" }, PSTAT.map((s) => h("option", { value: s, selected: s === (p?.status || "ACTIVE") }, t("pstatus." + s)))),
    sens: h("select", { id: "p-sens" }, [0, 1, 2, 3].map((n) => h("option", { value: n, selected: n === (p?.sensitivity ?? 1) }, t("sens." + n)))) };
  const err = h("p", { class: "error", role: "alert" });
  const form = h("form", { class: "stack", novalidate: true, onsubmit: async (e) => {
    e.preventDefault(); err.textContent = "";
    const body = { title: f.title.value.trim(), description: f.desc.value, due_at: localToIso(f.due.value), sensitivity: Number(f.sens.value) };
    if (!body.title) { err.textContent = t("err.validation_error"); return; }
    try { const r = p ? await api.updateProject(p.id, { ...body, status: f.status.value, expected_version: p.version }) : await api.createProject(body); toast(t("common.saved")); navigate("#/projects/" + encodeURIComponent(r.id)); }
    catch (ex) { err.textContent = errText(ex); }
  } }, field(t("dec.title"), f.title, null, "p-title"), field(t("pi.description"), f.desc, null, "p-desc"),
    h("div", { class: "grid" }, field(t("pi.due"), f.due, null, "p-due"), p ? field(t("pi.status"), f.status, null, "p-status") : null, field(t("mem.sensitivity"), f.sens, null, "p-sens")),
    err, h("div", { class: "row" }, h("button", { class: "primary", type: "submit" }, t("common.save")), h("a", { class: "btn", href: "#/projects" }, t("common.cancel"))));
  mount(root, h("h1", {}, p ? t("pi.project.edit") : t("pi.project.new")), form);
  f.title.focus();
}

function projectDetail(root, id) {
  mount(root, h("h1", {}, t("nav.projects")), loading());
  (async () => {
    let p, tasks = [];
    try { p = await api.getProject(id); } catch (e) { mount(root, h("h1", {}, t("nav.projects")), errorBox(e), h("a", { href: "#/projects" }, t("common.back"))); return; }
    try { tasks = (await api.listTasks({ project_id: id })).items; } catch { /* none */ }
    mount(root, h("p", {}, h("a", { href: "#/projects" }, "← " + t("common.back"))), h("h1", {}, p.title),
      h("div", { class: "card stack" }, h("div", { class: "row" }, badge(t("pstatus." + p.status), "b-muted"), sensBadge(p.sensitivity)),
        h("p", { class: "content" }, p.description || t("common.none")),
        h("p", { class: "small muted" }, t("pi.due") + ": " + (p.due_at ? fmtDate(p.due_at, getLang()) : t("common.none")) + " · " + STATUSES.map((s) => t("tstatus." + s) + " " + (p.task_counts[s] || 0)).join(" · ")),
        has("task", "write") ? h("div", { class: "row" }, h("button", { type: "button", onclick: () => projectForm(root, p) }, t("common.edit")), p.status === "ACTIVE" ? h("a", { class: "btn", href: "#/tasks/new" }, t("pi.task.new")) : null) : null),
      h("h2", {}, t("nav.tasks")), tasks.length ? tasks.map((x) => taskCard(x)) : h("p", { class: "muted" }, t("common.empty")),
      h("h2", {}, t("pi.links")), linksPanel("project", p.id));
  })();
}
