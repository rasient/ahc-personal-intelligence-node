# Known issues and limitations — 0.4.6 (developer preview, NOT a beta)
Supersedes KNOWN_ISSUES_040 (still valid where not contradicted). Details: `AUDIT_045.md`, `SECURITY_FINDINGS_046.md`, `BETA_ASSESSMENT_046.md`.

1. **Database is not encrypted at rest** (no SQLCipher available). Use full-disk encryption. Backups are not encrypted either.
2. Real FastAPI was never run in this build; all API tests/e2e ran on a TEST-ONLY shim over Starlette (`tests/compat/fastapi`). Not equivalent to real validation. First action on a networked machine: `pip install -e ".[dev]" && pytest -q`.
3. Key protection is software only (0600 file or passphrase wrapping). OS/hardware key stores are not implemented.
4. Restore crash safety is verified for process kills at 4 points, not for power loss/fsync reordering.
5. After a restore the owner token must be re-issued (`reset-owner-token`); tokens issued after the backup do not exist.
6. Device sync UI is raw JSON with typed confirmations; no browser tests for device sync or the client gateway.
7. No Web Crypto/WebAuthn browser client (the gateway page is token-only; Ed25519 proof works for scripted clients).
8. Bundle sync: duplicates on re-import, no update/deletion sync, version high-water marks recorded at receive time.
9. Linux x86-64 + Chromium only. Windows, macOS, ARM, mobile, Firefox, Safari, Docker: untested.
10. Dependencies unpinned, no lock file/hashes; Docker image never built.
11. Python 3.11/3.12 could not be run in full (environment).
12. Code style debt: very dense modules (`distributed.py`, `bundles.py`, `client_access.py`).
13. Code coverage was measured with the stdlib `trace` module (line coverage), not branch coverage.
