# Backup / restore (0.4.10)
- Restore uses a roll-forward intent journal; crash recovery tested by killing a subprocess at injected points (process crash only; power loss untested).
- **New device (no live DB):** all tokens from the archive are revoked on restore; actors/grants are kept; run `ahc-node reset-owner-token` to regain access. (Fix F-A)
- **Existing DB:** live tokens/revocations are carried over; archive tokens unknown to the live DB (foreign lineage) are revoked. (Fix F-B)
- Client sessions/challenges are not restored as valid; audit chain re-verified after restore.
- Wrong password / corrupt private backup: rejected (existing tests). Temp plaintext files and no secure erase: see KNOWN_ISSUES.
