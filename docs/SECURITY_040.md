# Security review – ahc-node 0.4.0

Scope: new code in 0.4.0 (migration 0009, TaskService, LinkService, DecisionIntelService, DashboardService, workflows, 26 endpoints, UI views) plus regression review of 0.3.4 boundaries. Review = code reading + tests + mutation probing + browser checks. It is **not** an independent third-party audit.

## Boundaries and how each is enforced / tested
| Boundary | Enforcement | Evidence |
|---|---|---|
| New permission resource `task` (read/write/confirm) | default-deny grants; owner grants added by migration 0009 | `test_v040` TaskTests, ApiContract040 |
| AI cannot confirm tasks, cannot be granted `task:confirm` | `AI_FORBIDDEN` pair + service check | unit + e2e (checks 35, 36) |
| AI tasks are proposals; AI cannot start/finish them or modify confirmed tasks | TaskService | unit + e2e (31, 34, 37) |
| AI cannot acknowledge decision reviews, revoke links, or run delegation | human-only / owner-only checks | SurvivorKillers (mutants killed), e2e (38) |
| Derive requires HUMAN_CONFIRMED source memory | workflows.derive | unit + e2e (16) |
| Multi-AI never leaves the machine | local adapters only; `ai_runs.external_calls=0` DB CHECK; daily budget `AHC_AI_RUNS_PER_DAY` (25) | unit, e2e (40) |
| No audit leakage of user text | `ALLOWED_DETAIL_KEYS` allow-list (only ids/enums/counts) | unit + e2e (70); mutant "task events leak text" killed |
| Link visibility respects clearance of each end | per-end check on read | SurvivorKillers (mutant killed) |
| Dashboard least privilege | per-section clearance; devices/providers owner-only | unit, e2e (39) |
| History integrity | triggers: tasks no-delete; task_events, ai_runs append-only; decision_reviews no delete | Migration0009 tests |
| Unauthenticated surface | `/docs`,`/redoc`,`/openapi.json` disabled; loopback only; Host allow-list | e2e (41) |
| Frontend | same-origin only, no console/page errors, CSP unchanged | e2e (71–73) |

## Residual risks (not fixed)
1. SQLite DB is not encrypted at rest (disk encryption required). No OS/hardware key store.
2. Soft delete ≠ physical deletion; old backups may contain deleted data.
3. `derive` writes the entity and the link in two transactions: a crash in between leaves an unlinked entity (no data loss, no leak).
4. Contradiction detection is a heuristic (false positives/negatives); candidates only, never auto-resolved.
5. Local model output is untrusted text; it is stored as AI_PROPOSED and rendered through `textContent` only (no innerHTML).
6. Real FastAPI/Pydantic error paths were not exercised here (shim); behaviour of validation vs. auth ordering may differ.
7. TLS sync, restore crash-safety, Windows/macOS/ARM behaviour: unchanged from 0.3.4 and not re-validated beyond the existing tests.
8. Rate limit is per client (120 GET / 60 other per minute); not a defence against a local malicious process with the token.
9. No external AI call is reachable from 0.4.0 workflows (by design); the older triple-gated chat path is unchanged.

## Conclusion
No new L3 permission expansion was made; the only new permission (`task`) is owner-held and AI-limited. No secret, token or personal data is in the package (scanned before packaging, see TEST_040.md).
