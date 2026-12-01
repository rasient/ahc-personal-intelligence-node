"""Release Gate Engine. Criteria are code. A criterion is met only when the named tasks are COMPLETED with authenticated
evidence AND the extra evidence predicates hold. The gate can say "eligible for LOCAL release"; it can never authorize
public publication (always an L3 human act) and nothing here can be set by an AI."""
from .common import now

PUBLIC_PUBLICATION_AUTHORIZED = False   # constant: publication is never decided by software


def _crit(i, text, tasks=(), real_fastapi=(), human=False):
    return {"id": i, "text": text, "tasks": list(tasks), "real_fastapi": list(real_fastapi), "human": human}

CRITERIA = {
 "0.5.0": [
  _crit("no-critical", "No open CRITICAL finding (audit task completed)", ["sec-audit-0500"]),
  _crit("high-fixed", "All HIGH findings fixed or formally accepted by a human (L3)", ["sec-high-closed"]),
  _crit("db-encryption", "Whole-database encryption works, is tested, fails closed (SQLCipher)", ["cipher-adapter", "cipher-migration", "cipher-rotation", "cipher-backup"]),
  _crit("key-mgmt", "Secure key management: native keystore adapters validated on their platforms", ["keystore-linux", "keystore-windows", "keystore-macos"]),
  _crit("backup-restore", "Backup/restore tested incl. crash recovery", ["t-py-restore", "restore-logging-audit"]),
  _crit("py-regression", "Full Python regression green", ["t-py-restore", "t-py-client", "t-py-dist", "t-py-core"]),
  _crit("real-fastapi", "Full regression green on REAL FastAPI", ["real-fastapi-regression"], real_fastapi=["real-fastapi-regression"]),
  _crit("js", "Full JS tests green", ["t-js"]),
  _crit("browser", "Critical workflows validated in a real browser", ["t-e2e-ui", "t-e2e-client", "t-e2e-sync"]),
  _crit("governance", "Governance preserved (orchestrator + governance tests green)", ["t-orch"]),
  _crit("repro-install", "Reproducible install with hash-pinned dependencies", ["lockfile-hashes"]),
  _crit("platform-docs", "Precise platform documentation", ["platform-docs"]),
  _crit("ci-docker", "Actual multi-platform CI and Docker results", ["docker-build", "docker-smoke", "ci-remote-matrix"]),
 ],
 "1.0.0": [
  _crit("m050", "0.5.0 criteria all met", ["gate-0.5.0"]),
  _crit("stability-soak", "7-day soak: zero data-loss events, zero unrecovered crashes", ["soak-7d"], human=True),
  _crit("perf", "p95 API latency < 200 ms at 10k memories on the reference machine; startup < 5 s (measured)", ["perf-baseline"]),
  _crit("coverage", "Line coverage >= 90% and branch coverage >= 80% on src/ahc_node (measured)", ["coverage-gate"]),
  _crit("mutation", "Mutation score >= 70% on security modules (tool run)", ["mutation-gate"]),
  _crit("security-clean", "Zero open CRITICAL/HIGH; external pentest-style review of the client gateway documented", ["security-final"]),
  _crit("privacy", "Privacy review: no sensitive data leaves device without L3; data-flow doc verified by tests", ["privacy-final"]),
  _crit("restore-3os", "Backup->restore round trip evidenced on Windows, Linux and macOS", ["restore-3os"], human=True),
  _crit("a11y", "WCAG 2.2 AA checklist: 100% of critical flows pass (keyboard, contrast, screen-reader labels)", ["a11y-audit"]),
  _crit("install-repro", "Clean-machine install twice yields identical dependency set (hashes) and passing smoke test", ["install-repro"]),
  _crit("upgrade", "Upgrade + rollback path tested from 0.4.x and 0.9.x data", ["upgrade-rollback"]),
  _crit("scenarios", "Real-use scenarios (>= 10 documented) executed", ["real-scenarios"], human=True),
  _crit("model-independence", "Works end-to-end with a local model and without any AI provider", ["ai-independence"]),
 ],
}
CRITERIA["0.9.0"] = [c for c in CRITERIA["1.0.0"] if c["id"] in ("m050", "perf", "coverage", "security-clean", "a11y", "install-repro", "upgrade")]


def _milestone_criteria(milestone, plan):
    """0.6/0.7/0.8: every non-gate task of that milestone must be COMPLETED with evidence (measurable, derived from the plan)."""
    ids = [t for t, d in plan.tasks.items() if d["milestone"] == milestone and d["kind"] != "gate"]
    return [_crit(f"all-{milestone}-tasks", f"All {milestone} tasks completed with authenticated evidence", ids)] if ids else []


def evaluate(milestone, state, plan):
    out = []
    for c in (CRITERIA.get(milestone) or _milestone_criteria(milestone, plan)):
        why = []
        for t in c["tasks"]:
            if t not in plan.tasks: why.append(f"task {t} not in plan"); continue
            st = state.status(t)
            if st != "COMPLETED": why.append(f"{t} is {st}"); continue
            ev = [e for e in state.evidence(t) if e["passed"] and not e["check_id"].startswith("_")]
            if not ev: why.append(f"{t}: no passing evidence")
            if t in c["real_fastapi"] and not all(e["data"].get("fastapi_mode") == "real" for e in ev if e["kind"] == "tests"):
                why.append(f"{t}: evidence was not produced on real FastAPI")
        out.append({"id": c["id"], "text": c["text"], "met": not why, "why": why})
    return {"milestone": milestone, "criteria": out, "eligible_for_local_release": bool(out) and all(c["met"] for c in out),
            "public_publication_authorized": PUBLIC_PUBLICATION_AUTHORIZED, "evaluated": now()}
