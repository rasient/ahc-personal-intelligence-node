# Security finding ledger (0.4.6)
Open items after 0.4.6 — severity, why it matters, mitigation, owner action.

| ID | Sev | Open issue | Mitigation today | Next step |
|---|---|---|---|---|
| F-01 | HIGH | DB not encrypted at rest | 0600 files; exports/backups encrypted; **use full-disk encryption** | SQLCipher adapter (plan: `ENCRYPTION_PLAN_046.md`) |
| F-06 | MEDIUM | Vault key only software-protected (file or passphrase); no OS/hardware store | `vault-protect`; honest `vault-status`/`doctor` | DPAPI/Keychain/Secret Service adapters with per-OS tests |
| F-08 | MEDIUM | Sync UI is raw JSON/typed strings (error-prone, not unsafe: confirmation still required) | explicit confirmation strings | guided GUI |
| F-10 | LOW | Unpinned dependencies / Docker base | none | lock file with hashes, digest-pinned base, build on a networked CI |
| F-11 | LOW | Paired peer can pin bundle version high-water marks | peer is owner-paired and revocable | record marks at accept time |
| F-12 | LOW | Imports duplicate, no update/delete sync | undo bundle | source→local mapping design |
| F-13 | LOW | One challenge per client session | session re-issue | per-session small pool |
| — | INFO | Audit anchor is local, not independent | `verify-audit` prints head hash for off-box storage | external timestamping |
| — | INFO | Real FastAPI not exercised in this build | shim + 285 tests | run suite on real FastAPI |
Fixed in 0.4.6: F-02, F-03, F-04, F-05, F-07 (see `AUDIT_045.md`).
