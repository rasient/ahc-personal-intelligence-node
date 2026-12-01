# AHC 0.4.10 – Independent pre-beta security audit

Scope: whole tree of `ahc-node-0.4.9` (SHA-256 verified `96e0da4b…87ed`). "No bug found" below means *not found by the
listed method*, never "proven secure". Everything was run on Linux, CPython 3.13 only (see PLATFORM_MATRIX_0410.md).

| Area | Method | Result |
|---|---|---|
| Authn/z, token expiry/revocation/rotation, grants, actor lifecycle | Existing tests re-run; code read | No new defect (F-A/F-B below are restore-related) |
| Restore resets permissions | Code + new subprocess/in-process tests | **F-A (HIGH) found and fixed**, **F-B (MEDIUM) found and fixed** |
| Restore to a new device without live DB | New tests `tests/test_v0410_restore.py` | Tokens of the archive revoked, owner must run `reset-owner-token` |
| Audit chain / anchor | Existing tests, e2e `audit/verify` after every flow | OK in all browser flows |
| Maintenance lock, restore intent, crash recovery | Existing subprocess crash injection (process-kill only) | OK; power loss NOT tested |
| Ed25519 challenge-response, replay, nonce, revocation | Real Chromium + real TLS (`e2e_client.mjs`, 25 checks) | OK; key is non-extractable but ephemeral and not hardware-bound |
| Remote client scope | e2e: sensitive records never served, no write/admin endpoints | OK |
| Sync GUI | Real Chromium e2e (`e2e_sync.mjs`, 17 checks) | OK: backend refuses incomplete selections, stale preview discarded, bad confirmation rejected, receipt != import, imports are PROPOSED, undo needs typed phrase |
| SQL injection | grep of all `execute(f"…")`; single hit uses a constant whitelist (`links.py::entity_info`) | None found |
| Archive extraction / path traversal | `backup.py` reads exact members only, never `extractall` | None found |
| Body limits | `security/body_limit.py` (ASGI), raw-socket servers check Content-Length/Transfer-Encoding | Present; no load/DoS test performed |
| XSS/CSP, Service Worker | Existing tests + browser "no console errors / same-origin only" | None found |
| TLS pinning | Existing tests + e2e with self-signed cert | OK on Linux/Chromium only |
| Dependencies | Pins only observed, **no hashes**, no `pip audit` (no network) | OPEN (F-D) |
| Whole-DB encryption | No SQLCipher in environment | **NOT IMPLEMENTED** (F-C) |

## Findings
See SECURITY_FINDINGS_0410.md.
