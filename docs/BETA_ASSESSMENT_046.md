# 0.5.0 Beta — release-condition assessment (handoff §16)
**Verdict: NOT met. This package is 0.4.6 "developer preview", not 0.5.0 Beta.**

| Condition | Status | Why |
|---|---|---|
| No known unfixed CRITICAL | met | none found |
| HIGH fixed or feature safely disabled | **not met** | F-01 (database not encrypted at rest) is open; no SQLCipher available here |
| Test suite without artificial duplication | met | 381 → 253 (+32 new) runs; 236 distinct bodies preserved |
| Real backend + frontend tests succeed | **partly** | everything passed, but on the test-only FastAPI shim; real FastAPI never run here |
| Core user workflows usable | partly | tasks/memory/decisions/dashboard usable (browser-tested); device sync still raw JSON |
| Governance enforced | met (tests + mutation probes) | |
| Backup/restore documented and tested | met for process crashes; **not** for power loss | `RESTORE_046.md` |
| Privacy limits clear | met | `PRIVACY_046.md` |
| Platform claims verifiable | met | `PLATFORM_MATRIX_046.md`; only Linux x86-64 validated |

Blocking items for a Beta: (1) real FastAPI run, (2) database encryption at rest, (3) at least Windows + macOS + one ARM validation, (4) guided sync UI + browser tests for client gateway/sync, (5) Docker build validation.
