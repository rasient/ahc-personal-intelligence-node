# Known issues and limitations – 0.4.0 (developer preview, not production-ready)

1. Real FastAPI layer never executed in the build environment (shim only). First action elsewhere: `pip install -e ".[dev]" && pytest -q`; expect small differences (e.g. 401 vs 422 ordering).
2. Docker image never built or run; also not reachable via published port because the API is loopback-only.
3. Windows, macOS, ARM, Android/iOS, Firefox, Safari: untested. See `PLATFORM_MATRIX_040.md`.
4. Sync covers **memory records only**. Tasks, projects, links, decisions, reviews do not sync between devices.
5. Database not encrypted at rest; no OS/hardware key store; soft delete is not physical erasure.
6. Contradiction detection is a heuristic (token overlap + negation/number mismatch, EN/HU).
7. `derive` creates entity and link in two transactions.
8. Multi-AI workflows use local models only; with no local model they fail cleanly (nothing is faked). Budget `AHC_AI_RUNS_PER_DAY` (default 25) is a count, not a cost estimate.
9. No GPU/NPU adapters; no native mobile clients; PWA only.
10. Decision intelligence is advisory: readiness warnings do not block approval (D-040-5).
11. Restore ordering (DB then anchor) fails closed but was not crash-injection tested.
12. Lists have no server-side paging/sorting beyond existing limits; large data sets untested.
13. UI: no independent accessibility audit; keyboard/landmark/label checks are automated heuristics only.
14. `/docs` and `/openapi.json` are disabled by design; see `API.md`.
15. Rate limit (120 GET / 60 other per minute per client) can throttle automation; the e2e suite throttles itself.
16. Per-client rate limit can make the best-effort conversation link fail; the UI now states when the link was not recorded (the proposal itself is saved).
