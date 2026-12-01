# Privacy and data-protection statement (0.4.6)
| Data | At rest | In transit | Note |
|---|---|---|---|
| Active database (memories, tasks, decisions, audit, tokens' hashes) | **plaintext SQLite** (0600). **Not encrypted.** | n/a | use full-disk encryption; see `ENCRYPTION_PLAN_046.md` |
| Backups (`.ahcbak`) | zip + SHA-256, **not encrypted** | — | encrypt with `encrypt-file` before moving off the machine |
| Exports / envelope files | passphrase-encrypted (AES-GCM) | — | |
| Device vault (sync keys) | 0600 file, or **passphrase-wrapped** (scrypt + AES-256-GCM) after `vault-protect` | — | software only, not hardware backed; no recovery if the passphrase is lost |
| Device identity, inbox payloads | sealed with the vault key | signed + AEAD packets, TLS 1.3 on private IPv4 only | |
| Bearer tokens | SHA-256 hash only | loopback HTTP | |
| External AI | **never called by 0.4.x workflows** (`external_calls=0` DB check); the older chat path needs three explicit gates | — | no personal data leaves the machine by default |
Soft delete is logical; purge removes from the active DB but not from old backups/WAL history guaranteed. The audit log stores ids, enums and counts only (allow-list), never free text.
No telemetry, no cloud service, no central store (AHC-ARCH-003).
