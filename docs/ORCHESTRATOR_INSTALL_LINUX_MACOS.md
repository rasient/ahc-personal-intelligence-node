# Linux / macOS
`python3 -m venv .venv && . .venv/bin/activate && pip install -e .[dev]` (needs network; real FastAPI), then `sh development/start.sh plan|init|run|status|stop`.
Tested here: Linux x86-64, CPython 3.13, Node 22, git 2.43 (with the test-only FastAPI shim, see TEST_REPORT_ORCHESTRATOR.md). macOS and ARM64: untested.
