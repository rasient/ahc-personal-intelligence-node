# Ismert korlátok és nem ellenőrzött részek

> **0.4.0:** az irányadó, aktuális lista: [KNOWN_ISSUES_040.md](KNOWN_ISSUES_040.md). Az alábbi szakaszok történeti állapotot írnak le (0.1.3 és korábbi), részben elavultak.

## 0.1.3 – aktuális állapot (ez a rész az irányadó; az alatta lévő 0.1.0-s lista részben **elavult**)
**Fejlesztői előnézet, nem éles használatra kész.**
* **A valódi FastAPI-réteg (`api/app.py`) ebben a környezetben nem futott** (fastapi/httpx nem telepíthető). A UI böngészőtesztjei egy Starlette-alapú, TEST-ONLY harnessen futottak (valódi `Node` szolgáltatásréteg + valódi `mount_ui`). Első teendő egy hálózattal rendelkező gépen: `pip install -e ".[dev]" && pytest` – a 13 kihagyott teszt ekkor lefut; várható apró eltérések a harness és a valódi app között.
* Az aktív SQLite-adatbázis **nincs teljesen titkosítva** (csak a CLI-s fájlboríték titkosít exportot/mentést). Használj lemeztitkosítást.
* A **logikai törlés nem garantálja a fizikai törlést**; a purge az aktív DB-ből töröl, de a lemezről/WAL-ból/régi mentésekből nem garantált.
* A régi mentések tartalmazhatnak törölt adatot.
* Döntések és történeti verziók **importja nincs** (az import csak memóriákat fogad, ellenőrizetlenként, AI_PROPOSED-ként).
* Az audit-horgony **nem független, nem digitálisan hitelesített**; a hash-lánc manipulációt jelez, nem akadályoz.
* Restore: összeomlás-biztonság és kizárólagos hozzáférés további munkát igényel; a restore CLI-only.
* **Nincs TLS**, nincs teljes kérésméret-korlát; a távoli elérés tiltott.
* AI-adapterek nincsenek; nincs eszközök közötti szinkron.
* Windows / macOS / ARM nincs ellenőrizve; a UI-t csak Chromiumban, Linuxon próbáltuk.
* **UI-specifikus**: a kuka az auditnaplóból épül (nincs „törölt elemek” végpont), `audit:read` kell hozzá, törölt elem nem állítható vissza; a „megerősítésre vár” lista kliensoldali szűrés (max. 2000 emlék); a dashboard számlálói legfeljebb 1000 elemig számolnak („1000+”); nincs szerveroldali szűrés/rendezés a listákon; az import max. 100 emlék/fájl; az `AI` szereplő jogainak szerkesztésénél a felület csak elrejti a tiltott párokat (a backend a tényleges hatóság); a UI csak egyszerre egy bejelentkezett szereplőt kezel; a 15 perces tétlenségi időkorlát nincs automatizáltan tesztelve; nincs független akadálymentességi audit; a PWA „telepítés” a böngészőtől függ, nem lett külön tesztelve.
* A `sessionStorage`-ba mentés (opt-in) a lapon futó bármely kód számára olvasható; alapból ki van kapcsolva.

---
## (Elavult, 0.1.0-s állapot – megtartva a történeti követhetőségért)

## Nem ellenőrzött (a fejlesztői környezetben nem volt rá lehetőség)
1. **A REST API élőben nem futott.** A FastAPI/Pydantic/uvicorn/httpx/pytest nem volt telepíthető (nincs hálózat).
   Az `api/` kód lefordul és statikusan ellenőrzött (ruff), a 10 API-teszt (`tests/test_api.py`) megírt, de **kihagyva**
   (`skipped`), tehát sosem futott. Az első feladat: `pip install -e ".[dev]"` és `pytest` — várható, hogy 1–2 apróbb
   hiba előkerül (pl. FastAPI-verzióspecifikus viselkedés a middleware/exception handler körül).
2. **Windows és macOS:** semmi nem lett kipróbálva. A Windows ACL-kezelés (`icacls`) csak egy helyettesítővel van tesztelve.
3. **ARM:** nem próbáltuk (a kód tiszta Python + `sqlite3`).
4. **pytest:** a tesztek `unittest.TestCase`-ek; pytest alatt való futásuk nem lett kipróbálva (várhatóan működik).
5. **Python 3.11/3.12/3.13 Linux x86_64** alatt a 74 nem-API teszt lefutott (lásd TEST_REPORT.md).

## Tervezési korlátok
* **Hash-lánc ≠ manipulációbiztos** (THREAT_MODEL.md); a csonkítás csak külső horgonnyal észlelhető.
* **Governance heurisztika:** kategória + kulcsszó alapú, szemantikai megértés nélkül; a nem listázott kategória HUMAN_REQUIRED (fail-closed, ami sok emberi jóváhagyást jelenthet).
* **Nincs TLS, nincs rate limit, nincs titkosítás nyugalmi állapotban.**
* **Egy tulajdonos (`owner`)** a modell; többfelhasználós/szervezeti használat nem cél ebben a csomagban.
* **Token-visszavonás azonnali, de nincs lejárat** (nincs TTL).
* **Restore visszahatása:** a mentés után kiadott tokenek/grantok elvesznek; a restore nem része az API-nak.
* **Export nem importálható** (nincs import végpont); a visszaállítható forma a backup.
* **Keresés:** egyszerű AND + prefix a legutolsó szóra; nincs ragozás-/szinonimakezelés, magyar nyelvi elemző sincs (a `unicode61 remove_diacritics` ékezetfüggetlenséget ad).
* **Memória tartalom max. 100 000 karakter**, címke max. 20 db; ezek kényelmi határok.
* **`audit_log.detail` allow-list:** új audit-mezőkhöz a `ALLOWED_DETAIL_KEYS`-t bővíteni kell.
* **Csak soft delete:** a tartalom a `memory_versions`-ben megmarad (jogos törlési kérelemhez külön, auditált „purge” kell — nincs).
* **Ekvivalens mutáns:** a `write_private_file` `fchmod` sora redundáns a `protect_file`-lal, ezért annak törlése nem bukik a teszten.

## Kimaradt (szándékosan, MVP-n kívül)
Frontend, AI-adapterek, decentralizált szinkronizáció, IoT/robotika/AR-VR/BCI integrációk (a `Node` szolgáltatásréteg
tranzakciófüggetlen belépési pont, így ezek később a mag újraírása nélkül építhetők).
