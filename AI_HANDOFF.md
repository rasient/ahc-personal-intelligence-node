# AI_HANDOFF – AHC 0.4.6 (audit + hardening of 0.4.5)

**Irányadó rész.** Kiindulás: ahc-node-0.4.5.zip (SHA-256 ellenőrizve). Eredmény: **0.4.6 fejlesztői előnézet, nem Béta.**

## Mit végeztem
Független audit (docs/AUDIT_045.md), javítások F-02…F-05, F-07, új opcionális jelszavas vault (F-06 részben). Teszt: docs/TEST_046.md, naplók docs/logs/. Döntések: docs/DECISIONS.md D-046-1…9 (mind L1/L2, egyik sem emberileg megerősített).

## Amit nem igazoltam / nem csináltam
Valódi FastAPI futtatás; adatbázis-titkosítás (docs/ENCRYPTION_PLAN_046.md); OS/hardveres kulcstár; Web Crypto/WebAuthn kliens; grafikus szinkronkezelő; Windows/macOS/ARM/mobil/Docker/Firefox/Safari; áramkimaradás-teszt restore-ra.

## Szabályok, amiket ne lazíts
Fail-closed vault (nincs csendes visszaesés), restore csak szűkíthet jogosultságot, függő restore-intent blokkol minden DB-hozzáférést, kliens-hitelesítési hibák auditálása, AI nem erősítheti meg saját javaslatát, `external_calls=0`, loopback-only.

## Következő lépések (prioritás)
1) valódi FastAPI + CI mátrix (Linux/Windows/macOS/ARM); 2) SQLCipher adapter; 3) OS kulcstár adapterek; 4) grafikus szinkron UI + böngészős tesztek; 5) Web Crypto kliens; 6) függőségek lockolása, Docker build.

---
# AI_HANDOFF – AHC 0.4.0 (Personal Intelligence Integration)

**Irányadó rész. Az alatta lévő (0.1.3-as és régebbi) szövegek történeti okból maradtak, részben elavultak.**

## 0. Állapot
Kiindulás: ahc-node-0.3.4.zip (SHA-256 ellenőrizve). Hozzáadva: migráció 0009, TaskService, LinkService (+kontradikció), DecisionIntelService, DashboardService, `workflows.py`, ~26 végpont, UI nézetek (tasks, projects, intel, links, contra, új dashboard), HU/EN fordítások. Verzió 0.4.0.

## 1. Mit igazoltunk (docs/TEST_040.md, docs/logs/)
pytest 3.13: 258 passed + 56 subtests; unittest 255 OK; Node 22/22; e2e 68/68 és 72/72; mutációs próba 26/26 elpusztítva (5 a kiegészítő tesztek után). 3.11/3.12 csak részleges (környezeti hiányok).

## 2. Amit NEM igazoltunk
Valódi FastAPI (shim futott), Docker build, Windows/macOS/ARM/mobil, Firefox/Safari, valódi helyi modell, task/döntés szinkron (nincs), DB-titkosítás (nincs), restore összeomlás-teszt. Első teendő hálózattal: `pip install -e ".[dev]" && pytest -q`, majd e2e valódi FastAPI-n.

## 3. Hol mi van
Audit: docs/AUDIT_034.md · Biztonság: docs/SECURITY_040.md · Architektúra: docs/ARCHITECTURE_040.md · API: docs/API.md · Döntések: docs/DECISIONS.md (D-040-1…14, mind L1/L2, egyik sem „emberileg megerősített") · Következő lépések: docs/NEXT_STEPS_040.md.

## 4. Szabályok, amiket ne lazíts
`task:confirm` AI-nak tiltott; AI-feladat javaslat; derive csak HUMAN_CONFIRMED forrásból; delegálás csak owner, csak helyi, `external_calls=0` (DB CHECK); audit részletekben nincs szabad szöveg; `/docs` tiltva; távoli elérés tiltva. Ezek bővítése L3 (emberi jóváhagyás).

---
# AI_HANDOFF – AHC 0.1.3 (Universal Human Interface)

**Irányadó rész. Az alatta lévő, 0.1.0-s szöveg részben elavult (megtartva történeti okból).**

## 0. 0.1.3 – állapot egy bekezdésben
A 0.1.2.2 ZIP-ből kiindulva hozzáadtunk egy függőségmentes, kétnyelvű (HU/EN), reszponzív, PWA webes felületet (`src/ahc_node/ui/`, `src/ahc_node/ui.py`), amelyet
`ahc-node serve` ugyanazon a porton, `/ui/` alatt szolgál ki. Backend-változás: `mount_ui(app)` + a statikus `/ui/` GET-ek mentesítése az API-rate-limit alól; verzió 0.1.3; **nincs új végpont, nincs migráció**.
Fejlesztői előnézet, nem éles.

## 0.1 Mit igazoltunk ténylegesen (lásd docs/TEST_013.md, docs/logs/)
* pytest (3.13): 121 passed, 13 skipped; unittest 3.12: 0 hiba (26 skip); Node frontend: 15/15; böngészős e2e (Chromium): 68/68.
* **A 13 skip mind a fastapi/httpx hiánya miatt van → a valódi FastAPI réteg (`api/app.py`) NEM futott.** Ez az első dolog, amit hálózattal rendelkező gépen le kell futtatni: `pip install -e ".[dev]" && pytest -q`.
* A böngészőtesztek egy **TEST-ONLY Starlette-harnessen** (`tests/harness/`) futottak: valódi `Node` szolgáltatásréteg + valódi `mount_ui`, de *tükrözött* útvonaltábla (drift ellen: `tests/test_v013_ui.py::HarnessDrift`). Ne szállítsd szerverként.
* Python 3.11 alatt a `tests.test_v0122` import-hibás ebben a környezetben (hibás `cryptography`/`_cffi_backend` az adott értelmezőben) – környezeti.

## 0.2 Eltérések az előző átadás és a kód között (dokumentálva)
1. „105 teszt”: a gyűjtött szám egyezik (92 passed + 13 skipped), a teljes zöld futás fastapi nélkül nem reprodukálható; a `test_v012/test_v0122` a 0.1.2.2-ben fastapi nélkül még gyűjtési hibát is adott (0.1.3: skip).
2. A régi KNOWN_LIMITATIONS/AI_HANDOFF a 0.1.0-t írta le (nincs rate limit/lejárat/import/purge) – a kód ezeket már tartalmazza.
3. Belépési token: az `owner.token` fájlban van (nem a konzolon).

## 0.3 Hol mi van
| Terület | Hely |
|---|---|
| UI forrás | `src/ahc_node/ui/` (`index.html`, `app.css`, `sw.js`, `manifest.webmanifest`, `js/*.js`, `js/views/*.js`, `js/i18n/{hu,en}.js`) |
| Kiszolgálás | `src/ahc_node/ui.py` (explicit fájl-engedélylista, CSP) |
| Tesztek | `tests/test_v013_ui.py`, `tests/frontend/ui.test.mjs`, `tests/browser/{e2e.mjs,run_e2e.sh}`, `tests/harness/` |
| Dokumentáció | `docs/UI_013.md`, `docs/SECURITY_013.md`, `docs/TEST_013.md`, `docs/DECISIONS.md` (21–31), `docs/KNOWN_LIMITATIONS.md`, `CHANGELOG.md` |

## 0.4 UI-invariánsok (ne törd el)
* Nincs `innerHTML`/`eval`; a token csak memóriában (opt-in: sessionStorage); a SW soha nem gyorsítótáraz `/v1/*`-ot; CSP szigorú; minden hívás `/v1` (a `api.js` megtagadja a más útvonalat). A Node-tesztek ezt forráslinttel őrzik.
* Az UI csak megjelenít: a jogosultság/irányítási szint a szerveré. Új CLI-korlátos művelethez soha ne készíts UI-végpontot.
* Új nyelv: új `js/i18n/xx.js` + `LANGS` bejegyzés; a teszt kulcs-egyezést ellenőriz.
* Új UI-fájl ⇒ vedd fel a `sw.js` SHELL listájába és a `pyproject.toml` package-data mintái alá (teszt őrzi).

## 0.5 Következő lépések (javasolt sorrend)
1. Valódi FastAPI-futtatás + a 13 skip lefuttatása; harness/app eltérések javítása.
2. Böngészőteszt a valódi appon (az e2e `BASE_URL`-t kap: elég a szervert cserélni).
3. Szerveroldali listaszűrés (megerősítésre váró, törölt elemek) – **külön, jóváhagyott végpontként** (L3: új API-felület).
4. TLS-lezárás, kérésméret-korlát, aktív DB titkosítása, restore összeomlás-biztonsága, döntés/történet import, audit-horgony hitelesítése.
5. Axe/képernyőolvasós akadálymentességi audit; Firefox/Safari/Windows/macOS ellenőrzés.

---
# AI_HANDOFF – AHC Personal Intelligence Node 0.1

Ez a fájl a következő AI-nak (ChatGPT integrátor / ellenőr) szól. Cél: pontosan megérteni, mi kész, mi igazolt, mi nem.

## 1. Egy mondatban
Futtatható, tesztelt **service-réteg + SQLite-adatbázis + audit + backup/restore + CLI**; a **REST API** (FastAPI) megírt, de
**élőben soha nem futott**, mert a környezetben a FastAPI/Pydantic/uvicorn/pytest nem volt telepíthető.

## 2. Ami NEM volt meg (kérem ellenőrizni!)
* A feladat szerint mellékelt **Gemini-implementáció** és **Meta AI biztonsági felülvizsgálat** nem érkezett meg, csak a feladatleírás.
  A kód ezért a nulláról, a ChatGPT 20 követelményéből készült. A Meta-tételeket **nem** integráltam és **nem** ellenőriztem.
* Nincs Windows/macOS/ARM környezet; ott semmi sem lett futtatva.
* Ennek a munkamenetnek a közepén a munkakönyvtár elveszett (környezet-újraindulás); a teljes projekt a beszélgetésből újra lett építve,
  a javításokkal együtt, és az újraépítés *után* futtattam az összes alábbi ellenőrzést.

## 3. Először ezt futtasd
```bash
pip install -e ".[dev]"
pytest -q                      # várhatóan 84 teszt; ebből 10 az API (eddig sosem futott)
ahc-node init && ahc-node serve && curl http://127.0.0.1:8765/v1/health
```
Ha az API-tesztek buknak, az valószínűleg az `api/app.py` vagy `api/schemas.py` hibája (a service-réteg 74 tesztje zöld).
Gyanús pontok: FastAPI-verziófüggő `Annotated[..., Path(pattern=...)]`; `@app.middleware("http")` + `exception_handler(Exception)` együttműködése;
`Query(ge=1)` kötelező paraméter (DELETE `expected_version`); a Host-fejléc feldolgozása (`[::1]:port`).

## 4. Igazolt állapot (tényleges futtatás)
* `python -X dev -W error::ResourceWarning -m unittest discover -s tests -t .` → **74 lefutott, 10 kihagyott, 0 hiba**, Python **3.11.18, 3.12.3, 3.13.18**, Linux x86_64. Részletek: `docs/TEST_REPORT.md`.
* `ruff check --select F,E9,B`: tiszta (egy kozmetikai B007 a tesztekben).
* Kézi mutációs próba: 14/15 elbukott a teszteken, a 15. ekvivalens mutáns.
* Alprocesszes CLI-folyamat: `init, doctor, verify-audit, backup, verify-backup, serve` – helyes.

## 5. Architektúra (rövid)
```
CLI (cli.py) ─┐
REST (api/) ──┼─> Node (node.py) ─> services/{memory,decisions,admin,audit_service,export,backup_service}
              │                         │ perm.clearance()  security/{permissions,governance}
              │                         └ Database.write()/read() ─> SQLite (WAL, FTS5) + audit.append (azonos tranzakció)
```
* `db.py`: műveletenként új kapcsolat; írás `BEGIN IMMEDIATE`; olvasás deferred tranzakció (konzisztens pillanatkép).
* `services/base.py::_guard`: `Forbidden` esetén az eredeti tranzakció visszagördül, majd **külön** tranzakcióban auditálja az elutasítást (csak okkód); `masked=True` → 404.
* `migrations/0001–0004`: identitás/grantok, audit, memória+FTS+verziók, döntések+verziók (triggerekkel). Az alkalmazott migráció checksumja ellenőrzött; ne szerkessz alkalmazott migrációt, adj újat.
* Jogosultság: `(actor, resource, action) → max_sensitivity (0..3)`; nincs sor = tilt; `AI_FORBIDDEN = {admin:manage, memory:confirm, backup:create}`.
* Governance: `effective_class = max(szerver, kliens-kérés, tárolt)`; kategóriatábla fail-closed.

## 6. Kulcs-invariánsok (ne törd el)
1. Adatváltozás és `audit.append` **ugyanabban** a `db.write()` blokkban.
2. Új tartalmi mező → `ALLOWED_DETAIL_KEYS` csak akkor, ha nem lehet felhasználói tartalom.
3. Soha ne logolj/auditálj címet, tartalmat, keresőszöveget, tokent.
4. Governance-osztály csak nőhet; AI nem csökkenthet érzékenységet; AI-szerkesztés → `AI_MODIFIED`.
5. A keresés clearance-szűrője ugyanabban az SQL-ben van, mint a `LIMIT`.
6. Restore kizárólag offline CLI.
7. Az audit lánc „tamper-evident”, soha ne nevezd „tamper-proof”-nak.

## 7. Ismert hiányok / következő lépések (prioritás szerint)
1. Az API-tesztek futtatása és javítása (lásd 3.).
2. Windows/macOS próba; `icacls` tényleges hatásának ellenőrzése.
3. A hiányzó Meta AI felülvizsgálat tételenkénti összevetése a kóddal.
4. Export-import (jelenleg csak backup állítható vissza), külső audit-horgony (aláírás/időbélyeg), TLS-proxy útmutató, token-lejárat.
5. `pytest` futtatása (a tesztek `unittest`-alapúak).
Részletek: `docs/KNOWN_LIMITATIONS.md`, `docs/THREAT_MODEL.md`, `docs/REQUIREMENTS_CHECKLIST.md`.

## 8. Fájltérkép
`src/ahc_node/` – kód · `src/ahc_node/migrations/` – SQL · `tests/` – 10 modul, `helpers.NodeTestCase` (új temp adatkönyvtár tesztenként) ·
`docs/` – INSTALL, API, THREAT_MODEL, DECISIONS, KNOWN_LIMITATIONS, REQUIREMENTS_CHECKLIST, TEST_REPORT · `LICENSE` (Apache-2.0) · `pyproject.toml`.
Adat/token **soha** nem kerül a repóba (`.gitignore`, az adatkönyvtár a forráson kívül van).

## 0.1.1 integration
See docs/INTEGRATION_011.md and CHANGELOG.md. Previous reports below describe 0.1.0.

## 0.2.0 handoff
See docs/AI_020.md and TEST_020 logs. Live inference and browser integration remain unverified.

## 0.2.1
See docs/AI_021.md and docs/TEST_021*.log for current implementation and limitations.

## 0.2.2 handoff
See docs/AI_022.md and TEST_022 logs. No live model or browser validation.

## 0.2.3 handoff
See docs/VALIDATION_023.md and TEST_023 logs for verified results and blockers.

## 0.3.0 handoff
See docs/DISTRIBUTED_030.md and TEST_030 logs. Next: secure key storage, inbox lifecycle, restore-safe replay state, device UI, then authenticated transport and conflict merge.

## 0.3.1 handoff
See docs/DISTRIBUTED_031.md and TEST_031 logs. Next: independent security review, OS key vault, encrypted inbox, browser and physical-device validation before network exposure.

Current handoff: 0.3.1.1; see docs/HARDENING_0311.md and TEST_0311.log.

0.3.3: 213 Python tests, 56 subtests, 15 JS. See docs/RELIABILITY_033.md for limitations.

0.3.4: see docs/PLATFORM_034.md for implemented vs unvalidated platform support.

## 0.4.1 handoff
See docs/RELIABILITY_041.md; next: distributed records and remaining security validation.

## 0.4.2 handoff
See docs/DISTRIBUTED_042.md for protocol and limitations.

## 0.4.3 handoff
Private TLS client gateway, migration 0012, scoped sessions, restore revocation. See docs/CLIENT_ACCESS_043.md and TEST_043 logs. No physical platform or browser E2E validation.

0.4.5: 381 Python tests (includes inherited duplicate collections), 56 subtests, 22 JS. Two new targeted cases. See docs/PRIVACY_045.md.

0.4.7: see docs/STORAGE_047.md and TEST_047 logs. SQLCipher and OS keystores remain open.

0.4.8: see docs/UX_048.md; full database encryption and browser E2E remain open.


## Development program r2 addendum (read first)
* Start: `python development/run.py status`, then `python development/run.py run`. Docs: docs/ORCHESTRATOR.md, docs/ORCHESTRATOR_KNOWN_LIMITS.md, docs/NEXT_TASKS.md.
* The orchestrator, plan, measure scripts and security code are PROTECTED paths: change them only with a human L3 approval (`approve <task>+protected`). Do not weaken tests; do not hand-edit `.ahc-development/`.
* Statuses in plan.json are not stored in the plan: they live in `.ahc-development/state.db` (git-ignored). Reports from earlier AIs are not evidence; only orchestrator evidence counts.
* Environment blockers are facts (no SQLCipher, Docker daemon, real FastAPI, native keystores, remote CI). Resolve them on the Windows 11 machine, then re-run: blocked tasks unblock automatically when the probe sees the capability.
