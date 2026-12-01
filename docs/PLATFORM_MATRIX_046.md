# Platform support matrix (0.4.6)
Four separate levels — a cell is never upgraded by inference:
**A** architecturally supported (design allows it) · **I** implemented (code path exists) · **T** automatically tested (in this build) · **P** validated on a physical platform.

| Platform | A | I | T | P | Evidence / note |
|---|---|---|---|---|---|
| Linux x86-64, Python 3.13 | yes | yes | **yes** | yes (the build machine itself, a cloud container) | 285 pytest, 22 Node, 68+72 browser checks |
| Linux, Python 3.11 / 3.12 | yes | yes | **no** | no | interpreters here lack `fastapi`/working `cryptography`; only partial unittest runs (`logs/unittest_py3.1*.log`) — environmental, not a result |
| Windows | yes | partial (msvcrt lock, `icacls` permission code, no-op dir fsync) | no | no | never run |
| macOS | yes | partial (POSIX paths) | no | no | never run |
| ARM / ARM64, Raspberry Pi, NAS | yes (pure Python + SQLite + `cryptography`) | yes | no | no | never run |
| Docker / containers | yes | recipe only | no | no | image never built; API is loopback-only so published ports cannot reach it |
| Android / iOS / iPadOS / ChromeOS | yes (PWA, same-origin web UI) | PWA only, no native client | no | no | no mobile browser run; 375 px layout checked in desktop Chromium only |
| Browsers | Chromium yes | yes | **Chromium only** | no | Firefox/Safari never run |
| GPU / NPU AI back-ends | yes (provider seam) | **no adapters** | no | no | only Ollama/llama.cpp HTTP adapters |
| Hardware / OS key stores (DPAPI, Keychain, Secret Service, Android Keystore, Secure Enclave, TPM, HSM) | yes (KeyStore seam) | **no** | no | no | `vault-status` prints "not implemented" |
| Web Crypto / WebAuthn client | yes | **no** | no | no | gateway page is token-only |
| Wearables, XR, robotics, IoT, cloud/edge | architecture only | no | no | no | nothing claimed |
