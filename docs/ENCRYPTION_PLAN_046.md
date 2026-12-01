# Whole-database encryption: status and plan
**Status: NOT implemented.** The active SQLite database is plaintext (file mode 0600, WAL/SHM next to it).
Field-level encryption, 0600 permissions, encrypted exports/backups and the passphrase-wrapped device vault are *not* database encryption and are not described as such anywhere in this package.

## What I checked (this environment)
`import sqlcipher3` / `pysqlcipher3`: absent. `sqlcipher` binary and libsqlcipher: absent. `pip download sqlcipher3-binary`: refused (no network). Stock SQLite 3.53.1 has no cipher. A homemade page-level cipher or "decrypt to a temp file while running" would leave plaintext on disk and is **deliberately not offered**.

## Recommended implementation (needs a networked build)
1. `db.py::_connect` behind a `DatabaseAdapter` seam; SQLCipher adapter issues `PRAGMA key` before anything else and then `SELECT count(*) FROM sqlite_master` — a wrong key or a plaintext file must raise, never fall back (no silent downgrade; mode recorded in config and in a file header probe).
2. Key from the KeyStore layer (`security/keystore.py`): passphrase now; OS/hardware stores later. Never stored next to the database.
3. Create: `PRAGMA cipher_page_size`, `kdf_iter`, WAL on; `PRAGMA secure_delete` already on.
4. Migrate existing DB: backup → `sqlcipher_export()` into a new file → verify counts + audit chain → intent-journalled swap (reuse the 0.4.6 restore journal) → keep plaintext copy only until the operator confirms, then offer secure removal (L3: irreversible).
5. Rekey (`PRAGMA rekey`) under the maintenance lease; backups: `sqlite3.backup` between two keyed connections, archive stays encrypted.
6. WAL/shm and temp files: SQLCipher encrypts WAL pages; set `PRAGMA temp_store=MEMORY`.
7. Tests: wrong key, plaintext-file-with-key-configured, crash during export/swap, rekey interruption, backup/restore round trip, grep of raw file bytes for a canary string.
Decision level: adding a dependency = L2 (documented); deleting the plaintext original = L3.
