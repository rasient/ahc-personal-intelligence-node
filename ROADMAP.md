# Community handoff and roadmap

Current application: 0.4.10. Development infrastructure: r3. No stable release is claimed.

1. Security and platform validation (0.5): real final regression, SQLCipher, OS key storage, restore safety, reproducible dependency lock, sandbox, CI and platform verification.
2. Personal intelligence (0.6): memory, provenance, retrieval, knowledge, decisions and project/task integration.
3. Autonomous execution (0.7): bounded workflows, scheduling, recovery and explicit permission boundaries.
4. Connectivity (0.8): secure device synchronization and optional provider/application adapters.
5. Release candidate (0.9): integration, accessibility, performance, installation, upgrade and recovery validation.
6. Stable Personal Intelligence Node (1.0): only after measurable release gates pass.

The 67-task machine-readable plan is in `development/plan.json`. It is a historical starting point, not proof of implementation. Start with `docs/R3.md`, `docs/NEXT_TASKS.md` and `docs/ORCHESTRATOR_KNOWN_LIMITS.md`. Do not bypass blocked gates or treat mocked AI as live validation. No ongoing maintainer commitment is implied.
