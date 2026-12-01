import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t, getLang } from "../i18n.js";
import { state } from "../state.js";
import { has } from "../main.js";
import { fmtDate, localToIso } from "../util.js";
import { badge, errorBox, loading, toast, errText } from "../widgets.js";
import { linksPanel, relatedMemories, deriveBar } from "./links.js";

const VERDICT_CLS = { AGREE: "b-human", CONCERNS: "b-warn", DISAGREE: "b-bad", UNSPECIFIED: "b-muted" };
const vb = (v) => badge(t("verdict." + v), VERDICT_CLS[v] || "b-muted");

// Decision intelligence panel (alternatives, evidence, independent reviews, follow-up, local AI review).
export function intelPanel(d) {
  const box = h("div", { class: "stack" });
  const human = state.me.actor_type === "HUMAN";
  const owner = state.me.actor_id === "owner" && human;
  async function load() {
    mount(box, loading());
    let info;
    try { info = await api.intelligence(d.id); } catch (e) { mount(box, errorBox(e)); return; }
    const canWrite = has("decision", "write");
    const editable = d.status === "PROPOSED" && canWrite;
    const warn = info.readiness.warnings;
    const opts = info.alternatives.length ? h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, t("dec.title")), h("th", {}, t("pi.pros")), h("th", {}, t("pi.cons")))),
      h("tbody", {}, info.alternatives.map((o) => h("tr", {}, h("td", {}, o.title), h("td", { class: "content" }, o.pros), h("td", { class: "content" }, o.cons))))))
      : h("p", { class: "muted" }, t("pi.link.none"));
    const optForm = () => {
      const f = { title: h("input", { type: "text", maxlength: 200, required: true, "aria-label": t("dec.title") }), pros: h("input", { type: "text", maxlength: 2000, "aria-label": t("pi.pros") }), cons: h("input", { type: "text", maxlength: 2000, "aria-label": t("pi.cons") }) };
      return h("form", { class: "row", onsubmit: async (e) => { e.preventDefault(); try { await api.addOption(d.id, { title: f.title.value.trim(), pros: f.pros.value, cons: f.cons.value }); load(); } catch (er) { toast(errText(er), true); } } },
        f.title, f.pros, f.cons, h("button", { type: "submit" }, t("pi.option.add")));
    };
    const reviews = info.reviews.length ? info.reviews.map((r) => h("article", { class: "item " + (r.kind === "AI" ? "ai" : "human") },
      h("div", { class: "row" }, vb(r.verdict), badge(t("rkind." + r.kind), r.kind === "AI" ? "b-ai" : "b-muted"), r.role ? badge(r.role, "b-muted") : null,
        badge(t("rstatus." + r.status), r.status === "AI_PROPOSED" ? "b-warn" : "b-human"), h("span", { class: "small muted mono" }, r.reviewer + " · " + fmtDate(r.created_at, getLang()))),
      h("p", { class: "content" }, r.content),
      r.status === "AI_PROPOSED" && human && has("decision", "approve") ? h("button", { type: "button", onclick: async () => { try { await api.ackReview(d.id, r.id); load(); } catch (e) { toast(errText(e), true); } } }, t("pi.review.ack")) : null))
      : [h("p", { class: "muted" }, t("pi.link.none"))];
    const rf = { verdict: h("select", { "aria-label": t("pi.verdict") }, ["AGREE", "CONCERNS", "DISAGREE"].map((v) => h("option", { value: v }, t("verdict." + v)))),
      text: h("textarea", { maxlength: 20000, required: true, "aria-label": t("pi.review.text") }), retro: h("input", { type: "checkbox" }) };
    const reviewForm = !canWrite ? null : h("form", { class: "stack", onsubmit: async (e) => { e.preventDefault(); try { await api.addReview(d.id, { verdict: rf.verdict.value, content: rf.text.value, kind: human ? (rf.retro.checked ? "RETROSPECTIVE" : "HUMAN") : "AI" }); toast(t("common.saved")); load(); } catch (er) { toast(errText(er), true); } } },
      h("div", { class: "row" }, rf.verdict, human && d.status === "APPROVED" ? h("label", { class: "check" }, rf.retro, t("pi.review.retro")) : null), rf.text, h("button", { type: "submit" }, t("pi.review.add")));
    const due = h("input", { type: "datetime-local", "aria-label": t("pi.followup") });
    const follow = human && canWrite && ["PROPOSED", "APPROVED"].includes(d.status) ? h("form", { class: "row", onsubmit: async (e) => { e.preventDefault(); const iso = localToIso(due.value); if (!iso) return; try { await api.setFollowup(d.id, iso); toast(t("common.saved")); load(); } catch (er) { toast(errText(er), true); } } },
      h("label", {}, t("pi.followup")), due, h("button", { type: "submit" }, t("common.save"))) : null;
    mount(box,
      warn.length ? h("div", { class: "notice small" }, h("strong", {}, t("pi.readiness")), h("ul", {}, warn.map((w) => h("li", {}, t("warn." + w))))) : h("p", { class: "small" }, badge("✔ " + t("pi.readiness.ok"), "b-human")),
      info.readiness.requires_human_approval ? h("p", { class: "small muted" }, t("pi.requires_human")) : null,
      info.divergent_opinions ? h("p", { class: "notice bad small" }, t("pi.divergent")) : null,
      h("h3", {}, t("pi.alternatives")), opts, editable ? optForm() : null,
      h("h3", {}, t("pi.evidence")), linksPanel("decision", d.id, { onChange: load }), editable || canWrite ? relatedMemories("decision", d.id, d.title, { onChange: load }) : null,
      h("h3", {}, t("pi.reviews")), ...reviews, reviewForm,
      info.review_due_at ? h("p", {}, badge(t("pi.followup") + ": " + fmtDate(info.review_due_at, getLang()), "b-warn")) : null, follow,
      owner && ["PROPOSED", "APPROVED"].includes(d.status) ? delegateForm(d, load) : null,
      h("h3", {}, t("pi.workflow")), deriveBar("decision", d));
  }
  load();
  return box;
}

function delegateForm(d, reload) {
  const roles = ["solver", "reviewer", "synthesizer"];
  const defaults = { solver: "qwen2.5:1.5b", reviewer: "llama3.2:1b", synthesizer: "qwen2.5:1.5b" };
  const specs = roles.map((role) => ({ role, provider: h("select", { "aria-label": role + " provider" }, ["ollama", "llamacpp"].map((x) => h("option", { value: x }, x))), model: h("input", { type: "text", value: defaults[role], maxlength: 120, required: true, "aria-label": role + " model" }) }));
  const out = h("div", { class: "stack", "aria-live": "polite" });
  const go = h("button", { type: "submit" }, t("pi.delegate.run"));
  return h("form", { class: "card stack", onsubmit: async (e) => {
    e.preventDefault(); go.disabled = true; mount(out, loading());
    try {
      const r = await api.delegateReview(d.id, Object.fromEntries(specs.map((s) => [s.role, { provider: s.provider.value, model: s.model.value }])));
      toast(t(r.divergence ? "pi.delegate.divergent" : "pi.delegate.done")); reload();
    } catch (er) { mount(out, errorBox(er)); } finally { go.disabled = false; }
  } }, h("h3", {}, t("pi.delegate.title")), h("p", { class: "small muted" }, t("pi.delegate.note")),
    h("div", { class: "grid" }, specs.map((s) => h("div", { class: "stack" }, h("strong", {}, s.role), s.provider, s.model))), go, out);
}
