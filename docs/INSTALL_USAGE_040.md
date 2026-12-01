# AHC Node 0.4.0 – install and usage guide

Requirements: Python ≥ 3.11 with SQLite FTS5, `pip` with network access (FastAPI, Pydantic, uvicorn, cryptography are installed from PyPI). A browser (tested: Chromium).
Optional: Ollama (`http://127.0.0.1:11434`) or llama.cpp server (`http://127.0.0.1:8080`) for local AI. **No paid or external service is ever contacted by default.**

## Install and start (Linux/macOS)
```bash
unzip ahc-node-0.4.0.zip && cd ahc-node
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # needs network; ".[dev]" adds pytest/httpx for the test-suite
ahc-node init                    # creates the data dir, the owner and prints where owner.token is
ahc-node serve                   # http://127.0.0.1:8765/ui/   (loopback only; --allow-remote has NO effect)
```
Windows (PowerShell): `py -m venv .venv; .venv\Scripts\Activate.ps1; pip install -e ".[dev]"; ahc-node init; ahc-node serve` (untested, see platform matrix).
Open `http://127.0.0.1:8765/ui/`, paste the token from `owner.token` (or use the "keep for this tab" option).

## Upgrading an existing 0.3.x node
1. `ahc-node backup` (and copy the backup elsewhere). 2. Replace the code, `pip install -e .`. 3. `ahc-node serve` – migration 0009 is applied automatically and the owner receives `task:*` permissions. Existing data is untouched; downgrade is not supported (the node refuses a database newer than the software).
Other human actors you created before keep their grants; give them `task:read/write` (and `task:confirm` for humans) under *Admin* if they should use tasks.

## Daily use (UI)
* **Dashboard** – nine sections: personal memory, active tasks/projects, pending decisions, AI suggestions, items to review, deadlines, devices & sync, AI providers, security & governance. Everything is computed with your own permissions.
* **Memories → record → "Next step"** – create a task or decision from a *confirmed* memory; or ask a local model for task suggestions (they arrive as proposals).
* **Review** – AI-proposed memories, AI-suggested tasks, pending decisions, possible contradictions ("Mark as contradiction" records a link, nothing else).
* **Decisions → record → Decision intelligence** – add ≥2 alternatives, link evidence (local search suggests confirmed memories), add reviews, optionally run **local multi-AI review**, set a re-review date, then approve with the existing governance dialog. Divergent opinions stay visible side by side.
* **Tasks / Projects** – priorities, deadlines, dependencies, status machine, full history. AI-suggested tasks must be confirmed (or rejected) by you before they can start.
* **Chat → Save memory/decision proposal** – stores the proposal and links it to the conversation it came from.
* Language (HU/EN) and theme (auto/light/dark) are in the top bar. Phones/tablets: same web UI through a browser on the *same device* as the node (remote access is disabled).

## Local AI settings
`AHC_AI_RUNS_PER_DAY` (default 25) limits local runs per UTC day. Models are chosen per role in the UI (defaults `qwen2.5:1.5b`, `llama3.2:1b`). External providers (`openai`, `deepseek`) remain available only in the old single-chat screen behind the existing triple gate (`AHC_ENABLE_EXTERNAL_AI=1`, explicit consent, no memory use) and are **never** used by the 0.4.0 workflows.

## Run the tests
```bash
pytest                                            # Python (uses tests/compat shim only if FastAPI is not installed)
python -m unittest discover -s tests -t .         # same suite via unittest
node --test tests/frontend/*.test.mjs             # needs Node >= 20
NODE_PATH=$(npm root -g) E2E_SCRIPT=e2e040.mjs sh tests/browser/run_e2e.sh out/   # needs Playwright + Chromium
NODE_PATH=$(npm root -g) sh tests/browser/run_e2e.sh out/                         # 0.1.3-era UI checks
```
