# Test report – Development program r2 (Linux x86-64, CPython 3.13, Node 22, Chromium; logs in docs/logs/orchestrator/)
Categories are kept apart; nothing here was run on Windows/macOS/ARM, in Docker, on real FastAPI, or against a real AI model.

| Category | Result | Kind |
|---|---|---|
| Orchestrator unit/integration tests (`development/tests`) | **118 passed** | real git, real subprocesses, scripted AI doubles |
| AHC Python regression (`tests`, junit-counted incl. subtests) | **295 passed + 56 subtests** | **shim** FastAPI (`tests/compat`), NOT real FastAPI |
| AHC regression on real FastAPI | **not run** (not installable offline) | env blocker |
| Node frontend tests | 23/23 | real |
| Real-browser e2e via `tests/browser/run_suite.py` (through the orchestrator) | ui 68/68, ui040 72/72, client 25/25, sync 17/17 | real Chromium, shim FastAPI |
| Orchestrator end-to-end run on the real plan (this tree, with SIGKILL mid-run + resume) | 13 tasks COMPLETED with authenticated evidence, 53 BLOCKED, 1 HUMAN_APPROVAL_REQUIRED, 0 FAILED; `verify`: OK | real |
| Mutation probes on orchestrator safety logic | 14/16 killed; survivors: approval plan-hash binding (redundant: the typed phrase embeds the hash prefix) and `failures==0` in `run_check` (redundant with exit code) | hand-written |
| Release gate 0.5.0 | **not eligible** (7 of 13 criteria unmet) | measured by orchestrator |
| Duplicate collection | none (one imported mock class counted twice by unittest) | |
Not covered: AI provider calls against real models, Windows behaviour, Docker, power loss, network isolation, load.
