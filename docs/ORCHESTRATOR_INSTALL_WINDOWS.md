# Windows 11 (PowerShell) — NOT TESTED on Windows in this release
1. Install Python 3.11+ (python.org), Git for Windows, Node 22 (for JS tests). Optional: Docker Desktop, Ollama.
2. `cd <unzipped ahc-node>`; `python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -e .[dev]` (installs REAL FastAPI; needs network — a human decision).
3. `.\development\start.ps1 plan` → validates the plan. `.\development\start.ps1 init` → local git baseline commit. `.\development\start.ps1 run` → runs everything runnable, reports blockers.
4. Status any time: `.\development\start.ps1 status`. Stop safely: `.\development\start.ps1 stop` or Ctrl-C. Resume: run again.
Known Windows gaps: POSIX resource limits are not applied; process-group kill uses `Popen.kill`; `tests/browser/run_suite.py` needs `npm`+Playwright; the `.sh` wrappers are not used by the orchestrator.
