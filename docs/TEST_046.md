# TEST_046 — what was actually run (final tree 0.4.6)
Environment: Linux x86-64 container, Python 3.13.18, Node 22, Playwright + Chromium. **No network → real FastAPI/httpx were not installable.** All API/UI tests ran against the real `ahc_node.api.app.create_app` on a TEST-ONLY FastAPI shim over Starlette (`tests/compat/fastapi`, activated by `tests/conftest.py` only if `fastapi` is missing). This is **not** equivalent to real FastAPI validation (e.g. auth-vs-validation ordering can differ).

| Suite | Result | Log |
|---|---|---|
| 0.4.5 as delivered (pristine), pytest + shim | 381 passed, 56 subtests | `baseline045_pytest.log` |
| 0.4.5 Node / e2e 0.1.3 flows / e2e 0.4.0 flows | 22/22 · 68/68 · 72/72 | `baseline045_*.log` |
| **0.4.6 pytest (Python 3.13)** | **285 passed, 56 subtests, 0 failed, 0 skipped** | `pytest_046_py313.log` |
| 0.4.6 unittest (3.13) | 282 tests OK | `unittest_046_py313.log` |
| 0.4.6 Node frontend | 22/22 | `node_046.log` |
| 0.4.6 browser e2e (Chromium) 0.1.3 flows | 68/68 | `e2e_068_046.log` |
| 0.4.6 browser e2e 0.4.0 flows | 72/72 | `e2e_040_046.log` |
| Line coverage (`sys.monitoring`, first-hit, all threads) | **89.8 %** (4214/4695 lines); lowest: `cli.py` 67.5 %, `conversation.py` 68.3 %, `fileperms.py` 76.6 %. Branch coverage NOT measured. | `coverage_046.log` |
| Mutation probing, restore/crash code | 9/9 effective mutants killed (one pattern entry was a typo) | `mutation_046_restore.log` |
| Mutation probing, keystore/client gateway | 9/11 killed + 2 equivalent mutants (a wrapped vault opened without passphrase still fails inside `unwrap`; KDF-cost check is redundant because the header is AEAD-authenticated) | `mutation_046_keystore_client.log` |
| Reproductions of 0.4.5 defects | token revival, restore crash lock-out | `repro_*.log` |

## Test-count change (not a coverage change)
0.4.5 collected 381 runs from **236 distinct test bodies** (`dup_analysis_046.log`); inherited test classes re-ran their parents' tests (`test_replay` 11×). Base classes now only provide setup (`DeviceFixture`, `BundleFixture`, `ClientFixture`). Result: the same 236 bodies run once each (253 runs in total), then **+32 new tests** → 285. No test was deleted; the line-coverage run above is on the final tree (a before/after coverage diff was not taken, so "no coverage loss" is argued from identical test bodies, not measured).

## New tests (0.4.6)
`test_v046_restore.py` (token/grant carry-over; 4 real subprocess crash points; idempotent recovery; tampered staging file; malformed intent; mismatched live DB), `test_v046_client.py` (denial audit, burn-on-failure, single-use, session binding, expiry, one challenge per session), `test_v046_keystore.py` (wrap/unwrap, tamper, no silent downgrade, rotation/retirement keep wrapping, CLI, device identity under a protected vault).

## Not run
Real FastAPI; Python 3.11/3.12 full suites (interpreters lack dependencies; partial logs `unittest_py3.1*.log` are from 0.4.0 and environmental); Docker; Windows/macOS/ARM/mobile; Firefox/Safari; power-loss restore; real Ollama/llama.cpp (stubs only, `AHC_TEST_FAKE_AI=1` is test-only); two-machine TLS sync; any external AI provider (no calls were made).
Older logs in `docs/logs/` (`TEST_0xx*`, `baseline_*`, `mutation_040*`, `e2e_040*.log` without `_046`) belong to earlier versions.
