// Real-browser test of the private client gateway + Web Crypto Ed25519 client (Chromium over TLS 1.3, real client_access.server).
// usage: node e2e_client.mjs BASE_URL STATE_FILE DATA_DIR ROOT
import { createRequire } from "node:module";
import fs from "node:fs";
import https from "node:https";
import { execFileSync } from "node:child_process";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const [base, stateFile, dataDir, root] = process.argv.slice(2);
const owner = JSON.parse(fs.readFileSync(stateFile, "utf8")).owner;
let pass = 0, fail = 0;
const check = (name, ok, extra = "") => { (ok ? pass++ : fail++); console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : "  " + extra}`); };
const py = (code, args) => execFileSync("python3", ["-I", "-c", `import sys,json;sys.path[:0]=[${JSON.stringify(root + "/src")}];A=json.loads(sys.argv[1])\n` + code, JSON.stringify(args)],
  { encoding: "utf8" }).trim();
const NODE = `from ahc_node.config import Settings\nfrom ahc_node.node import Node\nfrom pathlib import Path\nn=Node(Settings(data_dir=Path(A['d'])));n.initialize()\n`;
const issue = (pub, resource = "memory") => JSON.parse(py(NODE + `from ahc_node import client_access as ca\nprint(json.dumps(ca.issue(n.db,A['o'],'127.0.0.1',A['r'],'ALLOW:127.0.0.1:%s:0%s'%(A['r'],(':'+A['p']) if A['p'] else ''),A['p'] or None)))`, { d: dataDir, o: owner, r: resource, p: pub }));
const revoke = (sid) => py(NODE + `from ahc_node import client_access as ca\nca.revoke(n.db,A['o'],A['s'])`, { d: dataDir, o: owner, s: sid });
const denials = () => JSON.parse(py(NODE + `with n.db.read() as c: print(json.dumps([[r[0],r[1],r[2]] for r in c.execute("SELECT action,outcome,detail FROM audit_log WHERE action LIKE 'client.%' ORDER BY seq")]))`, { d: dataDir }));
const audit_ok = () => py(NODE + `from ahc_node import audit\nwith n.db.read() as c: print(audit.verify_chain(c).ok)`, { d: dataDir }) === "True";

const browser = await chromium.launch();
const ctx = await browser.newContext({ ignoreHTTPSErrors: true });
// record how the page asks for keys (to prove non-extractability) and keep the key pair reachable for the export attempt
await ctx.addInitScript(() => {
  const gen = crypto.subtle.generateKey.bind(crypto.subtle);
  crypto.subtle.generateKey = async (...a) => { const k = await gen(...a); window.__extractableArg = a[1]; window.__pair = k; return k; };
});
const page = await ctx.newPage();
const errors = [], requests = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error" && !/status of 4\d\d|Failed to load resource/.test(m.text())) errors.push(m.text()); });
page.on("request", (r) => { if (r.url().includes("/v1/client/")) requests.push({ url: r.url(), headers: r.headers() }); });
const load = async () => { await page.goto(base + "/"); await page.waitForSelector("#generate"); };
const result = async (timeout = 5000) => { await page.waitForFunction(() => document.getElementById("result").textContent.length > 0, null, { timeout }); return page.textContent("#result"); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

await load();
check("secure context (https) so Web Crypto is available", await page.evaluate(() => window.isSecureContext && !!crypto.subtle));
check("CSP header blocks inline script and external origins", (await page.request.get(base + "/", { ignoreHTTPSErrors: true })).headers()["content-security-policy"]?.includes("default-src 'none'"));

// 1. key generation
await page.click("#generate");
await page.waitForFunction(() => /^[0-9a-f]{64}$/.test(document.getElementById("pub").textContent));
const pub = await page.textContent("#pub");
check("Ed25519 key generated in the browser (64-hex public key)", /^[0-9a-f]{64}$/.test(pub));
check("generateKey called with extractable=false", (await page.evaluate(() => window.__extractableArg)) === false);
const exportErr = await page.evaluate(async () => { try { await crypto.subtle.exportKey("pkcs8", window.__pair.privateKey); return "exported"; } catch (e) { return "refused:" + e.name; } });
check("private key cannot be exported (pkcs8)", exportErr.startsWith("refused"), exportErr);

// 2. bound token, signed read
const s1 = issue(pub);
await page.fill("#token", s1.token); await page.selectOption("#scope", "memory"); await page.click("#load");
let out = await result();
check("signed read returns the data with the bound token", out.includes("gateway-visible-memory") && out.includes('"protocol": "1.0"'), out);
check("sensitive records (sensitivity>0) are NOT served to the remote client", !out.includes("secret-sensitive-memory"));
check("result carries no tokens/secrets", !/ahc_|client_|token_hash/.test(out));

// 3. token alone (no proof) must not work for a key-bound session
await page.uncheck("#proof"); await page.click("#load");
check("key-bound token without a signature is refused", (await result()).startsWith("Request failed"));
await page.check("#proof");

// 4. replay of a captured signed request
const signedReq = requests.find((r) => r.headers["x-ahc-signature"]);
const replay = await new Promise((res) => { const u = new URL(signedReq.url); const q = https.request({ host: u.hostname, port: u.port, path: u.pathname, method: "GET", rejectUnauthorized: false, headers: signedReq.headers }, (r) => { r.resume(); res(r.statusCode); }); q.on("error", () => res(-1)); q.end(); });
check("replay of a captured signed request is rejected", replay === 401 || replay === 403, String(replay));

// 5. scope mismatch: memory token used for another scope
await page.selectOption("#scope", "task"); await page.click("#load");
check("token for 'memory' cannot read 'task'", (await result()).startsWith("Request failed"));
await page.selectOption("#scope", "memory");

// 6. reload loses the (non-persistent) key: honest behaviour
await load();
check("reload clears the key (keys are not persisted)", (await page.textContent("#pub")) === "");
await page.fill("#token", s1.token); await page.click("#load");
check("after reload a signed read without a key fails closed", (await result()).startsWith("Request failed"));

// 7. a NEW key with the OLD token: wrong signature, audited, challenge burned
await page.click("#generate");
await page.waitForFunction(() => /^[0-9a-f]{64}$/.test(document.getElementById("pub").textContent));
const pub2 = await page.textContent("#pub");
check("a new key pair is different", pub2 !== pub);
await sleep(1100); await page.fill("#token", s1.token); await page.click("#load");
check("old token + new key: refused", (await result()).startsWith("Request failed"));
await sleep(200);
const d1 = denials();
check("failed browser proof is in the audit log (client.auth_failed, DENIED)", d1.some((r) => r[0] === "client.auth_failed" && r[1] === "DENIED" && r[2].includes("proof_invalid")), JSON.stringify(d1.slice(-3)));
check("audit log never contains token/nonce/signature", !JSON.stringify(d1).match(/client_[A-Za-z0-9_-]{20}|[0-9a-f]{64}/));

// 8. token bound to the new key works; then revocation closes it
const s2 = issue(pub2);
await page.fill("#token", s2.token); await page.click("#load");
check("new key + new bound token works", (await result()).includes("gateway-visible-memory"));
revoke(s2.id);
await page.click("#load");
await page.waitForFunction(() => document.getElementById("result").textContent.startsWith("Request failed"), null, { timeout: 5000 });
check("revoked session is refused immediately", true);

// 9. parallel clicks: only one request is in flight (button disabled) and results are not mixed
const s3 = issue(pub2);
await page.fill("#token", s3.token);
const before = requests.length;
await Promise.all([page.click("#load"), page.click("#load", { force: true }).catch(() => {})]);
out = await result();
check("double click yields one coherent result", out.includes("gateway-visible-memory"));
const nonces = requests.slice(before).filter((r) => r.headers["x-ahc-signature"]).map((r) => r.headers["x-ahc-nonce"]);
check("every signed request uses a fresh nonce (no nonce reuse across clicks)", new Set(nonces).size === nonces.length && nonces.length >= 1, nonces.join(","));

// 10. clear button wipes key + token + output
await page.click("#clear");
check("clear removes key, token and output", (await page.textContent("#pub")) === "" && (await page.inputValue("#token")) === "" && (await page.textContent("#result")) === "");

// 11. unbound (key-less) token: the page still demands a key when signing is on
const s4 = issue(null);
await page.fill("#token", s4.token); await page.click("#load");
check("signed mode without a generated key refuses to send the token", (await result()).startsWith("Request failed"));
check("audit hash chain still verifies", audit_ok());
check("no uncaught page errors / unexpected console errors", errors.length === 0, errors.join("|"));
await browser.close();
console.log(`\n${pass}/${pass + fail} checks passed`);
process.exit(fail ? 1 : 0);
