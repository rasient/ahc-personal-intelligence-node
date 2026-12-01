# AHC — Augmented Human Civilization

**Personal Intelligence Node 0.4.10 / Development Program r3**

An experimental, local-first personal intelligence system with auditable memory, decisions, projects and tasks. This repository is a community handoff, not a stable release. The original development effort is paused; contributors may continue it under the existing Apache-2.0 license.

## What exists today

- Versioned memory, provenance, keyword search and optional local semantic search.
- Decision registry, governance, permissions, audit trail, projects and tasks.
- Local web interface (Hungarian and English), backup/restore and encrypted backup archives.
- Optional local AI and explicitly enabled external AI adapters; device pairing and encrypted synchronization.
- Experimental development orchestrator with dependency planning, state recovery, tests, Git worktrees and release gates.

## Quick start (development only)

Use Python 3.13 for the closest match to the historical validation environment. Python 3.11+ is declared in package metadata. Node.js 22 is used for frontend tests.

```sh
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
ahc-node --data-dir ./data init
ahc-node --data-dir ./data serve
```

Open http://127.0.0.1:8765/ui/ and use the owner token from `data/owner.token`. Never share or commit that token. Use synthetic data only. The base application does not require an AI provider.

```sh
python -m pytest -q
python -m pytest -q development/tests
node --test tests/frontend/ui.test.mjs tests/frontend/pi.test.mjs tests/frontend/sync.test.mjs
```

Install real FastAPI before testing; the historical test-only shim is not equivalent to real integration validation. See [installation](docs/INSTALLATION_GUIDE_0410.md) and [API](docs/API.md).

## Security and maturity

**Developer preview, not beta or 1.0.** Active SQLite data is plaintext; native key storage and SQLCipher are unfinished. Keep the REST API on loopback. Do not expose it publicly or use it for sensitive or production data. The orchestrator is not an OS sandbox; unisolated non-test AI patches are blocked in r3. Same-user processes can undermine local approval/evidence protection. No claim of independent security certification or universal platform support is made.

Historical r3 validation is described in [docs/R3.md](docs/R3.md); it includes 295 baseline Python tests with real FastAPI, but not a complete final r3 regression. GitHub CI is supplied, not verified on GitHub. See [SECURITY.md](SECURITY.md).

## Continue the project

The long-term target is a stable Personal Intelligence Node 1.0, with model independence, local-first operation and human-controlled governance. Community and civilizational nodes remain future work.

- [Roadmap and handoff](ROADMAP.md)
- [Contribution guide](CONTRIBUTING.md)
- [Orchestrator documentation](development/README.md) and [machine-readable plan](development/plan.json)
- [Architecture](docs/ARCHITECTURE_040.md), [governance decisions](docs/DECISIONS.md), [changelog](CHANGELOG.md)
- [Historical AI handoff](AI_HANDOFF.md)

Historical documents may describe earlier releases and contain Hungarian text. Raw historical logs and screenshots are excluded from this public-source package for privacy; their reported results are not newly certified.

## License

[Apache License 2.0](LICENSE), retained from the original source distribution.
