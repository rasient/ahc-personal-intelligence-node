// Browser end-to-end for AHC 0.4.0 Personal Intelligence (Playwright + Chromium) against the REAL api/app.py
// (FastAPI shim when fastapi is not installable), real SQLite node, real UI. The local model is a deterministic
// test stand-in (AHC_TEST_FAKE_AI=1, see tests/harness/run_server.py); no network model is contacted.
// usage: node e2e040.mjs BASE_URL TOKEN_FILE OUT_DIR
import { createRequire } from "node:module";
import fs from "node:fs";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const [base, tokenFile, out] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const owner = fs.readFileSync(tokenFile, "utf8").trim();
let failed = 0, total = 0;
function check(name, ok, detail = "") { total++; if (!ok) failed++; console.log((ok ? "PASS " : "FAIL ") + name + (ok ? "" : "  -> " + detail)); }

const browser = await chromium.launch();
const ctx = await browser.newContext({ locale: "hu-HU", viewport: { width: 1200, height: 900 }, acceptDownloads: true });
const page = await ctx.newPage();
const consoleErrors = [], pageErrors = [], reqs = [];
page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
page.on("pageerror", (e) => pageErrors.push(String(e)));
const stamps = [];
page.on("request", (r) => { reqs.push(r.url()); if (r.url().includes("/v1/")) stamps.push(Date.now()); });
// The node rate-limits to 120 API requests/min per client (security feature, not changed for tests): keep the test run under it.
async function throttle() { for (;;) { const now = Date.now(); while (stamps.length && now - stamps[0] > 60000) stamps.shift(); if (stamps.length < 70) return; await new Promise((r) => setTimeout(r, 1000)); } }
const shot = (n) => page.screenshot({ path: `${out}/${n}.png`, fullPage: true });
const nav = async (h) => { await throttle(); await page.evaluate((x) => { location.hash = x; }, h); await page.waitForTimeout(350); };
const call = async (method, path, body, token = owner) => { await throttle(); return callRaw(method, path, body, token); };
const callRaw = (method, path, body, token = owner) => page.evaluate(async ({ method, path, body, token }) => {
  const r = await fetch(path, { method, headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  const t = await r.text(); let j = null; try { j = JSON.parse(t); } catch {} return { s: r.status, j };
}, { method, path, body, token });
const text = async (sel = "main") => (await page.textContent(sel)) || "";
async function accept(name) { const d = page.locator("dialog[open]"); await d.waitFor(); await d.getByRole("button", { name, exact: true }).click(); await page.waitForTimeout(250); }
const iso = (days) => new Date(Date.now() + days * 864e5).toISOString();

// ---------------------------------------------------------------- login + dashboard
await page.goto(base + "/ui/"); await page.waitForSelector("#token");
await page.fill("#token", owner); await page.click("button[type=submit]");
await page.waitForSelector("#dash-grid .dash-card");
const sections = await page.$$eval("#dash-grid .dash-card h2", (e) => e.map((x) => x.textContent));
check("dashboard has all 9 sections", sections.length === 9, JSON.stringify(sections));
check("dashboard sections are labelled regions", (await page.$$("#dash-grid section[aria-labelledby]")).length === 9);
check("nav has Tasks and Projects entries", (await text("nav")).includes("Feladatok") && (await text("nav")).includes("Projektek"));
const d0 = await call("GET", "/v1/dashboard");
check("dashboard API: security audit ok, remote disabled", d0.j.security.audit_ok === true && d0.j.security.remote_access === "disabled");
check("dashboard API: external AI never used in workflows", d0.j.ai_providers.external_in_workflows === false);
await shot("e01-dashboard-empty");

// ---------------------------------------------------------------- projects + tasks (UI)
await nav("#/projects/new"); await page.waitForSelector("#p-title");
await page.fill("#p-title", "Költözés"); await page.fill("#p-desc", "Új lakásba költözés"); await page.fill("#p-due", new Date(Date.now() + 20 * 864e5).toISOString().slice(0, 16));
await page.click("form button[type=submit]"); await page.waitForSelector("dl, .card");
check("project created via UI", (await text("main h1")) === "Költözés");
await nav("#/tasks/new"); await page.waitForSelector("#t-title");
await page.fill("#t-title", "Teherautó foglalás"); await page.selectOption("#t-prio", "1");
await page.fill("#t-due", new Date(Date.now() - 864e5).toISOString().slice(0, 16));
await page.waitForFunction(() => document.querySelectorAll("#t-proj option").length > 1);
await page.selectOption("#t-proj", { label: "Költözés" });
await page.click("form button[type=submit]"); await page.waitForSelector("ol.history");
check("task created via UI with project + overdue badge", (await text("main h1")) === "Teherautó foglalás" && (await text()).includes("lejárt"));
await shot("e02-task-detail");
await page.getByRole("button", { name: "Folyamatban", exact: true }).click(); await page.waitForTimeout(500);
await page.getByRole("button", { name: "Kész", exact: true }).click(); await page.waitForTimeout(500);
const histItems = await page.$$eval("ol.history li", (e) => e.map((x) => x.textContent));
check("task history records create + 2 status changes with actor", histItems.length === 3 && histItems[2].includes("owner (HUMAN)"), JSON.stringify(histItems));
await nav("#/projects"); await page.waitForSelector("article.item");
check("project list shows the project", (await text()).includes("Költözés"));

// dependencies: B depends on A; starting B is refused until A is done
const A = (await call("POST", "/v1/tasks", { title: "Doboz beszerzés" })).j, B = (await call("POST", "/v1/tasks", { title: "Pakolás" })).j;
await nav("#/tasks/" + B.id); await page.waitForSelector("ol.history");
await page.selectOption('select[aria-label="Függőség hozzáadása"]', A.id); await page.getByRole("button", { name: "Függőség hozzáadása" }).click(); await page.waitForTimeout(500);
check("dependency shown as open", (await text()).includes("nyitott"));
await page.getByRole("button", { name: "Folyamatban", exact: true }).click(); await page.waitForTimeout(500);
check("starting a task with open dependency is refused (toast)", (await text("#toasts")).includes("Nyitott függőségek") || (await text("#toasts")).includes("nem engedélyezett"), await text("#toasts"));
check("task still TODO after refusal", (await call("GET", "/v1/tasks/" + B.id)).j.status === "TODO");
const cyc = await call("POST", `/v1/tasks/${A.id}/dependencies`, { depends_on: B.id });
check("dependency cycle refused by API", cyc.s === 409 && cyc.j.reason === "cycle", JSON.stringify(cyc));
await call("POST", `/v1/tasks/${A.id}/transition`, { expected_version: 1, to_status: "DONE" });
await nav("#/tasks/" + B.id); await page.waitForSelector("ol.history");
await page.getByRole("button", { name: "Folyamatban", exact: true }).click(); await page.waitForTimeout(500);
check("task starts once dependency is done", (await call("GET", "/v1/tasks/" + B.id)).j.status === "IN_PROGRESS");

// ---------------------------------------------------------------- AI proposal -> review -> confirm -> decision -> intelligence -> task
const prop = (await call("POST", "/v1/ai/proposals", { kind: "memory", title: "Útlevél lejár", content: "Az útlevél márciusban lejár; megújítás kell." })).j;
await nav("#/review"); await page.waitForSelector("article.item");
check("AI memory proposal is in the review queue", (await text()).includes("Útlevél lejár"));
await nav("#/memories/" + prop.id); await page.waitForSelector("dl.kv");
check("unconfirmed memory cannot seed a decision (hint shown, no button)", (await text()).includes("Előbb erősítsd meg") && (await page.getByRole("button", { name: /Döntés létrehozása/ }).count()) === 0);
await page.getByRole("button", { name: "Megerősítés emberként" }).first().click(); await accept("Megerősítés emberként");
await page.waitForTimeout(500); await nav("#/memories/" + prop.id); await page.waitForSelector("dl.kv");
await page.getByRole("button", { name: /Döntés létrehozása/ }).click();
await page.waitForFunction(() => document.querySelector("main h1")?.textContent === "Útlevél lejár" && document.querySelector("h2")?.textContent !== undefined);
await page.waitForSelector("text=Döntésintelligencia");
const decId = decodeURIComponent(page.url().split("/").pop());
check("decision derived from memory, status PROPOSED", (await call("GET", "/v1/decisions/" + decId)).j.status === "PROPOSED");
await page.waitForSelector("text=Döntés előtt:");
check("readiness warns: <2 alternatives, no review", (await text()).includes("Kevesebb mint két alternatíva") && (await text()).includes("független felülvizsgálat"));
check("evidence link back to the source memory is present", (await text()).includes("Útlevél lejár") && (await call("GET", `/v1/links/decision/${decId}`)).j.some((l) => l.relation === "evidence" && l.kind === "memory"));
// alternatives
for (const [n, p, c] of [["Online megújítás", "gyors", "díj"], ["Személyes ügyintézés", "biztos", "időigényes"]]) {
  const f = page.locator("form:has(button:text('Alternatíva hozzáadása'))"); await f.locator("input").nth(0).fill(n); await f.locator("input").nth(1).fill(p); await f.locator("input").nth(2).fill(c);
  await f.getByRole("button", { name: "Alternatíva hozzáadása" }).click(); await page.waitForTimeout(500);
}
check("two alternatives compared in a table", (await page.$$("table tbody tr")).length >= 2 && !(await text()).includes("Kevesebb mint két alternatíva"));
// human review
const rf = page.locator("form:has(button:text('Vélemény rögzítése'))");
await rf.locator("select").selectOption("AGREE"); await rf.locator("textarea").fill("Rendben, az online út elég."); await rf.getByRole("button", { name: "Vélemény rögzítése" }).click(); await page.waitForTimeout(500);
// local multi-AI review (deterministic stand-in): divergent opinions are preserved
await page.getByRole("button", { name: "Helyi felülvizsgálat indítása" }).click();
await page.waitForFunction(() => document.querySelectorAll("article.item.ai").length >= 3, null, { timeout: 15000 });
check("local review stored every role separately as AI proposal", (await page.$$("article.item.ai")).length === 3);
check("divergence is shown, not merged", (await text()).includes("nem értenek egyet"));
const intel = (await call("GET", `/v1/decisions/${decId}/intelligence`)).j;
check("API: 4 reviews, divergent, decision still PROPOSED", intel.reviews.length === 4 && intel.divergent_opinions && intel.decision.status === "PROPOSED");
check("API: AI reviews are AI_PROPOSED until a human acknowledges", intel.reviews.filter((r) => r.kind === "AI").every((r) => r.status === "AI_PROPOSED"));
await page.getByRole("button", { name: "Tudomásul veszem" }).first().click(); await page.waitForTimeout(500);
check("human acknowledged one AI review", (await call("GET", `/v1/decisions/${decId}/intelligence`)).j.reviews.filter((r) => r.status === "HUMAN_ACKNOWLEDGED").length === 1);
await shot("e03-decision-intelligence");
// follow-up date + human approval
await page.fill('input[aria-label="Újraértékelés ekkor"]', new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 16));
await page.locator("form:has(input[aria-label='Újraértékelés ekkor']) button").click(); await page.waitForTimeout(500);
check("follow-up review date stored", !!(await call("GET", `/v1/decisions/${decId}/intelligence`)).j.review_due_at);
const approveBtn = page.locator("button", { hasText: /^Jóváhagyott$/ });
if (await approveBtn.count()) { await approveBtn.first().click(); const dlg = page.locator("dialog[open]"); await dlg.waitFor(); await dlg.locator("input").fill("Online megújítás, költséget elfogadom."); await dlg.getByRole("button", { name: "Jóváhagyott", exact: true }).click(); await page.waitForTimeout(600); }
check("decision approved by the human in the UI", (await call("GET", "/v1/decisions/" + decId)).j.status === "APPROVED", JSON.stringify((await call("GET", "/v1/decisions/" + decId)).j));
await nav("#/decisions/" + decId); await page.waitForSelector("text=Döntésintelligencia");
await page.getByRole("button", { name: /Feladat létrehozása/ }).first().click(); await page.waitForSelector("ol.history");
check("task derived from approved decision, linked back", (await call("GET", `/v1/links/task/${decodeURIComponent(page.url().split("/").pop())}`)).j.some((l) => l.relation === "derived_from" && l.kind === "decision"));
const derivedTask = decodeURIComponent(page.url().split("/").pop());
// retrospective review of the earlier decision
await nav("#/decisions/" + decId); await page.waitForSelector("text=Döntésintelligencia");
const rf2 = page.locator("form:has(button:text('Vélemény rögzítése'))");
await rf2.locator("input[type=checkbox]").check(); await rf2.locator("textarea").fill("Két hónap után: bevált."); await rf2.getByRole("button", { name: "Vélemény rögzítése" }).click(); await page.waitForTimeout(500);
check("documented retrospective review of an earlier decision", (await call("GET", `/v1/decisions/${decId}/intelligence`)).j.reviews.some((r) => r.kind === "RETROSPECTIVE"));

// ---------------------------------------------------------------- AI-suggested tasks (local stand-in) stay proposals
await nav("#/memories/" + prop.id); await page.waitForSelector("dl.kv");
await page.getByRole("button", { name: "Feladatjavaslat (helyi AI)" }).click(); await page.waitForTimeout(900);
const proposed = (await call("GET", "/v1/tasks?confirmation=AI_PROPOSED")).j.items;
check("AI task suggestions created as unconfirmed proposals", proposed.length === 2 && proposed.every((x) => x.origin === "AI_SUGGESTED" && x.ai_source.startsWith("ollama:")), JSON.stringify(proposed));
await nav("#/tasks/" + proposed[0].id); await page.waitForSelector("ol.history");
check("proposal task cannot be started from the UI (buttons disabled)", await page.getByRole("button", { name: "Folyamatban", exact: true }).count() === 0);
await page.getByRole("button", { name: "Feladat megerősítése" }).click(); await accept("Feladat megerősítése"); await page.waitForTimeout(500);
check("human confirms the suggested task", (await call("GET", "/v1/tasks/" + proposed[0].id)).j.confirmation_status === "HUMAN_CONFIRMED");
await nav("#/tasks/" + proposed[1].id); await page.waitForSelector("ol.history");
await page.getByRole("button", { name: "Elutasítás" }).click(); await accept("Elutasítás"); await page.waitForTimeout(500);
check("human rejects the other suggestion -> cancelled", (await call("GET", "/v1/tasks/" + proposed[1].id)).j.status === "CANCELLED");

// ---------------------------------------------------------------- permission boundaries (AI actor)
const bot = (await call("POST", "/v1/admin/actors", { name: "bot", actor_type: "AI" })).j;
for (const [r, a] of [["task", "read"], ["task", "write"], ["decision", "read"], ["decision", "write"]]) await call("PUT", `/v1/admin/actors/${bot.actor.id}/grants`, { resource: r, action: a, max_sensitivity: 1 });
const aiTask = (await call("POST", "/v1/tasks", { title: "AI feladat" }, bot.token)).j;
check("AI-created task is a proposal", aiTask.confirmation_status === "AI_PROPOSED" && aiTask.origin === "AI_SUGGESTED");
check("AI cannot confirm tasks", (await call("POST", `/v1/tasks/${aiTask.id}/confirm`, { expected_version: 1 }, bot.token)).s === 403);
check("AI cannot be granted task:confirm", (await call("PUT", `/v1/admin/actors/${bot.actor.id}/grants`, { resource: "task", action: "confirm", max_sensitivity: 1 })).s === 403);
check("AI cannot start its own unconfirmed task", (await call("POST", `/v1/tasks/${aiTask.id}/transition`, { expected_version: 1, to_status: "IN_PROGRESS" }, bot.token)).s === 409);
check("AI cannot run local delegation (owner-only)", (await call("POST", `/v1/workflows/decisions/${decId}/delegate-review`, { agents: { solver: { provider: "ollama", model: "a" }, reviewer: { provider: "llamacpp", model: "b" }, synthesizer: { provider: "ollama", model: "c" } } }, bot.token)).s === 403);
check("AI dashboard hides sections it may not read", (await call("GET", "/v1/dashboard", undefined, bot.token)).j.memory.available === false);
check("external provider rejected for delegation", (await call("POST", `/v1/workflows/decisions/${decId}/delegate-review`, { agents: { solver: { provider: "openai", model: "a" }, reviewer: { provider: "llamacpp", model: "b" }, synthesizer: { provider: "ollama", model: "c" } } })).s === 422);
check("swagger/openapi endpoints are not served", (await page.evaluate(async () => (await Promise.all(["/docs", "/redoc", "/openapi.json"].map(async (p) => (await fetch(p)).status))).join())) === "404,404,404");

// ---------------------------------------------------------------- contradictions
await call("POST", "/v1/memories", { title: "Havi keret", content: "A havi keret 500 euró", category: "note" });
await call("POST", "/v1/memories", { title: "Havi keret limit", content: "A havi keret 800 euró", category: "note" });
await nav("#/review"); await page.waitForSelector("text=Lehetséges ellentmondások");
await page.waitForFunction(() => document.body.textContent.includes("Havi keret"));
check("contradiction candidates listed with reason", (await text()).includes("számok eltérnek"));
await page.getByRole("button", { name: "Megjelölés ellentmondásként" }).first().click(); await page.waitForTimeout(600);
check("human marks the contradiction (link recorded)", (await text()).includes("megjelölve"));
await shot("e04-review");

// ---------------------------------------------------------------- chat -> memory proposal -> conversation link
// the UI makes its own API calls that the throttle cannot count; let the 60 s rate window drain first (a 429 would drop the best-effort link)
await new Promise((r) => setTimeout(r, 61000)); stamps.length = 0;
await nav("#/chat"); await page.waitForSelector("textarea");
await page.locator("form.card").first().locator("textarea").fill("Mi legyen a vacsora?");
await page.locator("form.card").first().locator("button[type=submit]").click();
await page.waitForSelector("pre.wrap", { timeout: 10000 });
await page.getByRole("button", { name: /Memóriajavaslat/ }).click(); await page.waitForFunction(() => document.body.textContent.includes("Mentve"));
const mems = (await call("GET", "/v1/memories?limit=100")).j.items; const chatMem = mems.find((m) => m.title.startsWith("Mi legyen"));
const chatLinks = (await call("GET", `/v1/links/memory/${chatMem.id}`)).j;
check("chat memory proposal is AI_PROPOSED and linked to its conversation", chatMem.confirmation_status === "AI_PROPOSED" && chatLinks.some((l) => l.kind === "conversation" && l.relation === "source"), JSON.stringify(chatLinks));

// ---------------------------------------------------------------- dashboard with data
await nav("#/dashboard"); await page.waitForSelector("#dash-grid .dash-card");
await page.waitForTimeout(400);
const dash = (await call("GET", "/v1/dashboard")).j;
check("dashboard: active tasks + overdue + deadlines + pending/ review-due decisions", dash.tasks.active.length >= 1 && dash.decisions.review_due.length === 0 && dash.review.count >= 2, JSON.stringify({ a: dash.tasks.active.length, r: dash.review.count }));
check("dashboard UI shows the AI suggestions section with content", (await text("#dash-grid")).includes("AI-javaslatok"));
check("dashboard devices section states sync scope honestly", (await text("#dash-grid")).includes("nem szinkronizálódnak"));
await shot("e05-dashboard-data");

// ---------------------------------------------------------------- language, theme, mobile, a11y
await page.selectOption("#lang-sel", "en"); await page.waitForTimeout(400);
check("EN: dashboard title + section names", (await text("main h1")) === "Dashboard" && (await text("#dash-grid")).includes("Upcoming deadlines"), await text("main h1"));
await nav("#/tasks"); check("EN: tasks view", (await text("main h1")) === "Tasks" && (await text()).includes("Open tasks"));
await nav("#/decisions/" + decId); await page.waitForSelector("text=Decision intelligence"); await page.waitForSelector("text=Independent reviews", { timeout: 5000 }).catch(async () => { console.log("DBG main:", (await text("main")).slice(0, 600)); console.log("DBG console:", JSON.stringify(consoleErrors), JSON.stringify(pageErrors)); });
check("EN: decision intelligence strings", (await text()).includes("Independent reviews") && (await text()).includes("Alternatives"));
const missing = await page.evaluate(() => [...document.querySelectorAll("main *")].filter((e) => !e.children.length && /^(pi|tstatus|kind|rel|verdict|warn|rkind|rstatus|tevent|prio|pstatus|creason)\.[a-zA-Z_.0-9]+$/.test(e.textContent.trim())).map((e) => e.textContent.trim()));
check("no raw i18n keys visible (EN)", missing.length === 0, JSON.stringify(missing));
await page.selectOption("#lang-sel", "hu"); await page.waitForTimeout(300);
await page.selectOption("#theme-sel", "dark"); await page.waitForTimeout(200); await nav("#/dashboard"); await page.waitForTimeout(800); console.log("DBG", (await text("main")).slice(0, 300), page.url());
await page.waitForSelector("#dash-grid .dash-card");
const bgDark = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
await page.selectOption("#theme-sel", "light"); await page.waitForTimeout(200);
const bgLight = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
check("dark and light themes differ", bgDark !== bgLight, bgDark + " vs " + bgLight);
await shot("e06-light");
await page.selectOption("#theme-sel", "dark"); await shot("e07-dark");
await page.setViewportSize({ width: 375, height: 760 });
for (const h of ["#/dashboard", "#/tasks", "#/tasks/" + derivedTask, "#/decisions/" + decId, "#/projects", "#/review"]) {
  await nav(h); await page.waitForTimeout(500);
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check("mobile 375px: no horizontal page scroll " + h.slice(0, 30), over <= 1, "overflow " + over);
}
await shot("e08-mobile-dashboard");
const navPos = await page.evaluate(() => getComputedStyle(document.querySelector("nav.nav")).position);
check("mobile nav is a fixed bottom bar", navPos === "fixed", navPos);
await page.setViewportSize({ width: 1200, height: 900 });
for (const h of ["#/dashboard", "#/tasks", "#/tasks/new", "#/projects", "#/decisions/" + decId, "#/review"]) {
  await nav(h); await page.waitForTimeout(500);
  const bad = await page.evaluate(() => {
    const ctl = [...document.querySelectorAll("main input:not([type=hidden]):not([type=checkbox]), main select, main textarea")];
    const unlabeled = ctl.filter((c) => !(c.getAttribute("aria-label") || c.getAttribute("aria-labelledby") || (c.id && document.querySelector(`label[for="${c.id}"]`)) || c.closest("label")));
    return { h1: document.querySelectorAll("main h1").length, unlabeled: unlabeled.length, nonButtonLinks: [...document.querySelectorAll("a")].filter((a) => !a.textContent.trim() && !a.getAttribute("aria-label")).length };
  });
  check("a11y " + h.slice(0, 30) + ": one h1, labelled controls, named links", bad.h1 === 1 && bad.unlabeled === 0 && bad.nonButtonLinks === 0, JSON.stringify(bad));
}
await page.keyboard.press("Tab");
check("keyboard focus is visible/possible (skip link or control focused)", await page.evaluate(() => document.activeElement && document.activeElement !== document.body));

// ---------------------------------------------------------------- global
check("audit chain verifies after all workflows", (await call("GET", "/v1/audit/verify")).j.ok === true);
const audit = (await call("GET", "/v1/audit?limit=100")).j.items.map((i) => i.action);
const allActions = new Set(); for (let after = 0, n = 0; n < 20; n++) { const r = (await call("GET", `/v1/audit?after_seq=${after}&limit=100`)).j; r.items.forEach((i) => allActions.add(i.action)); if (!r.next_cursor) break; after = r.next_cursor; }
check("audit has every 0.4.0 event type", ["task.create", "task.transition", "task.confirm", "task.reject", "link.create", "decision.review", "ai.run", "decision.option.add", "project.create", "decision.followup"].every((a) => allActions.has(a)), JSON.stringify([...allActions]));
const auditBlob = JSON.stringify((await call("GET", "/v1/audit?limit=100")).j);
check("audit detail leaks no task/decision text", !auditBlob.includes("Teherautó") && !auditBlob.includes("Online megújítás"));
check("all requests are same-origin", reqs.every((u) => u.startsWith(base) || u.startsWith("data:") || u.startsWith("blob:")), JSON.stringify(reqs.filter((u) => !u.startsWith(base)).slice(0, 3)));
check("no unexpected console errors", consoleErrors.filter((e) => !/Failed to load resource/.test(e)).length === 0, JSON.stringify(consoleErrors.slice(0, 4)));
check("no uncaught page errors", pageErrors.length === 0, JSON.stringify(pageErrors.slice(0, 3)));
await browser.close();
console.log(`\n${total - failed}/${total} checks passed`);
process.exit(failed ? 1 : 0);
