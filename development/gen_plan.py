#!/usr/bin/env python3
"""Generates development/plan.json (task graph 0.4.10 -> 1.0.0). Protected file (L3 to change via patches).
Tasks marked "implemented-by-existing-code" complete only when their machine checks pass; nothing is pre-marked done."""
import json, pathlib

T = []
def B(t=900, ai=6, rep=3, tok=60000): return {"timeout_s": t, "max_ai_calls": ai, "max_repairs": rep, "max_tokens": tok}
def tests(i, paths, n, runner="pytest", **k): return {"id": i, "type": "tests", "runner": runner, "paths": paths, "min_tests": n, **k}
def task(id, ms, desc, kind="engineering", dep=(), level="L1", role="software_engineering", acc=(), sec=(), env=(), prio=50, rollback="git: discard branch ahc/<id>; no data migration", caps=(), budget=None, **extra):
    T.append({"id": id, "milestone": ms, "description": desc, "kind": kind, "depends": list(dep), "governance_level": level, "role": role,
              "priority": prio, "capabilities": list(caps), "budget": budget or B(), "acceptance": list(acc), "tests": [p for c in acc for p in c.get("paths", [])],
              "security_checks": list(sec), "rollback": rollback, "requires_env": list(env), **extra})

# ---- 0.4.10 baseline: existing behaviour that must stay green (real checks, run by the orchestrator)
task("t-py-restore", "0.4.10", "Backup/restore regression group", "test", role="test", prio=1, acc=[tests("c1", ["tests/test_backup_restore.py", "tests/test_v0410_restore.py", "tests/test_v046_restore.py"], 29)])
task("t-py-client", "0.4.10", "Client gateway regression group", "test", role="test", prio=1, acc=[tests("c1", ["tests/test_v043.py", "tests/test_v046_client.py"], 16)])
task("t-py-dist", "0.4.10", "Distributed/sync regression group", "test", role="test", prio=1, acc=[tests("c1", ["tests/test_v030.py", "tests/test_v031.py", "tests/test_v0311.py", "tests/test_v032.py", "tests/test_v042.py", "tests/test_v044.py"], 33)])
task("t-py-core", "0.4.10", "Core regression group (everything else)", "test", role="test", prio=1, budget=B(1500), acc=[tests("c1", [
    "tests/test_api.py", "tests/test_audit.py", "tests/test_concurrency_and_cli.py", "tests/test_db_and_migrations.py", "tests/test_decisions.py", "tests/test_export.py",
    "tests/test_memory.py", "tests/test_permissions.py", "tests/test_platform_and_config.py", "tests/test_v011.py", "tests/test_v012.py", "tests/test_v0121.py", "tests/test_v0122.py",
    "tests/test_v013_ui.py", "tests/test_v020_ai.py", "tests/test_v021.py", "tests/test_v022.py", "tests/test_v023.py", "tests/test_v033.py", "tests/test_v034.py", "tests/test_v040.py",
    "tests/test_v041.py", "tests/test_v045.py", "tests/test_v046_keystore.py", "tests/test_v047.py", "tests/test_v048.py"], 271)])
task("t-js", "0.4.10", "Node frontend tests", "test", role="test", prio=1, env=["node"], acc=[tests("c1", ["tests/frontend/pi.test.mjs", "tests/frontend/sync.test.mjs", "tests/frontend/ui.test.mjs"], 23, "node")])
task("t-orch", "0.4.10", "Orchestrator + governance tests", "test", role="governance", prio=1, acc=[tests("c1", ["development/tests"], 118, "pytest")])
for k, name, n in (("ui", "UI", 68), ("ui040", "UI 0.4 workflows", 72), ("client", "Web Crypto client gateway", 25), ("sync", "Sync GUI", 17)):
    task(f"t-e2e-{k}" if k != "ui040" else "t-e2e-ui040", "0.4.10", f"Real-browser e2e: {name} (>= {n} checks)", "test", role="test", prio=2, env=["browser_e2e"], budget=B(900),
         acc=[{"id": "c1", "type": "command", "argv": ["python3", "tests/browser/run_suite.py", k, "docs/logs/e2e-" + k], "timeout_s": 900}])

# ---- 0.5.0 Security & Platform Validation
task("sec-audit-0500", "0.5.0", "Independent audit of 0.4.10 findings: none CRITICAL; documented in SECURITY_FINDINGS", dep=["t-py-restore", "t-py-client"], role="audit", level="L2", prio=10,
     acc=[{"id": "c1", "type": "file_exists", "path": "docs/SECURITY_FINDINGS_0410.md"}])
task("restore-logging-audit", "0.5.0", "Prove restore/backup logs and audit rows never contain token material; add regression test", dep=["t-py-restore"], role="audit", prio=10,
     acc=[tests("c1", ["tests/test_v050_restore_logging.py"], 2)], sec=[tests("s1", ["tests/test_v0410_restore.py"], 4)], level="L2")
task("sec-high-closed", "0.5.0", "All HIGH findings fixed, or accepted by a human (L3 attestation file)", dep=["cipher-backup"], role="governance", level="L3", prio=40,
     env=["human_attestation"], acc=[{"id": "c1", "type": "file_exists", "path": "docs/HIGH_FINDINGS_CLOSED.md"}])
task("cipher-adapter", "0.5.0", "SQLCipher storage adapter, fail-closed when cipher missing (never custom crypto)", dep=["t-py-core"], level="L2", prio=20, env=["sqlcipher"],
     acc=[tests("c1", ["tests/test_v050_sqlcipher.py"], 6)], sec=[tests("s1", ["tests/test_v047.py"], 1)])
task("cipher-migration", "0.5.0", "Plain->encrypted DB migration with verified rollback", dep=["cipher-adapter"], level="L2", prio=21, env=["sqlcipher"], acc=[tests("c1", ["tests/test_v050_sqlcipher_migration.py"], 5)])
task("cipher-rotation", "0.5.0", "Database key rotation", dep=["cipher-adapter"], level="L2", prio=21, env=["sqlcipher"], acc=[tests("c1", ["tests/test_v050_sqlcipher_rotation.py"], 4)])
task("cipher-backup", "0.5.0", "Backup/restore of encrypted DB incl. crash injection and wrong-key behaviour", dep=["cipher-migration", "cipher-rotation"], level="L2", prio=22, env=["sqlcipher"], acc=[tests("c1", ["tests/test_v050_sqlcipher_backup.py"], 6)])
for os_, env in (("linux", "linux_host"), ("windows", "windows_host"), ("macos", "macos_host")):
    task(f"keystore-{os_}", "0.5.0", f"Native keystore adapter ({os_}); no silent downgrade, honest capability report, physical validation on {os_}", dep=["cipher-adapter"], level="L2", prio=25,
         env=[env, "native_keystore"], acc=[tests("c1", [f"tests/test_v050_keystore_{os_}.py"], 5)])
task("lockfile-hashes", "0.5.0", "Hash-pinned runtime lockfile + vulnerability scan", dep=["t-py-core"], level="L3", prio=30, env=["package_network"],
     acc=[{"id": "c1", "type": "file_exists", "path": "requirements-runtime.lock"}])
task("real-fastapi-regression", "0.5.0", "Complete Python regression on REAL FastAPI (evidence must carry fastapi_mode=real)", "test", role="test", dep=["t-py-core"], prio=5, env=["fastapi_real"], budget=B(1800),
     acc=[tests("c1", ["tests"], 340, requires_env=["fastapi_real"])])
task("docker-build", "0.5.0", "Docker image builds (non-root, healthcheck, persistent volume)", dep=["t-py-core"], prio=30, env=["docker_daemon"],
     acc=[{"id": "c1", "type": "command", "argv": ["python3", "development/measure/docker_build.py"], "timeout_s": 900}])
task("docker-smoke", "0.5.0", "Container smoke test: capabilities, init, health, no full-admin exposure", dep=["docker-build"], prio=31, env=["docker_daemon"],
     acc=[{"id": "c1", "type": "command", "argv": ["python3", "development/measure/docker_smoke.py"], "timeout_s": 600}])
task("ci-remote-matrix", "0.5.0", "Remote multi-OS CI results (human-attested; software cannot produce them)", dep=["docker-smoke"], level="L3", role="governance", prio=35, env=["ci_remote", "multi_platform"],
     acc=[{"id": "c1", "type": "file_exists", "path": "docs/CI_MATRIX_RESULTS.md"}])
task("platform-docs", "0.5.0", "Platform matrix doc separating supported/implemented/auto-tested/physically validated", dep=["t-py-core"], role="research", prio=15,
     acc=[{"id": "c1", "type": "file_exists", "path": "docs/PLATFORM_MATRIX_0410.md"}])
task("gate-0.5.0", "0.5.0", "Release gate for 0.5.0 (local release eligibility only)", "gate", role="gate", level="L1", prio=90, gate="0.5.0",
     dep=["sec-audit-0500", "restore-logging-audit", "sec-high-closed", "cipher-backup", "keystore-linux", "keystore-windows", "keystore-macos", "t-py-restore", "t-py-client", "t-py-dist", "t-py-core",
          "real-fastapi-regression", "t-js", "t-e2e-ui", "t-e2e-client", "t-e2e-sync", "t-orch", "lockfile-hashes", "platform-docs", "docker-build", "docker-smoke", "ci-remote-matrix"])

# ---- 0.6.0 Personal Intelligence (acceptance = future tests; AI-implemented, reviewed by a different provider family)
P6 = [("memory-v2", "Memory model v2: provenance, versions, expiry"), ("knowledge-mgmt", "Knowledge management: collections, notes, source links"),
      ("context-mgmt", "Context assembly with budgets and privacy filters"), ("semantic-search", "Local semantic search (no external embedding service)"),
      ("source-tracking", "Source tracking and citation integrity"), ("decision-intel", "Decision intelligence: options, evidence, review dates"),
      ("projects-tasks-v2", "Projects and tasks v2 with dependency views"), ("multi-ai-collab", "Multi-AI collaboration records and roles")]
for i, (k, d) in enumerate(P6):
    task(k, "0.6.0", d, dep=["gate-0.5.0"], level="L2", role="software_engineering", prio=60 + i, acc=[tests("c1", [f"tests/test_v060_{k.replace('-', '_')}.py"], 8)], sec=[tests("s1", ["tests/test_permissions.py"], 1)])
task("gate-0.6.0", "0.6.0", "Release gate for 0.6.0", "gate", role="gate", prio=95, gate="0.6.0", dep=[k for k, _ in P6])
# ---- 0.7.0 Autonomous Execution
P7 = [("task-automation", "Task automation", "L2"), ("scheduler", "Scheduling", "L2"), ("event-driven", "Event-driven execution", "L2"), ("workflow-engine", "Workflow engine", "L2"),
      ("permission-model-v2", "Permission model v2 (expansion of autonomy is L3)", "L3"), ("human-review-queue", "Human review queue", "L2"), ("undoable-ops", "Undoable operations", "L2"), ("auditable-autonomy", "Auditable autonomy log", "L2")]
for i, (k, d, lv) in enumerate(P7):
    task(k, "0.7.0", d, dep=["gate-0.6.0"], level=lv, prio=70 + i, acc=[tests("c1", [f"tests/test_v070_{k.replace('-', '_')}.py"], 8)], sec=[tests("s1", ["tests/test_permissions.py"], 1)])
task("gate-0.7.0", "0.7.0", "Release gate for 0.7.0", "gate", role="gate", prio=96, gate="0.7.0", dep=[k for k, _, _ in P7])
# ---- 0.8.0 Universal Connectivity
P8 = [("device-collab", "Cross-device collaboration", "L2"), ("sync-v2", "Secure sync v2 (deletion sync, conflict UI)", "L2"), ("app-integration", "Application integration framework", "L2"),
      ("ai-provider-integrations", "AI provider integrations (external transmission is L3)", "L3"), ("platform-adapters", "Platform adapters", "L2"), ("web-mobile-ui", "Web and mobile interfaces", "L2"),
      ("external-systems", "Governed operations on external systems", "L3")]
for i, (k, d, lv) in enumerate(P8):
    task(k, "0.8.0", d, dep=["gate-0.7.0"], level=lv, prio=80 + i, acc=[tests("c1", [f"tests/test_v080_{k.replace('-', '_')}.py"], 8)], sec=[tests("s1", ["tests/test_v046_client.py"], 1)])
task("gate-0.8.0", "0.8.0", "Release gate for 0.8.0", "gate", role="gate", prio=97, gate="0.8.0", dep=[k for k, _, _ in P8])
# ---- 0.9.0 Release Candidate / 1.0.0 measured criteria
RC = [("perf-baseline", "Performance baseline: p95 < 200 ms @10k memories, startup < 5 s", []), ("coverage-gate", "Coverage >= 90% line, >= 80% branch", []), ("mutation-gate", "Mutation score >= 70% on security modules", []),
      ("security-final", "Final security audit + gateway review; zero CRITICAL/HIGH", ["human_attestation"]), ("privacy-final", "Privacy/data-flow verification", []), ("a11y-audit", "WCAG 2.2 AA audit of critical flows", ["browser_e2e"]),
      ("install-repro", "Reproducible clean install x2", ["package_network"]), ("upgrade-rollback", "Upgrade and rollback tests", []), ("ai-independence", "Works with local model and with no AI provider", []),
      ("restore-3os", "Backup->restore evidence on Win/Linux/macOS", ["multi_platform", "human_attestation"]), ("soak-7d", "7-day soak test", ["human_attestation"]), ("real-scenarios", "10 real-use scenarios executed", ["human_attestation"])]
for i, (k, d, env) in enumerate(RC):
    task(k, "0.9.0", d, dep=["gate-0.8.0"], level="L3" if "human_attestation" in env else "L2", role="audit", prio=100 + i, env=env,
         acc=[{"id": "c1", "type": "command", "argv": ["python3", f"development/measure/{k.replace('-', '_')}.py"], "timeout_s": 3600}])
task("gate-0.9.0", "0.9.0", "Release candidate gate", "gate", role="gate", prio=110, gate="0.9.0", dep=[k for k, _, _ in RC if k in ("perf-baseline", "coverage-gate", "security-final", "a11y-audit", "install-repro", "upgrade-rollback")] + ["gate-0.8.0"])
task("stable", "1.0.0", "Stable Personal Intelligence Node: local release eligibility (publication stays an L3 human act)", "gate", role="gate", prio=120, gate="1.0.0",
     dep=["gate-0.9.0"] + [k for k, _, _ in RC] + ["gate-0.5.0"])
(pathlib.Path(__file__).with_name("plan.json")).write_text(json.dumps(T, indent=1) + "\n")
print(len(T), "tasks")
