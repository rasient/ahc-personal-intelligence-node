# TEST 0.1.3 – tényleges futtatás

Környezet: Linux x86_64 konténer, Python 3.11.18 / 3.12.3 / 3.13.18, Node v22.23.5, Playwright + Chromium, pytest 9.1.1, starlette 1.7.0, uvicorn 0.54.0, pydantic 2.13.5, cryptography 50.0.1.
**NEM volt telepíthető (nincs hálózat): `fastapi`, `httpx`.** Nyers naplók: `docs/logs/`.

## Eredmények
| Csomag | Parancs | Eredmény | Napló |
|---|---|---|---|
| Teljes Python-suite (3.13) | `python -I -m pytest -rs -q tests` | **121 passed, 13 skipped**, 56 subtest passed | logs/pytest_py313.log |
| Python 3.12 (unittest discover; itt nincs starlette/pytest) | `unittest discover` | 134 teszt, 0 hiba, 0 bukás, 26 kihagyva | logs/unittest_py311_py312.log |
| Python 3.11 (unittest discover) | ugyanaz | 130 teszt, 0 bukás, **1 import-hiba**: `tests.test_v0122` – ebben az értelmezőben a `cryptography` `_cffi_backend` modulja hiányzik (környezeti, nem kódhiba; a 0.1.2.2-ben is fennállna) | logs/unittest_py311_py312.log |
| Frontend (Node `--test`) | `node --test tests/frontend/ui.test.mjs` | **15/15** | logs/frontend_node_test.log |
| Böngésző e2e (Playwright/Chromium, Starlette-harness) | `tests/browser/run_e2e.sh OUT` | **68/68** | logs/browser_e2e.log |

A 13 kihagyott teszt mind a `fastapi`/`httpx` hiánya miatt skip (10× `test_api.py`, 2× `test_v012.py`, 1× `test_v0122.py`): **nem futottak, tehát nem „zöldek”.**

## A 0.1.2.2 alap ellenőrzése (a megadott ZIP-en)
* SHA-256 (bemeneti ZIP): `617a2b74576c6691fe4321193108ec79ef2ce3e9165e241745fe8180bd8519a7`.
* A teljes `pytest` az eredeti ZIP-en **nem gyűjthető**: a `tests/test_v012.py` és `tests/test_v0122.py` feltétel nélkül importálja a `fastapi`-t ⇒ collection error. A futtatható részhalmaz (a két fájl nélkül): **79 passed + 56 subtest**.
* Az átadási dokumentum „105 teszt” állítása a **gyűjtött** tesztszámmal egyezik (0.1.2.2-vel: 92 passed + 13 skipped = 105 ebben a környezetben), de a 105 teljes zöld futása itt **nem reprodukálható** (fastapi hiányában 13 skip).
* 0.1.3-ban a két fájlt minimálisan módosítottuk (importvédelem: fastapi nélkül `SkipTest`), hogy a suite gyűjthető legyen; a tesztek tartalma változatlan.

## Eltérések az átadási összefoglaló és a kód között
1. A `docs/KNOWN_LIMITATIONS.md` és az `AI_HANDOFF.md` eleje a **0.1.0** állapotot írta le („nincs rate limit”, „nincs token-lejárat”, „nincs import”, „nincs purge”, „74 teszt”), a kód viszont ezeket már tartalmazza (rate limit, token-lejárat, import, purge). 0.1.3-ban ezeket frissítettük/megjelöltük.
2. A bejelentkezési útmutatás a „token a képernyőre íródik” volt volna a kézenfekvő olvasat; valójában az `owner.token` **fájlba** kerül (README helyesen). A UI ennek megfelelő súgót ad.
3. A „teljes 105 teszt zöld” állítás nem igazolható fastapi nélkül (lásd fent).
4. A valódi REST/FastAPI réteg továbbra sem futott élesben; ezt a 0.1.3 sem oldotta meg.

## Böngészős ellenőrzés tartalma (68 pont, kivonat)
login hibás/helyes tokennel; token nem kerül localStorage/süti/IndexedDB-be; SW-gyorsítótár csak `/ui/`; AI-szereplő létrehozás + jogok az UI-n; XSS-payload szövegként; verifikált tény bizonyíték nélkül tiltva; keresés; emberi jóváhagyás; szerkesztés ⇒ 2 verzió; döntés L1/L3; törlés → kuka → purge pontos begépeléssel; audit lánc ellenőrzés; export letöltés; manipulált export elutasítása a backend által; backup; nyelvváltás HU↔EN; sötét téma; 375 px mobil nézet; címkézett űrlapmezők; skip-link; kijelentkezés; opt-in sessionStorage; AI-szereplő nem látja az admin menüt és a backend 403-at ad; offline héj; 0 CSP-sértés, 0 JS-hiba, minden kérés azonos eredetű.
Képernyőképek: `docs/screenshots/`.

## Amit NEM teszteltünk
valódi FastAPI-réteg; httpx-alapú `TestClient`; Firefox/Safari/Edge; Windows/macOS/ARM; érintőképernyős eszköz; képernyőolvasó (NVDA/VoiceOver) és axe; 15 perces tétlenségi kijelentkezés; PWA-telepítés a böngésző „Telepítés” gombjával; nagy adatmennyiség (>2000 emlék) viselkedése; a UI-n keresztüli backup-restore (CLI-only).
