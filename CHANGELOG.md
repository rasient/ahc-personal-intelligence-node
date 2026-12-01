# Changelog

## Development program r2 (application version stays 0.4.10)
- New: Development Orchestrator 0.1.0 (`development/`), 67-task plan 0.4.10 -> 1.0.0, 117 orchestrator tests, cross-platform browser-suite runner, `tests/test_v050_restore_logging.py`, docs ORCHESTRATOR*.md, AI_INTEGRATION_GUIDE.md, DECISIONS_1000.md.
- Not implemented (blocked, honest): DB encryption, native keystores, real-FastAPI/Docker/remote-CI evidence, any real AI provider run.

## 0.4.10 – Pre-Beta Security & Release Hardening
- Fix F-A (HIGH): restore onto a device without a live DB now revokes all archive tokens.
- Fix F-B (MEDIUM): foreign-lineage tokens revoked on restore over a live DB.
- New tests: `tests/test_v0410_restore.py`; real-browser e2e for the Web Crypto client gateway (25 checks) and the sync GUI (17); CI `browser-e2e` job (never executed remotely).
- Docs: *_0410.md (audit, findings, beta assessment = NOT reached, platform matrix, encryption/key mgmt, backup/restore, install, known issues, test report, decisions, next steps).

## 0.1.3 – Universal Human Interface (developer preview)
- NEW: dependency-free web UI + PWA, served same-origin at `/ui/` (`src/ahc_node/ui/`, `src/ahc_node/ui.py`). Hungarian + English, light/dark/system theme, responsive (desktop sidebar / mobile bottom bar), keyboard + screen-reader oriented markup. See docs/UI_013.md.
- NEW: all 20 requested UI areas: dashboard, login/token management, memory create/view/edit, search, provenance + confidence, human review queue, version history, decision registry, governance levels L1/L2/L3, audit log + chain verification, actors/permissions, import, export, soft delete, explicit purge, backup, settings/privacy.
- Backend: only `mount_ui(app)` + exemption of static `/ui/` GETs from the *API* rate budget in `api/app.py`; no new data endpoint, no schema change (migrations 0001–0007 untouched). Version bump to 0.1.3.
- Frontend security: token in memory only (opt-in sessionStorage), no localStorage/cookies/IndexedDB, strict CSP (`default-src 'none'`, no inline script/style), no innerHTML anywhere, service worker caches only static shell. See docs/SECURITY_013.md.
- Tests: tests/test_v013_ui.py (backend/UI), tests/frontend/ui.test.mjs (Node), tests/browser/e2e.mjs (68 browser checks, Playwright/Chromium), test-only Starlette harness (tests/harness). Existing `test_v012.py` / `test_v0122.py` now SKIP (instead of failing at import) where fastapi/httpx are missing.
- Found + fixed during browser verification: a failed login attempt triggered the global 401 handler and wiped the error message (login now probes the token without touching global state).
- NOT done / unchanged: see docs/KNOWN_LIMITATIONS.md (real FastAPI layer was again not executable in the build environment).

# 0.1.1
- Add migration 0005: structured provenance, source, confidence, validity, epistemic type and version snapshots. Legacy records remain UNKNOWN rather than inventing evidence.
- AI cannot assert verified facts; human evidence references required (not independently verified). Edits reset evidence metadata unless supplied anew.
- Add compatible three-level governance projection; technical-delegated approvals require a note. Legacy storage classes retained. Category classification is not semantic enforcement of arbitrary actions.
- Restrict deleted history to owner; export audit anchor includes export event.
- Preserve original migrations and tests. JSON export is not a restore format; use backup.

## 0.1.2 (local development preview)

See docs/SECURITY_012.md for implemented changes, migration instructions, actual test evidence and outstanding limitations.

## 0.1.2.1
- Periodic local audit checkpoints, export checkpoint, restore branch linkage and proxy-header hardening. See docs/SECURITY_0121.md.

## 0.1.2.2
- Owner-only pending memory import, explicit logical purge, authenticated portable file encryption, validation redaction. See docs/SECURITY_0122.md.

## 0.2.0
Owner-only AI gateway, local adapters, opt-in external providers, bounded memory context and chat UI. See docs/AI_020.md.

## 0.2.2
Local-only orchestration; see docs/AI_022.md.

## 0.2.3
Integration hardening and validation; see docs/VALIDATION_023.md.

## 0.3.0
Manual encrypted device exchange preview; see docs/DISTRIBUTED_030.md.

## 0.3.1
Device key wrapping, identity rotation, restore trust reset, inbox purge and bilingual device UI. See docs/DISTRIBUTED_031.md.

## 0.3.1.1
See docs/HARDENING_0311.md for security changes and restore data-loss caveat.

## 0.3.2
Private opt-in TLS 1.3 sync receiver and owner-confirmed network send. See docs/CONNECTED_032.md.

## 0.3.3
Maintenance lease, TLS socket watchdog, outbound capacity, explicit vault retirement. See docs/RELIABILITY_033.md and docs/WINDOWS_ANDROID_033.md.

## 0.3.4
Universal platform adapter, capability discovery, protocol 1.0 and container recipe. See docs/PLATFORM_034.md.

## 0.4.0 – Personal Intelligence Integration (developer preview)
- NEW migration 0009 (additive; 0001–0008 untouched, existing data preserved): projects, tasks (+dependencies, append-only history), generic links, decision options/reviews/follow-ups, ai_runs.
- NEW: Personal Intelligence Dashboard (9 sections), tasks/projects with priorities, deadlines, dependencies and cycle checks, AI-suggested tasks as unconfirmed proposals, memory↔conversation/decision/task links, contradiction candidates, decision intelligence (options comparison, reviews incl. independent local-AI review, human acknowledgement, retrospective review, follow-up date), local-only multi-AI delegation with budget and preserved divergent opinions, workflows derive/delegate/suggest.
- Security: new permission `task` (`task:confirm` AI-forbidden); `/docs`, `/redoc`, `/openapi.json` disabled; clear loopback-only message; audit detail allow-list extended (ids/enums only).
- Tests: 258 pytest (+56 subtests), 255 unittest, 22 Node, 68 + 72 browser checks; mutation probing 26 mutants, all killed after added tests. Browser harness now runs the real `create_app`.
- Docs: AUDIT_034, ARCHITECTURE_040, SECURITY_040, TEST_040, PLATFORM_MATRIX_040, INSTALL_USAGE_040, KNOWN_ISSUES_040, NEXT_STEPS_040, DECISIONS (D-040-1…14).
- NOT done: real-FastAPI run, Docker validation, other OS/browsers, sync of tasks/decisions, DB encryption. See KNOWN_ISSUES_040.


## 0.4.1
See docs/RELIABILITY_041.md for changes, test evidence and limitations.

## 0.4.2
Format 2 graph snapshots, explicit review, replay tracking, atomic copies. See docs/DISTRIBUTED_042.md.

## 0.4.3
Separate experimental private HTTPS read-only client gateway; see docs/CLIENT_ACCESS_043.md.

## 0.4.4
Versioned links/dependencies, same-version conflict rejection, compensating bundle undo, pre-swap anchor archival. See docs/CONSISTENCY_044.md.

## 0.4.5

Optional Ed25519 client proof, undo followup guard, durable anchor writes and restore high-water preservation. See docs/PRIVACY_045.md.

## 0.4.1 – 0.4.5 (by ChatGPT, audited in docs/AUDIT_045.md)
Reliability/governance, unified distributed intelligence (bundles), TLS client gateway with optional Ed25519 proof, consistency/undo, privacy readiness.

## 0.4.6 – Independent audit + hardening (developer preview, NOT 0.5.0 Beta)
- Audit of the uploaded 0.4.5 ZIP: docs/AUDIT_045.md (15 findings, no CRITICAL). Verdict on beta: docs/BETA_ASSESSMENT_046.md — conditions NOT met.
- FIX F-02: restore no longer revives revoked tokens / disabled actors / removed grants (grants can only narrow).
- FIX F-03: crash-safe restore (durable intent record, roll-forward recovery at startup, anchor replaced not deleted); real subprocess crash tests.
- FIX F-04/F-05: failed client-gateway authentication is audited (reason codes, rate limited); a failed proof burns the challenge.
- NEW F-06: optional passphrase-wrapped device vault (scrypt + AES-256-GCM), no silent downgrade, `vault-status`/`vault-protect`, honest capability report; OS/hardware key stores NOT implemented.
- TEST ARCHITECTURE F-07: inherited test classes replaced by setup-only fixtures: 381 → 253 runs for the same 236 distinct test bodies; +32 new tests (285 total). Mutation probing of the new/changed security code.
- NOT done: database encryption at rest (no SQLCipher; plan in docs/ENCRYPTION_PLAN_046.md), guided sync GUI, Web Crypto client, real-FastAPI run, other platforms.


## 0.4.7
Portable encrypted backups, persistent storage policy adapter, restore-only actor restriction. See docs/STORAGE_047.md. Live database remains plaintext.

## 0.4.8
Guided sync, inbox review, ephemeral Web Crypto client, onboarding and encrypted backup guidance. See docs/UX_048.md.

## 0.4.9
See docs/VALIDATION_049.md for validation scope and remaining blockers.
