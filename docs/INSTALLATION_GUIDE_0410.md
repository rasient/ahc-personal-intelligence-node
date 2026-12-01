# Installation (0.4.10)
1. Python ≥3.11. `pip install -r requirements-runtime.txt` (versions observed, **not hash-locked**) then `pip install -e .`.
2. `ahc-node init`, `ahc-node capabilities`; start with the CLI documented in docs/INSTALL.md.
3. Docker: `Dockerfile` exists; it was **not built or run** in 0.4.10 (no daemon). Do not expose the full admin API; use the client gateway (TLS + Ed25519) for remote reads.
4. Tests: `python -m pytest -q`; `node --test tests/frontend/*.test.mjs`; browser: `sh tests/browser/run_e2e.sh OUT`, `run_client_e2e.sh`, `run_sync_e2e.sh` (need node 22, playwright, chromium).
Real FastAPI: install normally (`pip install -e .[dev]`); the offline shim in `tests/compat` is test-only and auto-activates only when fastapi is absent.
