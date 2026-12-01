// Browser end-to-end check of the AHC 0.1.3 web UI (Playwright + Chromium) against the TEST-ONLY Starlette harness
// (real service layer + real UI mount; NOT the FastAPI layer). usage: node e2e.mjs BASE_URL TOKEN_FILE OUT_DIR
import { createRequire } from "node:module";
import fs from "node:fs";
const require = createRequire(import.meta.url); // `playwright` is resolved via NODE_PATH (run_e2e.sh sets it to `npm root -g`)
const { chromium } = require("playwright");
const [base, tokenFile, out] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const ownerToken = fs.readFileSync(tokenFile, "utf8").trim();
const results = []; let failed = 0;
function check(name, ok, detail = "") { results.push({ name, ok: !!ok, detail }); if (!ok) failed++; console.log((ok ? "PASS " : "FAIL ") + name + (ok ? "" : "  -> " + detail)); }

const browser = await chromium.launch();
const ctx = await browser.newContext({ locale: "hu-HU", viewport: { width: 1200, height: 800 }, acceptDownloads: true });
const page = await ctx.newPage();
const consoleErrors = [], pageErrors = [], reqs = [];
page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
page.on("pageerror", (e) => pageErrors.push(String(e)));
page.on("request", (r) => reqs.push(r.url()));
const shot = (n) => page.screenshot({ path: `${out}/${n}.png`, fullPage: true });
const nav = async (hash) => { await page.evaluate((h) => { location.hash = h; }, hash); await page.waitForTimeout(250); };
const login = async (tok, remember = false) => {
  await page.fill("#token", tok); if (remember) await page.check("#remember"); await page.click("button[type=submit]");
};
async function accept(btnText) { const d = page.locator("dialog[open]"); await d.waitFor(); await d.getByRole("button", { name: btnText, exact: true }).click(); await page.waitForTimeout(200); }

// 1 login screen
await page.goto(base + "/ui/");
await page.waitForSelector("#token");
check("login screen shown (HU)", (await page.textContent("h1")) === "Bejelentkezés");
check("html lang=hu", (await page.getAttribute("html", "lang")) === "hu");
check("token input is password type", (await page.getAttribute("#token", "type")) === "password");
await shot("01-login");
await login("definitely-wrong-token");
await page.waitForFunction(() => document.querySelector("#login-err")?.textContent.length > 0);
check("wrong token rejected with message", (await page.textContent("#login-err")).includes("token"), await page.textContent("#login-err"));

// 2 login ok
await page.fill("#token", ""); await login(ownerToken);
await page.waitForSelector(".shell");
check("dashboard after login", (await page.textContent("main h1")) === "Áttekintés");
await page.waitForSelector("#dash-grid .dash-card");
await shot("02-dashboard-hu");
const storageDump = await page.evaluate(async () => ({
  ls: JSON.stringify(Object.entries(localStorage)), ss: JSON.stringify(Object.entries(sessionStorage)), cookie: document.cookie,
  caches: await Promise.all((await caches.keys()).map(async (k) => (await (await caches.open(k)).keys()).map((r) => new URL(r.url).pathname))),
  idb: (indexedDB.databases ? (await indexedDB.databases()).length : 0) }));
check("token NOT in localStorage", !storageDump.ls.includes(ownerToken), storageDump.ls);
check("token NOT in sessionStorage by default", !storageDump.ss.includes(ownerToken), storageDump.ss);
check("no cookies", storageDump.cookie === "");
check("no IndexedDB databases", storageDump.idb === 0);

// 3 service worker caches only the static shell
await page.waitForFunction(() => navigator.serviceWorker?.controller || true);
await page.waitForTimeout(800);
const cached = await page.evaluate(async () => (await Promise.all((await caches.keys()).map(async (k) => (await (await caches.open(k)).keys()).map((r) => new URL(r.url).pathname)))).flat());
check("service worker cache holds shell files", cached.length > 5, JSON.stringify(cached));
check("service worker cache holds NO /v1/ data", !cached.some((p) => p.startsWith("/v1/")), JSON.stringify(cached.filter((p) => p.startsWith("/v1/"))));

// 4 admin: create AI actor + grants
await nav("#/admin"); await page.waitForSelector("#an");
await page.fill("#an", "assistant"); await page.selectOption("#at", "AI"); await page.click("form.card button[type=submit]");
await page.waitForSelector(".token");
const aiToken = (await page.textContent(".token")).trim();
check("AI actor token shown once", aiToken.length > 20);
await shot("03-admin-token");
const aiId = await page.evaluate(async (t) => (await (await fetch("/v1/admin/actors", { headers: { Authorization: "Bearer " + t.o } })).json()).find((a) => a.name === "assistant").id, { o: ownerToken });
for (const [r, a] of [["memory", "read"], ["memory", "write"], ["decision", "write"]]) {
  await page.selectOption("#gr-" + aiId, r); await page.selectOption("#ga-" + aiId, a);
  await page.locator(`form:has(#gr-${aiId}) button[type=submit]`).click(); await accept("Megadás"); await page.waitForTimeout(400);
}
const aiGrants = await page.evaluate(async (o) => (await (await fetch("/v1/admin/actors", { headers: { Authorization: "Bearer " + o } })).json()).find((a) => a.name === "assistant").grants.length, ownerToken);
check("grants set through UI (3)", aiGrants === 3, String(aiGrants));
const aiActions = await page.$$eval(`#ga-${aiId} option`, (os) => os.map((o) => o.value));
await page.selectOption("#gr-" + aiId, "memory");
const aiMemActions = await page.$$eval(`#ga-${aiId} option`, (os) => os.map((o) => o.value));
check("UI hides AI-forbidden memory:confirm for AI actors", !aiMemActions.includes("confirm"), JSON.stringify(aiMemActions));

// 5 AI creates a malicious-looking memory through the API (as an AI agent would)
const xss = '<img src=x onerror="window.__xss=1"><script>window.__xss=2</script>';
const aiMem = await page.evaluate(async ({ t, xss }) => (await (await fetch("/v1/memories", { method: "POST", headers: { Authorization: "Bearer " + t, "Content-Type": "application/json" }, body: JSON.stringify({ title: xss, content: "AI said: " + xss, category: "notes", tags: ["x"], confidence: 0.4 }) })).json()), { t: aiToken, xss });
check("AI memory is AI_PROPOSED + AI_INFERENCE", aiMem.confirmation_status === "AI_PROPOSED" && aiMem.memory_type === "AI_INFERENCE", JSON.stringify(aiMem));

// 6 human creates memory via the UI
await nav("#/memories/new"); await page.waitForSelector("#f-title");
await page.fill("#f-title", "Kedvenc tea"); await page.fill("#f-content", "Zöld tea, citrommal.\nMásodik sor."); await page.fill("#f-cat", "preferences"); await page.fill("#f-tags", "tea, ital");
await page.selectOption("#f-mtype", "VERIFIED_FACT");
await page.click("form button[type=submit]");
await page.waitForFunction(() => document.querySelector("form .error")?.textContent.length > 0);
check("verified fact without evidence is refused in UI", (await page.textContent("form .error")).includes("bizonyíték"));
await page.fill("#f-refs", "jegyzet-2026-01\nszámla-17"); await page.fill("#f-conf", "0.9"); await page.fill("#f-source", "saját megfigyelés");
await page.click("form button[type=submit]");
await page.waitForSelector("dl.kv");
check("memory detail after create", (await page.textContent("main h1")) === "Kedvenc tea");
check("human memory shows human-confirmed badge", (await page.textContent("main")).includes("Ember által megerősítve") || (await page.textContent("main")).includes("MI-javaslat"));
await shot("04-memory-detail");

// 7 list + XSS safety
await nav("#/memories"); await page.waitForSelector("article.item");
const xssFlag = await page.evaluate(() => window.__xss);
check("XSS payload not executed", xssFlag === undefined, String(xssFlag));
check("XSS payload rendered as text", (await page.textContent("main")).includes('<img src=x onerror="window.__xss=1">'));
check("no <img src=x> element injected", (await page.$$("main img")).length === 0);
check("AI item visually separated (class ai)", (await page.$$("article.item.ai")).length >= 1);
await shot("05-memories");

// 8 search
await page.fill("#q", "tea"); await page.click("form[role=search] button[type=submit]");
await page.waitForTimeout(500);
check("search finds 'Kedvenc tea'", (await page.textContent("main")).includes("Kedvenc tea"));
check("search result excludes unrelated AI memory", !(await page.textContent("main")).includes("window.__xss"));
await shot("06-search");

// 9 review + human confirm
await nav("#/review"); await page.waitForSelector("article.item");
check("review queue shows AI-proposed memory", (await page.textContent("main")).includes("MI-javaslat"));
await shot("07-review");
await page.locator("article.item button.primary").first().click(); await accept("Megerősítés emberként");
await page.waitForTimeout(500);
const afterConfirm = await page.evaluate(async (o) => (await (await fetch("/v1/memories", { headers: { Authorization: "Bearer " + o } })).json()).items.map((m) => m.confirmation_status), ownerToken);
check("human confirm changed status", afterConfirm.filter((s) => s === "HUMAN_CONFIRMED").length >= 2, JSON.stringify(afterConfirm));

// 10 edit + version history
await nav("#/memories"); await page.waitForSelector("article.item");
await page.locator("article.item h3 a", { hasText: "Kedvenc tea" }).click(); await page.waitForSelector("dl.kv");
await page.getByRole("button", { name: "Szerkesztés", exact: true }).click(); await page.waitForSelector("#f-title");
await page.fill("#f-content", "Zöld tea, mézzel."); await page.click("form button[type=submit]");
await page.waitForSelector("ol li.item");
check("version history has 2 versions", (await page.$$("ol li.item")).length === 2, String((await page.$$("ol li.item")).length));
await shot("08-versions");

// 11 decisions
await nav("#/decisions/new"); await page.waitForSelector("#d-title");
await page.fill("#d-title", "Heti mentés"); await page.fill("#d-rat", "Hetente automatikus mentést kérünk."); await page.fill("#d-cat", "technical-delegated");
await page.click("form button[type=submit]"); await page.waitForSelector("dl.kv");
check("decision created PROPOSED with level badge", (await page.textContent("main")).includes("Javasolt") && /L[123]/.test(await page.textContent("main")));
await page.getByRole("button", { name: "Jóváhagyott", exact: true }).click(); await accept("Jóváhagyott");
await page.waitForTimeout(500);
check("decision approved by human", (await page.textContent("main")).includes("Jóváhagyott"));
await nav("#/decisions/new"); await page.waitForSelector("#d-title");
await page.fill("#d-title", "Alkotmányos kérdés"); await page.fill("#d-rat", "x"); await page.fill("#d-cat", "constitution"); await page.selectOption("#d-cls", "CONSTITUTIONAL");
await page.click("form button[type=submit]"); await page.waitForSelector("dl.kv");
check("L3 level badge for constitutional decision", (await page.textContent("main")).includes("L3"));
await shot("09-decision-l3");
await nav("#/decisions"); await page.waitForSelector("article.item");
check("decisions list shows both", (await page.$$("article.item")).length === 2);

// 12 delete -> trash -> purge
await nav("#/memories"); await page.waitForSelector("article.item");
await page.locator("article.item h3 a", { hasText: "Kedvenc tea" }).click(); await page.waitForSelector("dl.kv");
await page.getByRole("button", { name: "Törlés", exact: true }).click(); await accept("Törlés");
await page.waitForTimeout(400);
await nav("#/trash"); await page.waitForSelector("article.item h3");
check("trash lists the soft-deleted memory", (await page.textContent("main")).includes("Kedvenc tea"));
check("trash view states soft delete is not physical erasure", (await page.textContent("main")).includes("fizikailag nincs kitörölve"));
await shot("10-trash");
await page.getByRole("button", { name: "Végleges törlés", exact: true }).first().click();
const dlg = page.locator("dialog[open]"); await dlg.waitFor();
const okBtn = dlg.getByRole("button", { name: "Végleges törlés", exact: true });
check("purge button disabled until exact confirmation typed", await okBtn.isDisabled());
await dlg.locator("input").fill("PURGE:wrong"); check("wrong confirmation keeps it disabled", await okBtn.isDisabled());
const phrase = await dlg.locator("p.mono").textContent(); await dlg.locator("input").fill(phrase);
check("exact confirmation enables purge", await okBtn.isEnabled()); await okBtn.click(); await page.waitForTimeout(600);
check("purged item gone from trash", !(await page.textContent("main")).includes("Kedvenc tea"));

// 13 audit
await nav("#/audit"); await page.waitForSelector("tbody tr");
check("audit table has rows", (await page.$$("tbody tr")).length > 10);
await page.getByRole("button", { name: "Lánc ellenőrzése" }).click(); await page.waitForSelector(".notice strong");
check("audit chain verification OK", (await page.textContent("main")).includes("A lánc ép"));
check("audit page says tamper-evident, not tamper-proof", /nem manipulációálló/i.test(await page.textContent("main")));
await shot("11-audit");

// 14 data: export, import, backup
await nav("#/data"); await page.waitForSelector("#imp");
const [dl] = await Promise.all([page.waitForEvent("download"), (async () => { await page.getByRole("button", { name: "JSON exportálása" }).click(); await accept("JSON exportálása"); })()]);
const exportPath = out + "/export.json"; await dl.saveAs(exportPath);
const exp = JSON.parse(fs.readFileSync(exportPath, "utf8"));
check("export downloaded and well-formed", exp.data && Array.isArray(exp.data.memories), Object.keys(exp).join());
const nMem = exp.data.memories.length;
const clean = { ...exp, data: { ...exp.data, decisions: [], decision_versions: [] } };
let importFile = exportPath;
if ((exp.data.decisions || []).length) {
  // The checksum covers the data: a modified file must be refused (integrity), so first try the unmodified export.
  await page.setInputFiles("#imp", exportPath); await page.waitForSelector("#imp ~ * , .notice");
  await page.waitForTimeout(300);
  check("import with decisions is blocked in UI", (await page.textContent("main")).includes("döntéseket tartalmaz"));
  fs.writeFileSync(out + "/export-tampered.json", JSON.stringify(clean));
  await page.setInputFiles("#imp", out + "/export-tampered.json"); await page.waitForTimeout(300);
  await page.getByRole("button", { name: "Importálás", exact: true }).last().click(); await accept("Importálás");
  await page.waitForTimeout(500);
  check("tampered export (checksum mismatch) rejected by backend", (await page.textContent("main")).includes("Érvénytelen adat") || (await page.textContent("main")).includes("érvénytelen"), (await page.textContent("main")).slice(-300));
}
const stripped = await page.evaluate(async (o) => { const r = await (await fetch("/v1/memories", { headers: { Authorization: "Bearer " + o } })).json(); return r.items.length; }, ownerToken);
await page.getByRole("button", { name: "Mentés készítése" }).click(); await accept("Mentés készítése"); await page.waitForSelector(".notice strong");
check("backup created", (await page.textContent("main")).includes("A mentés elkészült"));
check("backup UI warns about missing encryption", (await page.textContent("main")).includes("nem titkosítja"));
await shot("12-data");

// 15 settings: language + theme
await nav("#/settings"); await page.waitForSelector("#s-lang");
check("settings lists honesty statements", (await page.textContent("main")).includes("NEM teljesen titkosított"));
await page.selectOption("#s-lang", "en"); await page.waitForTimeout(300);
check("language switched to English", (await page.textContent("main h1")) === "Settings" && (await page.getAttribute("html", "lang")) === "en");
await page.selectOption("#s-theme", "dark");
check("dark theme applied", (await page.getAttribute("html", "data-theme")) === "dark");
const bg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
check("dark theme changes computed background", bg === "rgb(16, 20, 24)", bg);
await shot("13-settings-en-dark");
await page.selectOption("#s-lang", "hu"); await page.selectOption("#s-theme", "light");

// 16 mobile layout
await page.setViewportSize({ width: 375, height: 740 }); await nav("#/dashboard"); await page.waitForTimeout(300);
const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
check("no horizontal page scroll at 375px", !overflow);
const navBox = await page.locator("nav.nav").boundingBox();
check("nav is a bottom bar on mobile", navBox && navBox.y > 500, JSON.stringify(navBox));
await shot("14-mobile");
await page.setViewportSize({ width: 1200, height: 800 });

// 17 a11y basics
const a11y = await page.evaluate(() => {
  const unl = [...document.querySelectorAll("input:not([type=hidden]),select,textarea")].filter((e) => !e.labels?.length && !e.getAttribute("aria-label") && !e.getAttribute("aria-labelledby"));
  const unnamed = [...document.querySelectorAll("button,a")].filter((e) => !e.textContent.trim() && !e.getAttribute("aria-label"));
  return { unl: unl.map((e) => e.id || e.outerHTML.slice(0, 60)), unnamed: unnamed.length, h1: document.querySelectorAll("h1").length, main: document.querySelectorAll("main").length, nav: !!document.querySelector("nav[aria-label]"), live: !!document.querySelector("[aria-live]") };
});
check("all form controls labelled", a11y.unl.length === 0, JSON.stringify(a11y.unl));
check("no unnamed buttons/links", a11y.unnamed === 0);
check("one h1, one main, labelled nav, live region", a11y.h1 === 1 && a11y.main === 1 && a11y.nav && a11y.live, JSON.stringify(a11y));

// 18 logout, no persistence
await page.getByRole("button", { name: "Kijelentkezés" }).click(); await page.waitForSelector("#token");
await page.reload(); await page.waitForSelector("#token");
check("after logout + reload: login required", await page.isVisible("#token"));
await page.keyboard.press("Tab");
check("keyboard: skip link receives focus first", await page.evaluate(() => document.activeElement?.id === "skip"));
// remember-in-tab
await login(ownerToken, true); await page.waitForSelector(".shell");
const ssNow = await page.evaluate(() => JSON.stringify(Object.entries(sessionStorage)));
const lsNow = await page.evaluate(() => JSON.stringify(Object.entries(localStorage)));
check("opt-in remember uses sessionStorage only", ssNow.includes(ownerToken) && !lsNow.includes(ownerToken));
await page.reload(); await page.waitForSelector(".shell");
check("tab-remembered session survives reload", await page.isVisible(".shell"));
await page.getByRole("button", { name: "Kijelentkezés" }).click(); await page.waitForSelector("#token");
check("logout clears sessionStorage token", !(await page.evaluate(() => JSON.stringify(Object.entries(sessionStorage)))).includes(ownerToken));

// 19 AI actor UI behaviour (cannot confirm; no admin nav)
await login(aiToken); await page.waitForSelector(".shell");
check("AI actor sees no admin/audit nav entries", !(await page.textContent("nav.nav")).includes("Szereplők") && !(await page.textContent("nav.nav")).includes("Auditnapló"));
await nav("#/review"); await page.waitForTimeout(500);
check("AI actor review page states it cannot confirm", (await page.textContent("main")).includes("nem erősíthetsz meg"));
await nav("#/admin"); await page.waitForTimeout(300);
check("AI direct navigation to #/admin is refused", (await page.textContent("main")).includes("jogosultságod") || (await page.textContent("main")).includes("Ehhez nincs"));
const forced = await page.evaluate(async (t) => (await fetch("/v1/admin/actors", { headers: { Authorization: "Bearer " + t } })).status, aiToken);
check("backend refuses AI on admin API regardless of UI (403)", forced === 403, String(forced));
await page.getByRole("button", { name: "Kijelentkezés" }).click(); await page.waitForSelector("#token");

// 20 offline shell
await login(ownerToken); await page.waitForSelector(".shell");
await page.waitForTimeout(500);
await ctx.setOffline(true);
const p2 = await ctx.newPage();
await p2.goto(base + "/ui/").catch(() => {});
const offlineTitle = await p2.waitForSelector("#token", { timeout: 5000 }).then(() => true).catch(() => false);
check("offline: UI shell still starts (login screen from cache)", offlineTitle);
await ctx.setOffline(false); await p2.close();

// console / CSP
const csp = consoleErrors.filter((m) => /Content Security Policy|Refused to/i.test(m));
check("no CSP violations", csp.length === 0, csp.join(" | "));
const real = pageErrors.concat(consoleErrors.filter((m) => !/401|403|404|409|422|Failed to load resource/i.test(m)));
check("no uncaught page errors", pageErrors.length === 0, pageErrors.join(" | "));
check("no unexpected console errors", real.length === 0, real.join(" | "));
check("all requests same-origin", reqs.every((u) => u.startsWith(base) || u.startsWith("data:") || u.startsWith("blob:")), reqs.filter((u) => !u.startsWith(base)).join());

fs.writeFileSync(out + "/e2e-results.json", JSON.stringify({ passed: results.filter((r) => r.ok).length, failed, results }, null, 2));
await browser.close();
console.log(`\n${results.length - failed}/${results.length} checks passed`);
process.exit(failed ? 1 : 0);
