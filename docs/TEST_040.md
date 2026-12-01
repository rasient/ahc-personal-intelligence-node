# TEST_040 – what was actually run (final tree, 0.4.0)

Environment: Linux x86_64, Python 3.13 (full), Node 22, Playwright + Chromium. No network, so **real FastAPI/httpx/pytest-httpx were not installed**: the API tests run against the real `ahc_node.api.app.create_app` but on a TEST-ONLY FastAPI shim over Starlette (`tests/compat/fastapi`, activated only if real fastapi is missing). Raw logs are in `docs/logs/`.

| Suite | Result (measured on the final tree) | Log |
|---|---|---|
| pytest, Python 3.13 | **258 passed, 56 subtests passed**, 0 failed, 0 skipped | `pytest_py313.log` |
| unittest, Python 3.13 | **255 tests OK** | `unittest_py313.log` |
| Node frontend tests (`node --test`) | **22/22** | `node_tests.log` |
| Browser e2e baseline (Chromium, Playwright) | **68/68** | `e2e_068.log` |
| Browser e2e 0.4.0 (Chromium, Playwright) | **72/72** (real backend ↔ real UI: tasks, projects, dependencies, derive, delegation, review, dashboard, HU/EN, light/dark, 375 px mobile, a11y checks) | `e2e_040.log` |
| Mutation probing (test-quality) 0.3.4 | 8 killed / 4 survived of 12 | `mutation_probe.log` |
| Mutation probing 0.4.0 | 26 mutants: 21 killed at first, 5 survivors → `SurvivorKillers` tests added → 5/5 killed | `mutation_040.log`, `mutation_040_rerun.log` |
| Baseline 0.3.4 as shipped (no shim) | 8 failed, 175 passed, 13 skipped, 4 errors | `baseline_pytest.log` |
| Baseline 0.3.4 with shim | 218 passed, 56 subtests | `baseline_with_shim.log` |
| Python 3.12 / 3.11 | **Partial only.** 3.12 interpreter has no fastapi/starlette (12 import errors, 31 skipped); 3.11 has a broken `cryptography` (`_cffi_backend`) and no fastapi. These are environment limits, not code results; the full suite was run only on 3.13. | `unittest_py3.12.log`, `unittest_py3.11.log` |

New test material in 0.4.0: `tests/test_v040.py` (41 tests: audit regressions, migration 0009 incl. data preservation, tasks, links, decision intelligence, workflows, dashboard, survivor killers, API contract), `tests/frontend/pi.test.mjs`, `tests/browser/e2e040.mjs`.

Not run: real FastAPI; Docker build/run; Windows, macOS, ARM, Android/iOS; Firefox, Safari; any real Ollama/llama.cpp model (e2e uses a TEST-ONLY deterministic stand-in, enabled only by `AHC_TEST_FAKE_AI=1`, and unit tests use `FakeLocalAI`); TLS sync across two real machines; crash-injection during restore; independent accessibility audit.

Package hygiene: grep scan for token-shaped strings, private-key headers, `sk-` keys and local paths found none in source/docs (local paths in the logs were replaced by `<tree>/<work>/<home>`).

## Flaky check found during final clean-extraction run
In the first clean-extraction run of `e2e040.mjs` one check failed (71/72: *chat memory proposal ... linked to its conversation*); a rerun of the same tree passed 2 of 3 times. Cause: the UI's own API calls are not counted by the test throttle, so the best-effort link POST could hit the 60/min rate limit (429) and be silently dropped. Fixes: (1) the chat view now says **"link NOT recorded"** instead of a plain "Saved" when the link fails; (2) the e2e waits for the rate window to drain before that step. After the fix the 0.4.0 e2e passed 72/72 on every rerun listed in `docs/logs/e2e_040.log` / `e2e_040_rerun*.log`.
