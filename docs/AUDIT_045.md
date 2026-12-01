# Independent audit of ahc-node 0.4.5 (baseline of 0.4.6)

Auditor: Claude (Sonnet 5.5). Source of truth: the uploaded `ahc-node-0.4.5.zip` (SHA-256 `6f548767…ef02fd`, verified OK).
Method: code reading of the modules named below, re-running every suite, reproducing suspected defects with scripts
(`docs/logs/repro_*.log`), mutation probing. Limits: no real FastAPI, no network, Linux x86-64 only; this is **not** an
independent third-party audit and does not cover every line (see "Not audited in depth").

## 1. Re-verification of the reported 0.4.5 results
| Reported | Measured by me |
|---|---|
| 381 Python tests, 56 subtests, 0 failed/skipped, FastAPI 0.128.2 | **381 passed, 56 subtests** — but **on the test-only FastAPI shim** (no network → real FastAPI not installable). The FastAPI-0.128.2 claim could not be verified. |
| 22/22 JS | 22/22 confirmed |
| "numbers inflated by inherited tests" (handoff) | **Confirmed and quantified:** 31 test modules collect 381 tests but only **236 distinct test bodies** exist; 142 runs were pure repetition. Chain: `Devices` → `Security/Hardening/Network/Reliability/Bundles` → `Consistency` → `Undo`, and `ClientAccess` → `Proof`. Every inherited class re-ran the 8–19 tests of its parents (e.g. `test_replay` ran 11×). |
| browser e2e | 68/68 (0.1.3 flows) and 72/72 (0.4.0 flows) pass on the 0.4.5 UI. **No browser test exists for the 0.4.1–0.4.5 features** (client gateway, device sync, bundles). |
Baseline logs: `docs/logs/baseline045_*.log`.

## 2. Findings (severity = my judgement; file / function; reproduction; status in 0.4.6)
No CRITICAL defect was found. Nothing below is a remote-exploitable flaw; the node is loopback-only by design.

| ID | Sev | Finding | Where | Reproduction | 0.4.6 |
|---|---|---|---|---|---|
| F-01 | HIGH (privacy) | Active SQLite database is **not encrypted at rest**. Only exports/backups/envelopes are. | `db.py::_connect` | n/a (design) | **Not fixed.** No SQLCipher/`sqlcipher3` and no network in the build environment; see `ENCRYPTION_PLAN_046.md`. Full-disk encryption is required. |
| F-02 | MEDIUM | **Restore resurrects revoked credentials**: a token revoked/reset after the backup is valid again after `restore`; DISABLED actors become ACTIVE; deleted/narrowed grants come back. Current owner token disappears (not in the backup). | `backup.py::_restore_backup` (`restore` only revoked devices/client sessions) | `docs/logs/repro_token_revival_045.log`; tests `test_v046_restore.RevocationCarryOver` | **Fixed.** `_carry_over_security_state`: revocations and DISABLED status are carried over; grants can only narrow. Owner re-issues a token with `reset-owner-token` (documented). |
| F-03 | MEDIUM | **Restore not crash-safe**: no intent record, no startup recovery; anchor deleted before it is recreated. A crash after the file swap leaves the new DB with the old anchor → node refuses to start and no recovery command exists (or, with the anchor gone, the next start silently re-anchors whatever DB is present). | `backup.py::_restore_backup` swap section | `docs/logs/repro_restore_crash_045.log` (subprocess crash → "server start FAILS CLOSED … no recovery command") | **Fixed (process-crash level).** Durable intent record, roll-forward recovery at startup, anchor *replaced* not deleted, pending intent blocks all DB use. Tested with real subprocess kills at 4 points. **Not** tested: power loss / fsync-reordering filesystems. |
| F-04 | MEDIUM | Failed client-gateway authentication (bad token, bad proof, expired/missing challenge) was **not audited** (the raise rolled the transaction back, no denial record). | `client_access.py::read/challenge` | `test_v046_client.ClientAuthAudit` | **Fixed**, reason codes only, rate-limited 1/s (no secrets, nonces or tokens in the log). |
| F-05 | LOW | A wrong proof did not burn the challenge (the same nonce could be retried for 60 s). | `client_access.py::read` | `test_bad_proof_is_audited_with_session_and_burns_the_challenge` | **Fixed** (behaviour change; existing test adapted). |
| F-06 | MEDIUM | Device vault key (`*.device-key`) is a plaintext 0600 file; no passphrase option, no honest report of protection level. | `security/vault.py` | n/a | **Partly fixed:** optional scrypt + AES-256-GCM passphrase wrapping, no silent downgrade, `vault-status`/`doctor` report. **No OS/hardware key store** (not implemented, said so). |
| F-07 | MEDIUM (process) | Test count inflated by inheritance (see §1). Not coverage. | `tests/test_v03*.py … test_v045.py` | `docs/logs/dup_analysis_046.log` | **Fixed:** fixtures hold setup only; 253 runs for the same 236 bodies. |
| F-08 | MEDIUM (usability) | Device sync UI is raw JSON textareas and hand-typed confirmation strings (`PAIR:<fp>`, `UNDO:<id>`). | `ui/js/views/devices.js` | read the file | **Not fixed.** |
| F-09 | LOW | No browser/e2e coverage for client gateway, bundles, device UI. | `tests/browser/` | n/a | Not fixed. |
| F-10 | LOW | Supply chain: dependencies have lower bounds only, no lock file/hashes; Docker base image not pinned by digest; Docker never built. | `pyproject.toml`, `Dockerfile` | n/a | Not fixed (cannot resolve without network). |
| F-11 | LOW | Bundle version high-water marks are recorded at *receive* time, before the human decides: a paired (trusted) peer can pin versions and block later legitimate bundles. | `distributed.py::receive` | read | Not fixed; documented. |
| F-12 | LOW | Bundle import always creates new local copies: no source→local mapping, no update/deletion sync; repeated imports duplicate. (Deliberate, non-destructive.) | `bundles.py::apply` | read | Documented limitation. |
| F-13 | LOW | Only one outstanding challenge per client session: a second `challenge` call invalidates the first (token holder can disturb their own session). | `client_access.py::_challenge` | `test_one_outstanding_challenge_per_session` | Documented, tested. |
| F-14 | LOW | Technical debt: dense one-liner style (`distributed.py`, `bundles.py`, `client_access.py`, many tests) is hard to review; `distributed.py` mixes keys, vault, sync, inbox. | several | n/a | Not refactored (risk without a real-FastAPI/Docker/OS matrix). |
| F-15 | INFO | The 381-test claim and "FastAPI 0.128.2" rest on an environment I cannot access; here everything ran on the shim. | env | `TEST_046.md` | Open. |

## 3. Area verdicts (short)
* **Authentication / sessions:** hashed 256-bit tokens, default-deny grants, rate limit, denial audit — sound. Client gateway adds IP + resource scoping, 1 h expiry, 32-session cap, optional Ed25519 proof.
* **Client proof (§9 of the handoff):** nonce 256-bit, single use, 60 s expiry, bound to session+resource, token alone useless when a key is bound, revocation immediate, **restore revokes all client sessions** (already in 0.4.5), failures now audited, failed proof burns the challenge. *Not bound to transport/peer* (the TLS session and IP-peer check cover this) and *no key rotation* (revoke + re-issue). Web Crypto Ed25519 (Chromium ≥ 137, Firefox ≥ 129, Safari ≥ 17) and WebAuthn (needs relying-party origin, attestation policy, resident-key storage) are applicable but **no browser client was built**; the gateway page is token-only.
* **Sync / consistency (§11):** signed + AEAD packets, replay and rollback checks, closed-graph validation incl. cycles and missing endpoints, undo only through compensating transitions, imports land as AI_PROPOSED/PROPOSED (authentic ≠ approved). Gaps: F-11, F-12; deletion sync absent; conflict handling = "keep as new copy" (reversible via undo), no field-level merge.
* **Restore / locks:** inter-process lease works; see F-02/F-03.
* **AI / Multi-AI:** local-only workflows with DB-enforced `external_calls=0`, daily budget with parallel-safe counting (0.4.1 tests), AI cannot confirm own proposals. I did not call any external API.
* **Governance:** enforced in services; no weakening found.
* **Platform:** pure Python, flock/msvcrt adapter; validated only on Linux x86-64 (`PLATFORM_MATRIX_046.md`).

## 4. Not audited in depth
`ai.py` provider adapters (no network), `connected.py` TLS sync on two machines, `services/memory.py` FTS handling, migration 0010–0014 data-preservation beyond the existing tests, Windows/macOS behaviour, Docker.
