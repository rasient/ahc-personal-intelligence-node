# Independent technical audit of ahc-node 0.3.4 (baseline of 0.4.0)

Auditor: Claude (Sonnet 5.5), working from the real `ahc-node-0.3.4.zip` (SHA-256 `8a801a32…9068774`, verified OK).
Method: read the code, ran the shipped tests, re-ran them in a controlled environment, probed test quality with mutation
testing, then checked each claim in the handoff. Nothing below is taken on trust from the handoff; "not verified" means exactly that.

## 1. Re-verification of the handoff's test numbers
| Claim (handoff) | What I measured | Verdict |
|---|---|---|
| 218 Python tests, 56 subtests, 0 failed, 0 skipped | Original ZIP, this environment (no network → no `fastapi`): **8 failed, 175 passed, 13 skipped, 4 collection errors** (`docs/logs/baseline_pytest.log`). With a TEST-ONLY FastAPI shim over Starlette: **218 passed, 56 subtests passed** (`baseline_with_shim.log`). | Number reproduced **only** with a shim. The "0 skipped" claim holds only where real FastAPI/httpx are installed; I could not install them, so I cannot confirm the real-FastAPI run. |
| 15 JS tests | 15/15 on Node 22 | Confirmed |
| browser e2e "incomplete" | 68/68 pass on the baseline UI (Chromium/Linux) | Confirmed pass; scope is Chromium/Linux only |

Test quality (not just count): 12 hand-made mutants on security-critical code → **8 killed, 4 survived** (`mutation_probe.log`).
Surviving mutants (behaviour NOT protected by any test in 0.3.4): *send of unconfirmed memory allowed*, *restore does not revoke peers*,
*proposal sensitivity lowered*, *audit denial on auth failure removed*. Regression tests for all four were added in 0.4.0 (`AuditRegressions`).

## 2. Area-by-area verdict
| Area | Verdict |
|---|---|
| Architecture | Sound modular monolith (services over sqlite3, API thin). Complexity is proportionate. `api/app.py` is large (single file) – acceptable, a split is optional. |
| Backend ↔ frontend | Same-origin UI at `/ui/`, no inline script/style, CSP. Good. The old browser harness *mirrored* the route table by hand (drift risk) → removed in 0.4.0; e2e now runs the real `create_app`. |
| Platform Abstraction Layer | Real but partial: paths, locks, file permissions, capability discovery. No GPU/NPU adapters; Windows/macOS paths exist in code and are untested. |
| Hardware independence | Pure Python + SQLite; no hardware assumptions. Not demonstrated on ARM/Windows/macOS. |
| Universal client protocol | Defined and versioned (1.0) for local use; remote clients are explicitly disabled. Fine as a design, nothing to connect to remotely yet. |
| AI integration / Multi-AI | Local gateway + local-only orchestration; external providers triple-gated. Orchestration was single-prompt only (no persistence of per-role results, no budget) → added in 0.4.0. |
| Memory/decision handling | Strong: versions, provenance, soft delete, optimistic locking, governance levels. |
| Governance enforcement | Enforced in services (not only UI); AI cannot self-approve. Good. |
| AuthN/AuthZ | Hashed bearer tokens, default-deny grants, AI-forbidden pairs, rate limits, Host allow-list. Good. |
| TLS / replay | TLS 1.3 pinned receiver on private IPv4 only; signed+encrypted packets with replay protection. Only exercised via local loopback tests. |
| Key storage/rotation/retirement | Vault key wrapped by passphrase; rotation/retirement exist. **No OS/hardware key store** (confirmed). |
| Restore / locking | Inter-process lock (flock/msvcrt) and maintenance lease exist. DB-then-anchor restore order **fails closed but was not crash-tested** (confirmed gap). |
| Docker | Recipe exists. **Never built here** (no daemon, no network). Container reachability is also blocked by the loopback-only rule (port publishing cannot reach 127.0.0.1 inside the container). Unvalidated, as the handoff says. |
| Test quality | Wide but with the 4 blind spots above; many tests exercise services directly, fewer the HTTP contract. |

## 3. The handoff's gap list, verified
| Listed gap | Result |
|---|---|
| DB not encrypted | **Confirmed.** Only exports/backups are encrypted. Use disk encryption. |
| No OS/hardware key store | **Confirmed.** |
| DB+anchor restore safety incomplete | **Confirmed** (fail-closed, not crash-tested). |
| Platform abstraction partial | **Confirmed.** |
| No GPU/NPU adapters | **Confirmed** (none exist). |
| No native mobile clients | **Confirmed**; PWA only. |
| Remote universal client access unsolved | **Confirmed**; deliberately disabled. |
| Docker build unvalidated | **Confirmed**, and I could not validate it either. |
| Windows/macOS/ARM/mobile untested | **Confirmed**; still untested after 0.4.0. |
| Browser e2e incomplete | **Confirmed**: Chromium/Linux only; Firefox/Safari never run. |

## 4. New findings (not in the handoff)
| ID | Finding | Severity | Status in 0.4.0 |
|---|---|---|---|
| F-1 | The tests were not reproducible without real FastAPI (4 collection errors, 8 failures); the "0 skipped / 0 failed" claim depends on the installed stack. | Medium (process) | Test-only shim + conftest guard; documented. Real FastAPI still not run here. |
| F-2 | Browser harness mirrored the route table by hand, so e2e did not test `app.py` itself. | Medium | Harness now runs real `create_app`; mirror deleted. |
| F-3 | 4 of 12 security mutants survived (see §1). | Medium | Regression tests added; all killed. |
| F-4 | Interactive docs (`/docs`, `/redoc`, `/openapi.json`) were served unauthenticated. | Low | Disabled; contract in `docs/API.md`. |
| F-5 | `--allow-remote` was accepted but misleading about what it does; error text unclear. | Low | Clear message "Remote API access is disabled in this release (loopback only)"; flag documented as no-effect. |
| F-6 | Only memories sync between devices; decisions/tasks do not. A user may assume otherwise. | Medium (expectation) | Dashboard states sync scope honestly; documented. Not implemented. |
| F-7 | Handoff docs (README/KNOWN_LIMITATIONS/AI_HANDOFF) described 0.1.3 and 74 tests. | Low | Rewritten for 0.4.0. |
| F-8 | Under the real framework, request-validation vs auth ordering may differ from the shim (shim returned 422 before 401 for invalid bodies). | Low (unverified) | Tests use valid bodies; to be rechecked on real FastAPI. |

No critical vulnerability was found in the 0.3.4 code that I could demonstrate; absence of evidence is limited by the untested real FastAPI layer.
