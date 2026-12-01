# Technikai döntések

| # | Döntés | Indok |
|---|---|---|
| 1 | Kapcsolat/művelet, nincs megosztott kapcsolat | 3. követelmény; `check_same_thread` bekapcsolva marad |
| 2 | Írás: `BEGIN IMMEDIATE` | sorosítja az írókat → az audit lánc `last hash → append` lépése versenymentes |
| 3 | Audit az adatváltozással azonos tranzakcióban; elutasítás külön tranzakcióban | 1. követelmény; az elutasított művelet adata visszagördül, csak az okkód kerül auditba |
| 4 | Audit hash: JSON-lista minden mezőről + `hash_version` | 2. követelmény; verziózható formátum |
| 5 | Soft delete + `*_versions` append-only triggerekkel | 6. követelmény; valódi történet, törlés is verzió |
| 6 | Optimista zárolás: `expected_version` + `UPDATE … WHERE version=?` + rowcount | 7. követelmény; versenyhelyzetben is pontosan egy nyer (tesztelve) |
| 7 | Állapotgép a service-ben **és** DB-triggerekben | 8–9. követelmény; mélységi védelem |
| 8 | Governance: kategóriatábla (fail-closed) + kulcsszó-emelés, csak szigorítható | 4. követelmény; a heurisztika korlátja dokumentált |
| 9 | Jogosultság: `(actor, resource, action) → max_sensitivity`, nincs sor = tilt | 10–12. követelmény; `AI_FORBIDDEN` a DB-adattól függetlenül érvényes |
| 10 | Clearance feletti elem → 404 (maszkolt), valós ok az auditban | létezés ne szivárogjon |
| 11 | Keresés: a clearance-szűrő ugyanabban az SQL-ben mint a LIMIT | 20. követelmény |
| 12 | Backup: `sqlite3.Connection.backup()` + manifest (méret, SHA-256, audit head) + zip | 13–14. követelmény; futó szerver mellett is konzisztens |
| 13 | Restore csak offline CLI; ellenőrzés: tagok, méret, SHA, integrity_check, séma, audit lánc | támadási felület csökkentése; a régi DB megmarad |
| 14 | Export: egy tranzakció, jogosultság szerint szűrt, `data_sha256` + audit horgony | 13. követelmény; nem teljes fidelitású (az a backup) |
| 15 | Fájlvédelem: POSIX 0700/0600; Windows `icacls` | 15. követelmény |
| 16 | Token: `secrets.token_urlsafe(32)`, DB-ben SHA-256 | 17. követelmény; teljes entrópiájú titokhoz lassú KDF felesleges |
| 17 | Alapból 127.0.0.1 + Host-fejléc allowlist | 18. követelmény |
| 18 | Tesztek `unittest`-alapúak (pytest is futtatja) | a fejlesztői környezetben nem volt pytest; a `pytest` kompatibilitás **nem** lett kipróbálva |
| 19 | Függőségek: csak FastAPI, Pydantic, uvicorn (+dev: pytest, httpx) | minimális MVP |
| 20 | Szerviz-réteg külön a REST-től (`Node` kompozíciós gyökér) | a későbbi kliensek/IoT/robotika ne igényeljék a mag újraírását |

## 0.1.3 – UI döntések (önállóan hozott, indoklással; részletek: UI_013.md)
| # | Döntés | Indok |
|---|---|---|
| 21 | Vanilla ES-modulos PWA, `src/ahc_node/ui/`, a Python csomagból kiszolgálva `/ui/` alatt | egyszerű telepítés, kis erőforrás, nincs npm-ellátási lánc, azonos származás |
| 22 | A token csak memóriában; opcionálisan `sessionStorage` (lap bezárásáig); `localStorage`/süti/IndexedDB soha | követelmény: nincs tartós token a böngészőben |
| 23 | Bearer-fejléc, nincs süti ⇒ nincs CSRF-felület | a böngésző nem csatol automatikusan hitelesítőt |
| 24 | Szigorú CSP minden `/ui/` válaszon: `default-src 'none'`, nincs inline script/style | XSS elleni mélységi védelem |
| 25 | DOM-építés kizárólag `textContent`/szövegcsomóponttal; `innerHTML` tilos (teszt őrzi) | XSS |
| 26 | Service worker: csak a `/ui/` statikus héj; `/v1/*` soha, nem-GET és cross-origin soha | nincs személyes adat a gyorsítótárban |
| 27 | Statikus `/ui/` GET-ek nem fogyasztják az API-rate-limitet (a Host-ellenőrzés rájuk is érvényes) | egy oldalbetöltés ~25 fájl; különben a 120/perc keret elfogyna |
| 28 | Kuka az auditnaplóból, nincs új végpont | a CLI-/tulajdonos-korlátos műveletekhez nem készül jogosulatlan végpont |
| 29 | A felület a jogosultságokat csak *megjeleníti* (menü/gomb elrejtése); a backend az egyetlen hatóság | követelmény: ne kerülje meg a backend jogosultságait |
| 30 | Idle-timeout 15 perc ⇒ automatikus kijelentkezés | a memóriában tartott token élettartamának korlátozása |
| 31 | Tesztelés: Starlette-alapú, TEST-ONLY harness a valódi `Node` szolgáltatásrétegen + valódi `mount_ui` | a fastapi/httpx nem volt telepíthető; a harness NEM a valódi FastAPI réteg, driftet teszt őrzi |

---
## 0.4.0 – autonomous decisions (AHC-GOV-001 v2). None is marked human-confirmed. None needed L3.

| # | Decision | Level | Why / alternatives rejected |
|---|---|---|---|
| D-040-1 | Add migration 0009 only; do not touch 0001–0008 | L1 | applied migrations are checksum-pinned; additive keeps data safe |
| D-040-2 | New permission resource `task` (read/write/confirm); `task:confirm` AI-forbidden | L2 | reuses default-deny model; adds a permission but only to the existing owner and in a *restrictive* direction (AI cannot confirm); no expansion of AI rights |
| D-040-3 | AI-created or AI-suggested tasks are proposals; cannot start/complete until a human confirms | L2 | mirrors memory handling; alternative "AI tasks are normal" rejected (would let AI create work as if human-approved) |
| D-040-4 | Generic `links` table with plain-id endpoints (no FK) | L1 | purge of a memory must not be blocked or break links; visibility resolved per read |
| D-040-5 | Decision intelligence adds material and a **non-blocking** readiness summary; approval rules unchanged | L2 | making reviews mandatory would change governance semantics (L3 territory) |
| D-040-6 | Multi-AI workflows: owner-only, local adapters only, `external_calls=0` enforced by a DB CHECK, daily budget | L2 | satisfies "local priority, no automatic paid calls, no external transfer" by construction |
| D-040-7 | Divergent AI opinions are stored per role and never merged; synthesizer output is just another proposal | L1 | requirement: preserve divergent opinions |
| D-040-8 | Records derived from memory require a HUMAN_CONFIRMED source | L2 | prevents laundering an AI claim into a decision/task |
| D-040-9 | Contradiction detection is a deterministic heuristic, candidates only | L1 | no model dependency, no cost; semantic version listed as next step |
| D-040-10 | Dashboard = one read-only aggregate endpoint with per-section clearance | L1 | one round trip (rate limit 120/min), least privilege per section |
| D-040-11 | `/docs`, `/redoc`, `/openapi.json` disabled | L1 | reduces unauthenticated surface; contract documented in API.md |
| D-040-12 | Tests run against the real `app.py` (test-only FastAPI shim when FastAPI is missing); the hand-written Starlette mirror was deleted | L1 | a second copy of the API could drift silently |
| D-040-13 | Task/project/decision sync is **not** implemented; documented | L2 | needs conflict + replay design on the signed packet format; a fake would be worse |
| D-040-14 | Dockerfile left unchanged and documented as unvalidated | L1 | cannot be built or run here; unverified changes would be a claim without evidence |

## 0.4.6 – autonomous decisions (AHC-GOV-001 v2). None is marked human-confirmed. None needed L3.
| # | Decision | Level | Why / alternatives rejected |
|---|---|---|---|
| D-046-1 | Name the result 0.4.6 (developer preview), not 0.5.0 Beta | L1 | beta conditions unmet (`BETA_ASSESSMENT_046.md`) |
| D-046-2 | Remove test duplication by fixtures (setup-only base classes), not by deleting tests | L1 | 236 distinct bodies kept; no coverage loss |
| D-046-3 | Restore carries revocations/disables over and only narrows grants; owner re-issues the token by CLI | L2 | closes a credential-revival hole; alternative "restore everything" re-opens it; alternative "also keep live tokens" is more convenient but trusts the live DB the operator is replacing |
| D-046-4 | Restore uses an intent journal with roll-forward only (never roll-back) | L2 | deterministic; operator asked for the restore; the pre-restore copy remains |
| D-046-5 | Crash hook `backup._crash_point` is a no-op function replaced only inside test subprocesses | L1 | no environment switch in production code |
| D-046-6 | Failed client proof burns its challenge; failures audited with reason codes, rate-limited 1/s | L1 | brute force against a live nonce; audit flooding |
| D-046-7 | Passphrase-wrapped vault via scrypt (stdlib) + AES-GCM; env/file passphrase; fail-closed both ways | L2 | no new dependency; OS stores not claimed |
| D-046-8 | No home-made DB encryption; documented plan instead | L2 | plaintext-on-disk workarounds would be misleading |
| D-046-9 | Did not build the Web Crypto client or the guided sync GUI | L1 | out of verifiable scope in this session; listed as next steps |
