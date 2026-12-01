# Test report 0.4.10 (all runs: Linux, CPython 3.13.18, Node 22, Chromium 158; logs in docs/logs/)
| Group | Result |
|---|---|
| Python pytest (shim FastAPI) | 293 passed, 56 subtests (`pytest_0410_py313.log`) |
| Python unittest discover | 290 OK |
| Real FastAPI | NOT RUN (not installable) |
| JS node tests | 7+1+15 pass |
| Browser e2e UI | 68/68; e2e040 72/72 |
| Web Crypto/client gateway e2e | 25/25 (3 consecutive runs) |
| Sync GUI e2e | 17/17 (2 consecutive runs + final) |
| Security regression | `tests/test_v0410_restore.py` (4) inside pytest |
| Crash recovery | subprocess kill tests inside pytest (process crash only) |
| Mutation | restore fix 4/4 killed (hand-written) |
| Line coverage | 89.3% (4276/4788; sys.monitoring; branch not measured) |
| Duplicate collection | none beyond one imported mock class (`dup_collection_0410.log`) |
| Py 3.11/3.12 | not runnable: dependencies absent offline |
| Docker / remote CI | not run |
