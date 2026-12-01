# Platform compatibility matrix (0.4.0)

Status words are literal: **Tested** = actually executed in the authoring environment in this release; **Implemented** = code exists, not executed on that platform;
**Experimental** = may work, unverified; **Future** = nothing implemented.

## Operating systems

| Platform | Status | Evidence / note |
|---|---|---|
| Linux x86-64 (Python 3.13, Chromium) | **Tested** | full pytest 253, unittest 250, Node 22 tests, Playwright e2e 68 + 72 (see `docs/logs/`) |
| Linux x86-64 (Python 3.12) | **Partially tested** | 192 non-API tests pass; 12 API tests cannot run (fastapi/starlette not installed in that interpreter) |
| Linux x86-64 (Python 3.11) | **Not usable here** | environment's `cryptography` backend is broken (`_cffi_backend` missing); not a product defect, but unverified |
| Windows 10/11 | Implemented (lock backend `msvcrt`, ACL helper) – **untested** | no Windows runner available |
| macOS (Intel/ARM) | Implemented (generic POSIX path) – **untested** | |
| ChromeOS | Experimental (Linux container) – untested | |
| Android | Experimental (Termux, see `WINDOWS_ANDROID_033.md`) – untested | no native client |
| iOS / iPadOS | Future | the web UI needs a reachable node; remote access is intentionally disabled |

## CPU architectures

| Arch | Status |
|---|---|
| x86-64 | Tested (Linux) |
| ARM64 | Implemented (pure Python + sqlite3; capability probe normalises names) – untested |
| x86 32-bit, ARM32 | Recognised by the probe; dependency availability unverified |
| GPU / NPU | **No adapters.** Local models run through Ollama / llama.cpp, which decide on acceleration; AHC does not probe or claim it |

## Form factors / deployment

| Target | Status |
|---|---|
| PC / laptop (local Python venv, browser to `127.0.0.1`) | Tested (Linux) |
| NAS / server / cloud VM | Python install possible, **untested**; REST stays loopback-only (use an SSH tunnel) |
| Docker | Dockerfile exists, **never built** (no daemon, no network in the authoring environment). Container `serve` binds loopback inside the container, so the browser UI is **not reachable by port publishing**; use it for CLI jobs (`init`, `backup`, `capabilities`) or `--network host` on Linux at your own risk |
| Edge / embedded | Future |
| Web / PWA | Tested in Chromium (desktop 1200 px, mobile viewport 375 px, light/dark, HU/EN) |
| Firefox, Safari, mobile browsers | Untested |
| Native clients (mobile/desktop) | Future – none implemented |
| Voice, wearables, XR, robotics, IoT, BCI | Future – nothing implemented, no device control |

## Interface / protocol

* Universal Client Protocol 1.0 = documented `/v1` REST + `GET /v1/capabilities` discovery (owner-only). 0.4.0 adds endpoints additively (`/v1/dashboard`, `/v1/tasks`, `/v1/projects`, `/v1/links`, `/v1/contradictions`, `/v1/workflows/*`, `/v1/decisions/{id}/intelligence|options|reviews|followup`). The OpenAPI document is no longer served (`/docs`, `/redoc`, `/openapi.json` return 404); `docs/API.md` is the contract.
* Remote universal client access is **unsolved by design**: the REST API refuses non-loopback binds; the encrypted device sync channel (`listen-sync`, TLS 1.3 + pin) carries memory records only.
