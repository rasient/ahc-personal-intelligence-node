# Known limitations (orchestrator 0.1.0)
* Not a sandbox (see ORCHESTRATOR.md). No network isolation. Windows/macOS/ARM untested. Docker, SQLCipher, native keystores, real FastAPI, remote CI, local LLMs: not available in the build environment → dependent tasks are BLOCKED, not "done".
* No provider was run against a real model; Codex/Claude invocation is deliberately disabled. The repair loop and independent review are tested only with scripted doubles.
* Worktrees start from `HEAD`: uncommitted user changes are neither included in AI work nor overwritten; a dirty main tree blocks merging (branch `ahc/<task>` is kept).
* Evidence integrity is HMAC with a co-located key. L3 approval can be imitated by a process with a pty.
* Tasks 0.6–1.0 are *specifications as machine checks* (tests/scripts that do not exist yet). They are not implemented features. `development/measure/*` for perf, mutation, privacy, a11y, install, upgrade, soak, scenarios do not exist yet; those tasks stay BLOCKED/pending until written.
* The 1.0.0 gate criteria are measurable but unmeasured.
