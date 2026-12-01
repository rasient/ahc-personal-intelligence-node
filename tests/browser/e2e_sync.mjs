// Real-browser test of the guided sync manager (device view): node A (real create_app + UI) <-> node B (in-process Python).
// usage: node e2e_sync.mjs BASE_URL WORKDIR ROOT OUT_DIR
import { createRequire } from "node:module";
import fs from "node:fs";
import { execFileSync } from "node:child_process";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const [base, work, root, out] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const st = JSON.parse(fs.readFileSync(work + "/state.json", "utf8"));
let pass = 0, fail = 0;
const check = (n, ok, x = "") => { (ok ? pass++ : fail++); console.log(`${ok ? "PASS" : "FAIL"} ${n}${ok ? "" : "  -> " + x}`); };
const py = (code, args = {}) => execFileSync("python3", ["-I", "-c", `import sys,json;sys.path[:0]=[${JSON.stringify(root + "/src")}];A=json.loads(sys.argv[1])\n` + code, JSON.stringify(args)], { encoding: "utf8" }).trim();
const NB = `from ahc_node.config import Settings\nfrom ahc_node.node import Node\nfrom ahc_node.auth import authenticate\nfrom ahc_node.distributed import Distributed\nfrom pathlib import Path\nn=Node(Settings(data_dir=Path(A['w'])/'b'));n.initialize();c=authenticate(n.db,A['t'],'x');D=Distributed(n.db)\n`;
const stamps = [];
const browser = await chromium.launch();
const ctx = await browser.newContext({ locale: "en-US", viewport: { width: 1200, height: 1000 }, acceptDownloads: true });
const page = await ctx.newPage();
const errs = [];
page.on("pageerror", (e) => errs.push(String(e)));
page.on("console", (m) => { if (m.type() === "error" && !/status of 4\d\d|Failed to load resource/.test(m.text())) errs.push(m.text()); });
page.on("request", (r) => { if (r.url().includes("/v1/")) stamps.push(Date.now()); });
const throttle = async () => { for (;;) { const n = Date.now(); while (stamps.length && n - stamps[0] > 60000) stamps.shift(); if (stamps.length < 70) return; await new Promise((r) => setTimeout(r, 1000)); } };
const api = async (method, path, body) => { await throttle(); return page.evaluate(async ({ method, path, body, token }) => { const r = await fetch(path, { method, headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) }); const t = await r.text(); let j = null; try { j = JSON.parse(t); } catch {} return { s: r.status, j }; }, { method, path, body, token: st.token }); };
const dialog = async (name) => { const d = page.locator("dialog[open]"); await d.waitFor(); await d.getByRole("button", { name, exact: true }).click(); await page.waitForTimeout(300); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

await page.goto(base + "/ui/"); await page.waitForSelector("#token"); await page.fill("#token", st.token); await page.click("button[type=submit]"); await page.waitForSelector("main h1");
await page.evaluate(() => { location.hash = "#/devices"; }); await page.waitForSelector("text=Guided sync");

// ---- recipient + record selection
await page.getByRole("button", { name: "Load devices", exact: true }).click();
await page.waitForFunction((p) => [...document.querySelectorAll("select option")].some((o) => o.value === p), st.peer_b);
await page.selectOption("select[aria-label='Target device']", st.peer_b);
await page.getByRole("button", { name: "Load records", exact: true }).click();
await page.waitForSelector("fieldset label.check");
const labels = await page.$$eval("fieldset label.check", (e) => e.map((x) => x.textContent));
check("record picker lists projects, tasks and decisions from the backend", ["alpha-project", "alpha-first", "alpha-second", "alpha-decision"].every((t) => labels.some((l) => l.includes(t))), labels.join("|"));
const pick = async (t) => page.locator("fieldset label.check", { hasText: t }).locator("input").check();
await pick("alpha-second"); await pick("alpha-decision");
await page.getByRole("button", { name: "Preview selection", exact: true }).click();
await page.waitForSelector("text=Operation failed");
check("backend refuses an incomplete selection (missing dependencies) and UI shows no download", (await page.locator("text=Download encrypted bundle").count()) === 0);
await pick("alpha-project"); await pick("alpha-first");
await page.getByRole("button", { name: "Preview selection", exact: true }).click();
await page.waitForSelector("text=Download encrypted bundle");
let status = await page.textContent("main");
check("preview shows recipient and full record content before anything is sent", status.includes(st.peer_b) && status.includes("alpha-second") && status.includes("alpha-first") && status.includes("alpha-project"), status.slice(0, 300));
// ---- stale preview: changing the selection invalidates it
await page.locator("fieldset label.check", { hasText: "alpha-first" }).locator("input").uncheck();
await page.waitForTimeout(300);
check("changing the selection discards the stale preview (no download button)", (await page.locator("text=Download encrypted bundle").count()) === 0);
await pick("alpha-first");
// ---- recreate preview, confirm in dialog, download
await page.getByRole("button", { name: "Preview selection", exact: true }).click();
await page.waitForSelector("text=Download encrypted bundle");
const [dl] = await Promise.all([page.waitForEvent("download"), (async () => { await page.getByRole("button", { name: "Download encrypted bundle", exact: true }).click(); await dialog("Confirm"); })()]);
const path = work + "/outgoing.json"; await dl.saveAs(path);
const packet = JSON.parse(fs.readFileSync(path, "utf8"));
check("downloaded file is an encrypted signed packet (no plaintext titles inside)", !fs.readFileSync(path, "utf8").includes("alpha-") && !!packet.message, Object.keys(packet).join(","));
const recv = JSON.parse(py(NB + `r=D.receive(c,json.loads(open(A['w']+'/outgoing.json').read()));print(json.dumps({'ok':True,'k':sorted(r.keys())}))`, { w: work, t: st.b_token }));
check("device B verifies and receives the packet", recv.ok);
const bInbox = JSON.parse(py(NB + `print(json.dumps([[x['message'],x.get('local_id')] for x in D.inbox(c)]))`, { w: work, t: st.b_token }));
check("received packet is NOT imported automatically on B (needs B's human decision)", bInbox.length >= 1 && bInbox.every((x) => !x[1]), JSON.stringify(bInbox));

// ---- API refuses a send without the digest-bound confirmation (backend does not trust the UI)
const noConf = await api("POST", "/v1/devices/bundle-send", { peer: st.peer_b, selection: [{ kind: "task", id: "x" }], confirmation: "SEND:wrong" });
check("backend rejects a bundle send with a wrong confirmation", noConf.s >= 400 && noConf.s < 500, JSON.stringify(noConf));

// ---- import file from B
await page.reload(); await page.waitForSelector("#token"); await page.fill("#token", st.token); await page.click("button[type=submit]"); await page.waitForSelector("main h1"); await page.evaluate(() => { location.hash = "#/devices"; }); await page.waitForSelector("text=Guided sync");
await page.setInputFiles("input[type=file]", work + "/incoming.json");
await dialog("Confirm");
await page.waitForSelector("text=Needs review");
status = await page.textContent("main");
check("incoming bundle appears as 'Needs review' (receipt is not approval)", status.includes("Needs review") && status.includes("beta-"), status.slice(0, 200));
const tasksBefore = (await api("GET", "/v1/tasks?limit=100")).j?.items?.length ?? -1;
check("nothing was imported by receiving", (await api("GET", "/v1/tasks?limit=100")).j?.items?.every((t) => !t.title.startsWith("beta-")) ?? false);

// ---- explicit import, imported records are proposals, not approvals
await page.getByRole("button", { name: "Create copies", exact: true }).first().click(); await dialog("Confirm");
await page.waitForSelector("text=Imported");
const tasks = (await api("GET", "/v1/tasks?limit=100")).j.items.filter((t) => t.title.startsWith("beta-"));
check("imported tasks exist locally", tasks.length >= 2, JSON.stringify(tasks.map((t) => t.title)));
check("imported tasks are AI_PROPOSED / unconfirmed (authentic != approved)", tasks.every((t) => /PROPOSED|AI/i.test(JSON.stringify(t))), JSON.stringify(tasks[0]));
const decs = (await api("GET", "/v1/decisions?limit=100")).j.items.filter((d) => d.title.startsWith("beta-"));
check("imported decision is PROPOSED, not approved", decs.length === 1 && decs[0].status === "PROPOSED", JSON.stringify(decs));

// ---- undo
await page.getByRole("button", { name: "Undo", exact: true }).first().click();
const d = page.locator("dialog[open]"); await d.waitFor();
const need = (await d.locator("p.mono").textContent()).trim(); check("undo requires typing the exact UNDO:<message> phrase", /^UNDO:/.test(need) && (await d.getByRole("button", { name: "Confirm", exact: true }).isDisabled())); await d.locator("#dlg-typed").fill(need);
await d.getByRole("button", { name: "Confirm", exact: true }).click(); await page.waitForTimeout(500);
const after = (await api("GET", "/v1/tasks?limit=100")).j.items.filter((t) => t.title.startsWith("beta-") && !t.deleted_at && t.status !== "CANCELLED");
check("undo removes/cancels the imported records again", after.length === 0, JSON.stringify(after.map((t) => [t.title, t.status])));
const audit = await api("GET", "/v1/audit/verify");
check("audit chain verifies after the whole sync flow", audit.s === 200 && (audit.j?.ok === true || audit.j?.chain_ok === true), JSON.stringify(audit));
check("no uncaught page errors / unexpected console errors", errs.length === 0, errs.join("|"));
await browser.close();
console.log(`\n${pass}/${pass + fail} checks passed`); process.exit(fail ? 1 : 0);
