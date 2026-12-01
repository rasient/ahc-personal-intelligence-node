// 0.4.0 frontend tests (node --test): dynamic i18n key families, placeholder parity, date helpers, route/SW wiring.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const UI = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../src/ahc_node/ui");
Object.defineProperty(globalThis, "navigator", { value: { language: "hu-HU" }, configurable: true });
globalThis.document = { documentElement: { lang: "", dataset: {} } };
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.sessionStorage = { getItem: () => null, setItem() {}, removeItem() {} };
const { en } = await import(pathToFileURL(UI + "/js/i18n/en.js"));
const { hu } = await import(pathToFileURL(UI + "/js/i18n/hu.js"));
const util = await import(pathToFileURL(UI + "/js/util.js"));
const read = (p) => fs.readFileSync(path.join(UI, p), "utf8");

const FAMILIES = {
  tstatus: ["TODO", "IN_PROGRESS", "BLOCKED", "DONE", "CANCELLED"], pstatus: ["ACTIVE", "ON_HOLD", "DONE", "ARCHIVED"], prio: [1, 2, 3, 4],
  kind: ["memory", "task", "decision", "project", "conversation"], rel: ["source", "evidence", "relates", "derived_from", "contradicts", "supersedes"],
  rkind: ["HUMAN", "AI", "RETROSPECTIVE"], rstatus: ["AI_PROPOSED", "HUMAN_ACKNOWLEDGED", "HUMAN_AUTHORED"], verdict: ["AGREE", "CONCERNS", "DISAGREE", "UNSPECIFIED"],
  tevent: ["CREATE", "UPDATE", "STATUS", "CONFIRM", "REJECT", "DEPENDENCY"],
  warn: ["fewer_than_two_alternatives", "no_evidence_linked", "no_independent_review", "open_concerns_or_disagreement", "ai_reviews_not_acknowledged"],
  creason: ["negation_mismatch", "number_mismatch", "same_title_different_content"],
  reason: ["unconfirmed", "source_unconfirmed", "dependencies_open", "cycle", "human_required", "ai_cannot_modify_confirmed", "project_closed", "owner_required"],
};
test("i18n: every dynamically built key family is defined in HU and EN", () => {
  for (const [fam, vals] of Object.entries(FAMILIES)) for (const v of vals) for (const [lang, d] of [["en", en], ["hu", hu]]) assert.ok(d[`${fam}.${v}`], `${lang} missing ${fam}.${v}`);
});
test("i18n: server warning codes match the backend source of truth", () => {
  const py = fs.readFileSync(path.resolve(UI, "../services/decision_intel.py"), "utf8");
  for (const w of FAMILIES.warn) assert.ok(py.includes(`"${w}"`), w);
  const tasks = fs.readFileSync(path.resolve(UI, "../services/tasks.py"), "utf8");
  for (const s of FAMILIES.tstatus) assert.ok(tasks.includes(`"${s}"`), s);
});
test("i18n: {placeholders} are identical in HU and EN", () => {
  const ph = (s) => (s.match(/\{[a-z]+\}/g) || []).sort().join();
  for (const k of Object.keys(en)) assert.equal(ph(hu[k]), ph(en[k]), k);
});
test("util: datetime-local <-> ISO round trip keeps the instant (minute precision)", () => {
  const iso = "2026-12-24T18:30:00.000Z";
  const local = util.isoToLocal(iso);
  assert.match(local, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/);
  assert.equal(util.localToIso(local), iso);
  assert.equal(util.localToIso(""), null);
  assert.equal(util.isoToLocal(null), "");
});
test("wiring: new views are routed, precached and declared as package data", () => {
  const main = read("js/main.js"), sw = read("sw.js");
  for (const r of ['path: "tasks"', 'path: "projects"']) assert.ok(main.includes(r), r);
  for (const f of ["views/tasks.js", "views/links.js", "views/intel.js", "views/contra.js"]) { assert.ok(sw.includes("/ui/js/" + f), f); assert.ok(fs.existsSync(path.join(UI, "js", f)), f); }
  assert.ok(sw.includes(`ahc-shell-${fs.readFileSync(path.join(UI, "../../../pyproject.toml"), "utf8").match(/^version = "([^"]+)"/m)[1]}`));
  assert.ok(!/\/v1\//.test(sw.replace(/\/\/.*$/gm, "")), "service worker must not reference /v1/");
});
test("security lint: new views never use innerHTML/eval and only call same-origin /v1 paths", () => {
  for (const f of ["tasks", "links", "intel", "contra", "dashboard"]) {
    const src = read(`js/views/${f}.js`);
    assert.doesNotMatch(src, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function|https?:\/\//, f);
  }
  const api = read("js/api.js");
  for (const m of api.matchAll(/["`](\/v1\/[^"`$?]*)/g)) assert.match(m[1], /^\/v1\//);
});
test("workflow safety: UI never offers an external provider for delegation or suggestions", () => {
  for (const f of ["intel", "links"]) { const src = read(`js/views/${f}.js`); assert.doesNotMatch(src, /openai|deepseek/i, f); }
});
