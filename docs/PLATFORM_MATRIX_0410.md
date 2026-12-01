# Platform matrix (0.4.10)
Levels: A architecturally supported · I implemented · T automatically tested here · P physically validated.

| Platform | A | I | T | P |
|---|---|---|---|---|
| Linux x86-64, CPython 3.13 | ✓ | ✓ | ✓ | ✓ (this sandbox) |
| CPython 3.11 / 3.12 | ✓ | ✓ | ✗ (deps missing offline; import-level only) | ✗ |
| Windows / macOS / Linux ARM | ✓ | ✓ (portable code) | ✗ | ✗ |
| Chromium 158 (Playwright) | ✓ | ✓ | ✓ | – |
| Firefox / Safari / mobile browsers | ✓ | ✓ | ✗ | ✗ |
| Docker image | ✓ | ✓ (Dockerfile) | ✗ (no daemon) | ✗ |
| GitHub Actions matrix | ✓ | ✓ (config) | ✗ never run remotely | ✗ |
| OS keystores / TPM / Android / iOS | ✓ (plan only) | ✗ | ✗ | ✗ |
Web Crypto Ed25519 works only in a secure context (https/localhost) and a browser that supports it.
