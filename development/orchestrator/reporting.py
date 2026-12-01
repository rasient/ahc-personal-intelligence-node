import json, pathlib
from .common import redact, now
from .state import IN_FLIGHT


def status_report(engine):
    st, plan = engine.state, engine.plan
    rows = st.all(); counts = {}
    for r in rows.values(): counts[r["status"]] = counts.get(r["status"], 0) + 1
    blockers = {t: r["reason"] for t, r in rows.items() if r["status"] in ("BLOCKED", "HUMAN_APPROVAL_REQUIRED", "FAILED")}
    nxt = [t for t in engine.ready()][:5]
    current = [t for t, r in rows.items() if r["status"] in IN_FLIGHT]
    tests = {}
    for tid in plan.order:
        for e in st.evidence(tid):
            c = e["data"].get("counts")
            if c: tests[tid + "/" + e["check_id"]] = {"passed": bool(e["passed"]), **c, "mode": e["data"].get("fastapi_mode")}
    return {"generated": now(), "plan_hash": plan.hash[:12], "counts": counts, "current": current, "next_ready": nxt,
            "blockers": blockers, "tests": tests, "integrity_problems": st.verify(), "release_authorized": False}


def render(rep):
    L = [f"AHC development state (plan {rep['plan_hash']})", "  " + ", ".join(f"{k}={v}" for k, v in sorted(rep["counts"].items()))]
    L.append("  running: " + (", ".join(rep["current"]) or "-")); L.append("  next: " + (", ".join(rep["next_ready"]) or "-"))
    if rep["blockers"]:
        L.append("  blockers:")
        for t, r in rep["blockers"].items(): L.append(f"    {t}: {r}")
    if rep["integrity_problems"]: L.append("  INTEGRITY PROBLEMS: " + "; ".join(rep["integrity_problems"]))
    return "\n".join(L)


def write_handoff(engine, tid):
    t = engine.plan.tasks[tid]; sd = engine.sd / "handoffs"; sd.mkdir(exist_ok=True)
    ev = engine.state.evidence(tid)[-6:]
    body = [f"# Handoff: {tid}", f"Milestone {t['milestone']} | level {t['governance_level']} | role {t['role']}", "", t["description"], "",
            "## Acceptance (machine-checked by the orchestrator, not by you)", "```json", json.dumps(t["acceptance"] + t["security_checks"], indent=1), "```",
            "## Rollback", t["rollback"], "## Latest evidence", "```json", redact(json.dumps([{k: e[k] for k in ("check_id", "passed")} | {"data": e["data"]} for e in ev], indent=1))[:6000], "```",
            "## How to answer", "Write `<state>/handoffs/<task>-<n>.response.json` = {\"summary\": \"...\", \"diff\": \"<git unified diff>\"}, then run `python development/run.py resume`.",
            "Nothing you write can mark a task complete, approve L3 items, or change governance."]
    p = sd / f"{tid}.md"; p.write_text("\n".join(body), encoding="utf-8"); return p
