# Tesztjelentés

Futtatás ideje: 2026-11-28 13:11 (a jelentést a csomag elkészítésekor generált szkript állította elő a tényleges futtatásokból).
Környezet: Linux x86_64, kernel 6.18.44-fc-v880. **Csak Linux x86_64.**
Parancs: `PYTHONPATH=src python -X dev -W error::ResourceWarning -m unittest discover -s tests -t . -v`
(`ResourceWarning`-ot hibaként kezeli, így a lezáratlan SQLite-kapcsolatok is elbuknának.)

## Eredmény Python-verziónként

| Python | Összes | Lefutott | Kihagyott | Idő (s) | Eredmény |
|---|---|---|---|---|---|
| Python 3.11.18 | 84 | 74 | 10 | 4.254 | OK |
| Python 3.12.3 | 84 | 74 | 10 | 4.341 | OK |
| Python 3.13.18 | 84 | 74 | 10 | 4.063 | OK |

## Modulonként (Python 3.13)

| Modul | OK | Kihagyva | Egyéb |
|---|---|---|---|
| `tests.test_api` | 0 | 10 | 0 |
| `tests.test_audit` | 10 | 0 | 0 |
| `tests.test_backup_restore` | 10 | 0 | 0 |
| `tests.test_concurrency_and_cli` | 4 | 0 | 0 |
| `tests.test_db_and_migrations` | 5 | 0 | 0 |
| `tests.test_decisions` | 8 | 0 | 0 |
| `tests.test_export` | 2 | 0 | 0 |
| `tests.test_memory` | 12 | 0 | 0 |
| `tests.test_permissions` | 10 | 0 | 0 |
| `tests.test_platform_and_config` | 8 | 0 | 0 |

## Mi nem futott le (kihagyva)

A kihagyott tesztek mind a `tests/test_api.py` tesztjei (10 db): a `fastapi`, `httpx`, `pydantic` csomag nem volt
telepíthető a környezetben (nincs hálózat), ezért a **REST API-réteg élő tesztje elmaradt**. Skip-okok:
```
fastapi/httpx/pydantic are not installed
```
Ez azt jelenti, hogy a HTTP-útvonalak, a Pydantic-sémák, a middleware (Host-ellenőrzés, no-store), a hibatérképezés és a
FastAPI-függőségek (auth) **nincsenek futtatással ellenőrizve**. A mögöttes logika (a service-réteg) ugyanazokkal a
forgatókönyvekkel igen.

## Egyéb ellenőrzések
* **Statikus elemzés:** `ruff check --select F,E9,B` – nincs hibás név/szintaxis; egy kozmetikai `B007` marad a tesztekben.
* **Mutációs próba (kézi):** 15 szándékos hiba (R2, R4, R5, R7, R9, R10/R12, R11 ×2, R14, R15, R18, R19, R20 ×2, nem-IMMEDIATE írás)
  – 14-et a tesztcsomag elkapott; az R15-ös mutáns ekvivalens (redundáns `fchmod`), lásd KNOWN_LIMITATIONS.md.
* **Valódi CLI-folyamat alprocesszként:** `init` → `doctor` → `verify-audit` → `backup` → `verify-backup` → `serve` (hiányzó függőségnél
  barátságos hiba, kilépési kód 3; `--host 0.0.0.0` `--allow-remote` nélkül elutasítva). A token fájl 0600, a könyvtár 0700.
* **Windows / macOS / ARM:** nem futtatva.
