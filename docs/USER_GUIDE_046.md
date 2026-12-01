# User guide (0.4.6) — short
Install and first run: `docs/INSTALL_USAGE_040.md` (unchanged). Web UI: `http://127.0.0.1:8765/ui/` (HU/EN, light/dark, keyboard friendly). Daily use: Dashboard → create memories/tasks/decisions; AI output always arrives as a *proposal* that you confirm or reject in **Review**.
New in 0.4.6 (command line):
* `ahc-node vault-status` — what protects your sync keys (honest: nothing is hardware backed).
* `AHC_VAULT_PASSPHRASE_FILE=/path/to/private-file ahc-node vault-protect` — wrap the vault with a passphrase (≥ 12 chars). Keep the passphrase: there is no recovery. Start the node with the same variable afterwards; without it the vault refuses to open.
* `ahc-node doctor` — also reports a pending interrupted restore and the (absent) database encryption.
* `ahc-node restore FILE --yes` then `ahc-node reset-owner-token` — see `RESTORE_046.md`. If a restore was interrupted, `ahc-node init` finishes it.
Privacy: read `PRIVACY_046.md` before storing sensitive data.
