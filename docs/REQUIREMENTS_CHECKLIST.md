# Követelmény-ellenőrzés

Jelölések: ✅ megvalósítva és **futó teszttel** igazolva (service-/DB-réteg) · ⚠️ megvalósítva, de a bizonyíték részben hiányos
(lásd megjegyzés) · ❌ nem teljesül.

## Fontos előzetes megjegyzés a forrásanyagról
A feladatleírás szerint mellékelve volt a **Gemini backend-implementáció** és a **Meta AI biztonsági felülvizsgálata**.
Ezek a beszélgetésben **nem érkeztek meg**: kizárólag a feladatleírás (`attachment.txt`) volt elérhető. Ezért:
* a Gemini-kódot nem tudtam átvenni vagy összevetni – az implementáció **a nulláról, a ChatGPT 20 követelménye alapján** készült;
* a Meta AI javításait **nem tudtam integrálni és helyességüket sem ellenőrizni**. Az alábbi biztonsági védelmek a 20 követelményből
  és saját fenyegetés-elemzésből származnak. Ha a Meta-felülvizsgálat további tételeket tartalmaz, azokat a ChatGPT-nek kell
  ellenőriznie ehhez a kódhoz képest (kérem a szöveg újraküldését).

## A ChatGPT 20 kötelező követelménye

| # | Követelmény | Állapot | Megvalósítás | Bizonyíték (teszt) |
|---|---|---|---|---|
| 1 | Adatváltozás + audit azonos atomi tranzakcióban | ✅ | `db.write()` + `audit.append` a blokkon belül | `test_audit::test_data_change_and_audit_are_atomic` (audit hiba → adat, verzió, FTS is visszagördül) |
| 2 | Audit hash minden mezőt tartalmaz (`actor_type`, `session_id` is) | ✅ | `audit.compute_hash` | `test_hash_covers_actor_type/session_id/other_fields`; mutáció: kiszedve → bukik |
| 3 | Nincs globális, szálak közt megosztott kapcsolat | ✅ | `Database._connect()` műveletenként | `test_connections_are_not_shared_between_calls`, `test_parallel_writers_keep_audit_chain_valid` |
| 4 | Governance-besorolást a szerver ellenőrzi | ✅ | `security/governance.py::effective_class` (csak szigorítható) | `test_server_overrides_ai_classification` |
| 5 | AI-módosított, korábban emberi tartalom nem marad HUMAN_CONFIRMED | ✅ | `memory.update` → `AI_MODIFIED`; confirm csak HUMAN | `test_ai_edit_of_human_confirmed_memory_loses_confirmation` |
| 6 | Valódi verziótörténet | ✅ | `memory_versions`, `decision_versions` (append-only triggerek) | `test_real_version_history`, `test_happy_path_and_history` |
| 7 | Optimista zárolás `expected_version` | ✅ | ellenőrzés + `UPDATE … WHERE version=?` | `test_optimistic_locking`, `test_exactly_one_of_two_racing_updates_wins` |
| 8 | Állapotátmenetek explicit ellenőrzése | ✅ | `decisions.TRANSITIONS` + DB-trigger | `test_illegal_transitions_rejected`, `test_database_triggers_are_a_backstop` |
| 9 | Lezárt döntés nem éleszthető újra | ✅ | üres átmenetkészlet a lezárt állapotokra + trigger | `test_closed_decisions_cannot_be_reactivated` |
| 10 | Jogosultság minden olvasási és írási úton | ⚠️ | minden service-metódus `perm.clearance`-t hív | `test_new_actor_is_default_deny_everywhere` (18 útvonal), `test_clearance_hides_existence…`. **Az API-útvonalak élőben nem futottak** |
| 11 | AI nem módosíthatja a jogosultságait | ✅ | `admin._require_admin` (HUMAN), önmódosítás tiltva, `AI_FORBIDDEN` | `test_ai_cannot_modify_own_or_any_permissions`, `test_ai_can_never_hold_forbidden_permissions`, `test_human_cannot_modify_own_grants` |
| 12 | Jogosultságok alapból tiltók | ✅ | nincs grant-sor → `Forbidden` | `test_new_actor_is_default_deny_everywhere`; mutáció (default-allow) → 20 hiba |
| 13 | Export konzisztens, ellenőrizhető, visszaállítható | ⚠️ | export: egy tranzakció, `data_sha256`, audit horgony; visszaállítható forma: backup | `test_export_*`, `test_backup_verify_and_restore_roundtrip`. Az export **nem importálható** (nincs import) |
| 14 | Működő Backup és Restore tesztekkel | ✅ | `backup.py` (online backup API, manifest, SHA-256, integrity_check, audit-lánc ellenőrzés) | `test_backup_restore` (10 teszt: roundtrip, párhuzamos írás, manipulált/hibás archívum, újabb séma, használatban lévő DB, jogosultság) |
| 15 | Fájlvédelem Windows/Linux/macOS | ⚠️ | POSIX 0700/0600; Windows `icacls`; `doctor` ellenőrzés | POSIX: `test_posix_private_file_and_dir`, `test_database_and_wal_files_are_private`, valódi CLI-futás. **Windows: csak helyettesítővel; macOS: nem futtatva** |
| 16 | Hash-lánc nem „manipulációbiztos”; fenyegetési modell | ✅ | `docs/THREAT_MODEL.md`, a kód/CLI szövegei „tamper-evident” | dokumentáció |
| 17 | Tokenek biztonságosan; ne kerüljenek Gitbe | ✅ | `secrets.token_urlsafe(32)`, DB-ben csak hash, fájl 0600 az adatkönyvtárban, `.gitignore`, ZIP-titokellenőrzés | `test_tokens_are_random_and_prefixed`, `test_token_is_stored_only_as_hash`, CLI-teszt (token nincs a kimenetben) |
| 18 | Alapból csak localhost | ⚠️ | `DEFAULT_HOST=127.0.0.1`, `Settings` elutasít nem-loopbacket, Host-fejléc allowlist | `test_non_loopback_refused…`, `test_serve_refuses_remote_bind_without_flag`; mutáció bukik. **A Host-fejléc middleware élőben nem futott** |
| 19 | Elutasított műveletek auditja nem szivárogtat | ✅ | `audit.clean_detail` allow-list, csak okkód, a keresés szövege sosem kerül auditba | `test_denied_operation_is_audited_without_leaking_content`, `test_detail_allowlist_…` |
| 20 | Találati limit a jogosultságszűrés után | ✅ | clearance-szűrő és `LIMIT` ugyanabban az SQL-ben | `test_limit_applies_after_permission_filtering`; mutációk bukik |

## Elfogadott technológiai döntések
Python 3.11+ ✅ (3.11/3.12/3.13 futtatva) · FastAPI ⚠️ (megírva, nem futtatva) · Pydantic v2 ⚠️ (séma megírva, nem futtatva) ·
SQLite + WAL + FTS5 ✅ · verziózott SQL-migrációk ✅ · közvetlen sqlite3 ✅ · pytest ⚠️ (unittest-alapú tesztek; pytest nem futtatva) ·
moduláris monolit ✅ · platformfüggetlen REST API ⚠️ · Apache-2.0 ✅ (`LICENSE`) · külső AI/fizetős szolgáltatás nélkül ✅.

## Átadási csomag
Projektfájlok ✅ · README ✅ · LICENSE ✅ · pyproject ✅ · migrációk ✅ · API-implementáció ⚠️ (nem futtatva) · biztonsági/governance modulok ✅ ·
Memory CRUD ✅ · Search ✅ · Decision Registry ✅ · Audit ✅ · Backup/Restore ✅ · automatikus tesztek ✅ (API-tesztek kihagyva) ·
telepítési útmutató Win/Linux/macOS ✅ (csak Linux kipróbálva) · technikai döntések ✅ · ismert korlátok ✅ · ZIP ✅.
