# Backup and restore guide (0.4.6)

```
ahc-node backup                         # verified .ahcbak (SQLite online backup + manifest + SHA-256)
ahc-node verify-backup FILE             # no restore, just verification
ahc-node restore FILE --yes             # OFFLINE: stop the server first
ahc-node init                           # also completes an interrupted restore
ahc-node reset-owner-token              # re-issue the owner token after a restore
```
## What a restore does
1. Verifies archive (exact members, size, SHA-256), `integrity_check`, schema compatibility, audit chain and manifest head.
2. Builds the complete replacement database in a staging file: device identity deleted, peers revoked, client sessions revoked, inbox payloads discarded (replay metadata kept), bundle high-water marks merged.
3. **0.4.6:** security state is *carried over from the live database*: revoked tokens stay revoked, DISABLED actors stay disabled, grants can only get narrower. Tokens created after the backup do not exist in the restored database → run `reset-owner-token`.
4. Copies the previous database (`ahc.db.pre-restore-*`) and previous anchor, writes a durable **intent record** `ahc.restore-intent.json`, swaps the file, **replaces** the anchor, removes the intent.

## Crash behaviour (tested with real subprocess kills)
| Killed at | Next start |
|---|---|
| before the intent record | old database and anchor untouched; stale staging file removed |
| after the intent record | all database access refuses ("interrupted restore pending"); `init`/server start rolls forward |
| after the file swap | rolls forward: anchor written from the intent after verifying the database contains the recorded head |
| after the anchor | intent removed |
A tampered staging file or an intent that does not match the live database **fails closed** (nothing is guessed; the `.pre-restore-*` copy remains).
**Not tested/claimed:** power loss, filesystems that lose or reorder fsync'd data, two simultaneous restores (the lease serialises them), restore of a database encrypted at rest (not available).
Old backups may contain deleted data; encrypt backups (`encrypt-file`) before leaving the machine.
