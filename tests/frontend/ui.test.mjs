// Dependency-free frontend unit/static tests (node --test). No DOM needed: pure modules + source-level security lint.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const UI = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../src/ahc_node/ui");
const files = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? files(path.join(dir, e.name)) : [path.join(dir, e.name)]);
const jsFiles = files(UI).filter((f) => f.endsWith(".js"));
const read = (f) => fs.readFileSync(f, "utf8");

// minimal browser stubs for modules that touch globals at import time
Object.defineProperty(globalThis, "navigator", { value: { language: "hu-HU" }, configurable: true });
globalThis.document = { documentElement: { lang: "", dataset: {} } };
const store = new Map();
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = { getItem: () => null, setItem() {}, removeItem() {} };

const { en } = await import(pathToFileURL(UI + "/js/i18n/en.js"));
const { hu } = await import(pathToFileURL(UI + "/js/i18n/hu.js"));
const i18n = await import(pathToFileURL(UI + "/js/i18n.js"));
const util = await import(pathToFileURL(UI + "/js/util.js"));

test("i18n: HU and EN have identical key sets, no empty strings", () => {
  assert.deepEqual(Object.keys(hu).sort(), Object.keys(en).sort());
  for (const [k, v] of [...Object.entries(en), ...Object.entries(hu)]) assert.ok(typeof v === "string" && v.length > 0, k);
});
test("i18n: every static t('key') used in source exists in both languages", () => {
  const used = new Set();
  for (const f of jsFiles) for (const m of read(f).matchAll(/\bt\(\s*"([a-zA-Z0-9_.]+)"/g)) if (!m[1].endsWith(".")) used.add(m[1]);
  const missing = [...used].filter((k) => !(k in en) || !(k in hu));
  assert.deepEqual(missing, []);
});
test("i18n: dynamic key families are complete", () => {
  const fam = { mtype: ["HUMAN_CLAIM", "AI_INFERENCE", "VERIFIED_FACT"], dstatus: ["PROPOSED", "APPROVED", "REJECTED", "WITHDRAWN", "REVOKED"],
    level: ["AUTONOMOUS", "DELEGATED_DOCUMENTED", "HUMAN_APPROVAL_REQUIRED"], class: ["AUTONOMOUS_ALLOWED", "HUMAN_REQUIRED", "CONSTITUTIONAL"], sens: ["0", "1", "2", "3"],
    conf: ["HUMAN_CONFIRMED", "AI_PROPOSED", "AI_MODIFIED"], theme: ["auto", "light", "dark"] };
  for (const [p, ks] of Object.entries(fam)) for (const k of ks) for (const L of [en, hu]) assert.ok((p + "." + k) in L, p + "." + k);
  for (const code of ["authentication_failed", "forbidden", "not_found", "validation_error", "version_conflict", "governance_violation", "invalid_transition", "rate_limit", "network", "internal_error"])
    assert.ok(("err." + code) in en && ("err." + code) in hu, code);
  for (const k of ["encryption", "softdelete", "purge", "backup", "audit", "remote", "tls", "offline"]) assert.ok(("honesty." + k) in hu);
});
test("i18n: placeholders are preserved across languages", () => {
  for (const k of Object.keys(en)) assert.deepEqual((en[k].match(/\{\w+\}/g) || []).sort(), (hu[k].match(/\{\w+\}/g) || []).sort(), k);
});
test("i18n: t() substitution, fallback and language switch", () => {
  i18n.setLang("en", false); assert.equal(i18n.t("common.cancel"), "Cancel"); assert.equal(i18n.t("dash.ok", { v: "1" }), "OK · v1");
  i18n.setLang("hu", false); assert.equal(i18n.t("common.cancel"), "Mégse"); assert.equal(i18n.t("no.such.key"), "no.such.key");
  assert.equal(i18n.detectLang(), "hu"); store.set("ahc.pref.lang", "en"); assert.equal(i18n.detectLang(), "en"); store.clear();
});
test("util: tags, dates, JSON", () => {
  assert.deepEqual(util.parseTags(" a, b ,,c "), ["a", "b", "c"]); assert.equal(util.localToIso(""), null); assert.equal(util.safeJson("{"), null);
  assert.equal(util.fmtDate(null), "–"); assert.equal(util.randomId(8).length, 16);
});

// ---- security lint of the shipped UI sources ----
test("security: no innerHTML/outerHTML/insertAdjacentHTML/document.write/eval/new Function anywhere", () => {
  const bad = /\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\s*\(|new\s+Function)\b/;
  for (const f of jsFiles) assert.ok(!bad.test(read(f).replace(/\/\/.*$/gm, "")), f);
});
test("security: tokens never reach localStorage; only the opt-in tab storage key uses sessionStorage", () => {
  for (const f of jsFiles) {
    const src = read(f);
    if (f.includes(path.sep + "i18n" + path.sep)) continue; // translation text may mention sessionStorage
    if (f.endsWith("state.js")) { assert.ok(!/localStorage\.(setItem)\([^)]*token/i.test(src)); assert.ok(/ahc\.pref\./.test(src)); continue; }
    assert.ok(!/localStorage|sessionStorage|indexedDB|document\.cookie/.test(src.replace(/\/\/.*$/gm, "")), f);
  }
  const state = read(UI + "/js/state.js");
  assert.ok(/pref\(key/.test(state) && !/localStorage[^;]*TOKEN_KEY/.test(state));
});
test("security: service worker never caches /v1 and ignores cross-origin and non-GET", () => {
  const sw = read(UI + "/sw.js");
  assert.ok(/startsWith\("\/ui\/"\)/.test(sw) && /return;\s*\/\/ \/v1/.test(sw.replace(/\s+/g, " ").replace(/ \/\/ /, "\n// ")) || /\/v1\/\*/.test(sw));
  assert.ok(!/"\/v1/.test(sw.split("const SHELL")[1].split("];")[0]), "SHELL must not list API paths");
  assert.ok(/req\.method !== "GET"/.test(sw) && /url\.origin !== self\.location\.origin/.test(sw));
});
test("security: service worker shell list matches shipped files", () => {
  const sw = read(UI + "/sw.js"); const listed = [...sw.split("const SHELL")[1].split("];")[0].matchAll(/"(\/ui\/[^"]*)"/g)].map((m) => m[1]);
  const actual = files(UI).map((f) => "/ui/" + path.relative(UI, f).split(path.sep).join("/")).filter((p) => p !== "/ui/sw.js" && p !== "/ui/index.html");
  for (const p of actual) assert.ok(listed.includes(p), "not in SW shell: " + p);
  for (const p of listed) assert.ok(p === "/ui/" || actual.includes(p), "SW lists missing file: " + p);
});
test("security: index.html has no inline script/style/handlers and loads only same-origin assets", () => {
  const html = read(UI + "/index.html");
  assert.ok(!/<script(?![^>]*\bsrc=)/i.test(html)); assert.ok(!/\son\w+\s*=/i.test(html)); assert.ok(!/\sstyle\s*=/i.test(html)); assert.ok(!/<style/i.test(html));
  assert.ok(!/(src|href)="https?:/i.test(html));
});
test("security: api client only calls /v1 paths, omits credentials, no-store", () => {
  const api = read(UI + "/js/api.js");
  assert.ok(/startsWith\("\/v1\/"\)/.test(api) && /credentials: "omit"/.test(api) && /cache: "no-store"/.test(api));
  assert.ok(!/localStorage/.test(api));
  const paths = [...api.matchAll(/`?"?(\/v1\/[a-z/_${}.A-Z-]*)/g)].map((m) => m[1]);
  assert.ok(paths.length > 20);
});
test("security: UI adds no endpoints beyond the documented /v1 set (no CLI-only operations exposed)", () => {
  const api = read(UI + "/js/api.js");
  for (const forbidden of ["restore", "reset-owner", "init", "encrypt", "decrypt", "verify-backup"]) assert.ok(!new RegExp("/v1/[^`\"]*" + forbidden).test(api), forbidden);
});
test("a11y: css has focus-visible, reduced-motion, forced-colors and dark theme tokens", () => {
  const css = read(UI + "/app.css");
  for (const s of [":focus-visible", "prefers-reduced-motion", "forced-colors", "prefers-color-scheme:dark", "data-theme=dark", "max-width:48rem"]) assert.ok(css.includes(s), s);
});
test("manifest: scope and start_url are /ui/", () => {
  const m = JSON.parse(read(UI + "/manifest.webmanifest")); assert.equal(m.scope, "/ui/"); assert.equal(m.start_url, "/ui/"); assert.ok(m.icons.length);
});
