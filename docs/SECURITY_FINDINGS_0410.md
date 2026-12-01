# Findings (0.4.10)

| ID | Sev | Status | Description | Where | Test |
|---|---|---|---|---|---|
| F-A | HIGH | **FIXED** | Restoring an archive onto a device with no live database kept every token of the archive valid (the carry-over path only ran when a live DB existed). A stolen/old backup therefore restored working credentials on a fresh device. | `backup.py::_restore_backup` | `tests/test_v0410_restore.py::NewDeviceRestore` (3), mutation 4/4 killed (`logs/mutation_0410_restore.log`) |
| F-B | MEDIUM | **FIXED** | Restoring an archive from a *different lineage* over a live DB kept archive tokens that the live node never issued. | `backup.py::_carry_over_security_state` | `ForeignLineageArchive` |
| F-C | HIGH (accepted blocker) | OPEN | No whole-database encryption: SQLCipher not available, no network to obtain it. Data at rest in the SQLite file is plaintext (sensitive fields are individually encrypted by the vault; metadata, titles etc. are not). Policy adapter fails closed for non-sqlite modes. | `storage.py` | – |
| F-D | MEDIUM | OPEN | Runtime dependencies are not hash-pinned; no vulnerability scan was possible. | `requirements-runtime.txt` | – |
| F-E | MEDIUM | OPEN | No OS keystore adapters (DPAPI/Keychain/Secret Service/TPM). Only passphrase vault (scrypt+AES-GCM). Adapter code that does not exist is not claimed. | `security/keystore.py` | – |
| F-F | LOW | OPEN | Private-backup: 32 MiB cap, plaintext temp files during backup/restore, no secure erase. | `private_backup.py` | – |
| F-G | LOW | OPEN | Web client key is ephemeral (lost on reload), not hardware-protected. | `client_access.py` | e2e |
| F-H | LOW | OPEN | Bundle high-water marks recorded at receive time; imports create duplicates; no deletion sync. | `distributed.py`, `bundles.py` | – |
| F-I | INFO | OPEN | Real FastAPI never run (not installable offline); the test-only shim is what ran. | `tests/compat` | – |

No CRITICAL finding was identified. HIGH F-A fixed; HIGH F-C is an unresolvable environmental blocker and therefore blocks beta.
