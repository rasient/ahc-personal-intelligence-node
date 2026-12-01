# AHC Development Orchestrator (0.1.0)

Purpose: execute the machine-readable plan (`development/plan.json`, 67 tasks, 0.4.10 → 1.0.0) task by task, with durable
state, governance, local Git automation and evidence-based completion. It is a **coordinator**, not an AI: it runs
commands, parses test results, and (optionally) asks AI providers for patches. AI output is untrusted text.

## Cycle (per `run`)
1. lock (`run.lock`, one live orchestrator per state dir) → recover interrupted tasks (`RUNNING/TESTING/REVIEWING/REPAIRING` → `READY`, logged)
2. load + validate plan (cycles, unknown deps, missing fields, empty test runs rejected); sync with state (changed task definition invalidates a COMPLETED task)
3. `refresh`: PENDING→READY when deps COMPLETED, environment facts satisfied, L3 approved; otherwise BLOCKED (`dep:`/`env:`) or HUMAN_APPROVAL_REQUIRED
4. pick READY by priority (optional `--parallel N`, compare-and-set start so no task runs twice)
5. run machine checks (acceptance + security) through the governed executor → evidence rows (HMAC-authenticated)
6. all pass → (independent review if required) → COMPLETED. Fail → repair loop with a provider, else BLOCKED/FAILED + handoff file
7. next task; stop on `STOP` file / Ctrl-C (current task finishes; interrupted state is recoverable)

## Components → modules
| Component | Module |
|---|---|
| Planner, Dependency Resolver | `plan.py` |
| Scheduler, Execution Engine, Repair Loop | `engine.py` |
| State Store, Recovery Manager | `state.py` |
| Governance Engine | `governance.py` |
| Test Runner, command execution | `executor.py` |
| Patch Manager | `patch.py` |
| Git Manager | `git_manager.py` |
| AI Provider Adapters | `providers.py` |
| Context Builder | `context.py` |
| Release Gate Engine | `release_gate.py` |
| Resource Budget Manager | `budget.py` |
| Reporting, Human Approval Interface | `reporting.py`, `run.py` (`status`, `approve`, `handoff`) |
Not separate components (merged on purpose, to avoid needless complexity): Independent Review Engine (in `engine._independent_review`), Security Auditor (= `security_checks` of each task + governance).

## States
PENDING → READY → RUNNING → TESTING → (REVIEWING) → COMPLETED; REPAIRING loops back to TESTING; BLOCKED / HUMAN_APPROVAL_REQUIRED / FAILED as in `state.ALLOWED`.
COMPLETED needs authenticated passing evidence for **every** check of the task, recorded after the latest RUNNING transition. FAILED needs explicit `retry`.

## Security model (what is and is not guaranteed)
* Commands: argv lists only, allow-list (`python -m pytest|unittest`, workspace `.py`, `node --test`, a restricted `git`). No shell, no network tools, no installers, no docker, no `git push/force/config/reset`.
* Environment scrubbed (no tokens/keys); stdin closed; timeouts kill the process group; POSIX rlimits (CPU, file size). **Not a sandbox**: tests run local trusted code with your user rights; no network namespace isolation.
* Writes: AI patches are validated before applying (no binary/symlink/rename, size, paths); secret/internal paths denied; protected paths (governance, orchestrator, release gate, plan, security code, workflows, test infrastructure) need a human L3 approval `<task>+protected` and then also a forced independent review.
* Test weakening (deleted tests, skip/xfail, `assert True`, fewer test definitions, decreased test count) is rejected.
* Prompt injection: repository/log text is fenced as `<untrusted-data>` and scanned (findings recorded); model output is only parsed as `{summary, diff}`; every other key is ignored. Nothing parsed from AI text can change state, approvals, budgets or releases.
* L3: approval record = exact typed phrase bound to the plan hash, interactive terminal only. **Limit:** a process with its own pty and access to the plan could imitate it; run AI agents without a terminal and without write access to `.ahc-development/`.
* State integrity: SQLite + hash-chained transition log + HMAC evidence (`python development/run.py verify`). **Limit:** the key sits next to the DB — this detects accidents and keyless edits, not a full-access attacker.
* Release: `release_authorized` is hard-coded false; the gate can only report eligibility for a *local* release; publication is never decided by software.
