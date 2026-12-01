# 0.3.4 Universal Platform Abstraction

Implemented: platform adapter for default data directory and cooperative lock backend; CPU architecture normalization, logical CPU count, pointer width and actual SQLite FTS5 probe. GPU not probed; no driver or model availability claims. No new dependency or migration. Existing file protection and vault implementations remain separate; OS keychain, hardware acceleration and native clients are not implemented.

Protocol 1.0: authenticated owner-only GET /v1/capabilities; JSON discovery, no secrets or paths; existing /v1 REST endpoints and OpenAPI schema remain the client contract. Discovery never grants permissions. Clients must reject unknown major versions and tolerate additive fields. No new remote access, CORS or network listener. Settings UI displays raw capability JSON with bilingual heading. CLI `ahc-node capabilities` works without a database. Browser UI still requires same-origin local node; remote mobile browser access is not enabled.

| Environment | Role / status |
|---|---|
| Linux x86-64 | Full node, tested in current environment |
| Windows 10/11 x64, macOS Intel/ARM, Linux ARM64 | Full node candidates, CI configured but not run here |
| x86 32-bit, ARM32 | Architecture recognized, dependency availability unverified |
| Android | Experimental Termux full node, untested |
| iOS/iPadOS | Future client, no native node/client implemented |
| ChromeOS | Linux container candidate, untested |
| NAS, servers, cloud, edge | Python or container candidates, untested except local Linux |
| Wearables, XR, robotics, IoT | Future protocol adapters; no device control implemented |

## Deployment
Python 3.11+ on a supported local filesystem: `python -m venv .venv`, activate it using OS-specific command (`.venv/bin/activate` via source on Unix, `.venv\\Scripts\\Activate.ps1` on PowerShell), `python -m pip install .`, `ahc-node init`, `ahc-node serve`. Open http://127.0.0.1:8765/ui/ locally. Keep data outside repository, use OS disk encryption. See WINDOWS_ANDROID_033.md for experimental Termux setup. Do not use shared network filesystem for SQLite or lock files.

Container recipe (not built/tested here): `docker build -t ahc:0.3.4 .`; `docker volume create ahc-data`; `docker run --rm -v ahc-data:/data ahc:0.3.4 init`; `docker run --rm --network none -v ahc-data:/data ahc:0.3.4 capabilities`. Default serve binds loopback inside container; no ports published. This is a headless packaging starting point, not a host-browser deployment recipe. Do not publish admin port or use public reverse proxy. Use a local Python install for browser UI. Container filesystem permissions and multiarch images require real validation. No image published.

## Validation
See TEST_034_BASE.log, TEST_034.log and TEST_034_JS.log. Platform path/architecture tests simulate selection only; actual lock tests run on Linux. No physical mobile, macOS, Windows, ARM, browser E2E or container runtime validation. Existing security limitations in HARDENING_0311.md and CONNECTED_032.md remain. No external AI calls or costs.
