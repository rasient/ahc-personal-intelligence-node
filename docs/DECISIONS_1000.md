# Decisions (AHC-GOV-001 v2) — made by AI, **not** human-confirmed
| ID | Level | Decision |
|---|---|---|
| D-1000-1 | L2 | Replace the 34-line prototype by a modular stdlib-only package; merge Review/Security-Auditor roles into engine+checks to avoid needless components |
| D-1000-2 | L2 | SQLite + hash chain + HMAC for state/evidence; evidence only creatable through the executor path |
| D-1000-3 | L2 | Plan tasks carry machine checks; "implemented-by-existing-code" tasks still complete only via evidence |
| D-1000-4 | L2 | All orchestrator code, plan, measure scripts, test infrastructure and security code are protected paths (L3 for patches) — orchestrator cannot self-modify its limits |
| D-1000-5 | L1 | Codex/Claude CLI adapters are detect-only; external endpoints need L3 `external_ai` |
| D-1000-6 | L1 | Browser e2e runner rewritten in Python (`tests/browser/run_suite.py`) so the orchestrator can run it cross-platform |
| D-1000-7 | L1 | Added `tests/test_v050_restore_logging.py` (task restore-logging-audit); mutation-checked |
| D-1000-8 | L2 | No L3 action was taken: nothing published, pushed, installed from the network, or sent externally |
