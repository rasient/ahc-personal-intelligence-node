#!/usr/bin/env python3
"""AHC Development Orchestrator CLI.  python development/run.py <command>
Commands: plan | init | status | run [--max-tasks N] [--only ID,..] [--parallel N] | resume | stop | verify | gate MILESTONE
          providers | env | approve TASK | retry TASK | handoff TASK | report"""
import argparse, json, os, pathlib, signal, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from development.orchestrator import release_gate, reporting, providers as P          # noqa: E402
from development.orchestrator.common import OrchestratorError                          # noqa: E402
from development.orchestrator.engine import Engine                                     # noqa: E402
from development.orchestrator.plan import Plan                                         # noqa: E402

ROOT = HERE.parent


def build(args, providers=None):
    ws = pathlib.Path(args.workspace or ROOT)
    return Engine(ws, plan_path=args.plan, state_dir=args.state, providers=providers if providers is not None else default_providers(),
                  max_parallel=getattr(args, "parallel", 1))


def default_providers():
    """Free, local-only providers. Nothing external is configured by default (L3)."""
    return [P.ollama(os.environ.get("AHC_OLLAMA_MODEL", "qwen2.5-coder:7b")), P.llamacpp(), P.codex_cli(), P.claude_code()]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="run.py"); ap.add_argument("--workspace"); ap.add_argument("--plan"); ap.add_argument("--state")
    sp = ap.add_subparsers(dest="cmd", required=True)
    for n in ("plan", "init", "status", "stop", "verify", "providers", "env", "report", "resume"): sp.add_parser(n)
    r = sp.add_parser("run"); r.add_argument("--max-tasks", type=int); r.add_argument("--only"); r.add_argument("--parallel", type=int, default=1)
    for n in ("approve", "retry", "handoff"): sp.add_parser(n).add_argument("task")
    g = sp.add_parser("gate"); g.add_argument("milestone")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        p = Plan.load(a.plan or HERE / "plan.json")
        print(f"plan OK: {len(p.order)} tasks, hash {p.hash[:12]}")
        for t in p.order: print(f"  {p.tasks[t]['milestone']:>6} {t:28} {p.tasks[t]['kind']:11} {p.tasks[t]['governance_level']} <- {','.join(p.tasks[t]['depends']) or '-'}")
        return 0
    if a.cmd == "env": print(json.dumps(build(a, []).env, indent=1)); return 0
    e = build(a)
    if a.cmd == "init":
        print("git baseline:", e.git.init()[:12]); e.state.sync_plan(e.plan); return 0
    if a.cmd == "providers":
        for p in e.providers: print(json.dumps(p.capability(e.ctx())))
        print("maturity:", dict(P.STATUS_TABLE)); return 0
    if a.cmd == "stop": (e.sd / "STOP").write_text("stop"); print("stop requested; the run ends after the current task"); return 0
    if a.cmd == "verify":
        pr = e.state.verify(); print("state integrity:", "OK" if not pr else pr); return 1 if pr else 0
    if a.cmd == "gate":
        e.state.sync_plan(e.plan); rep = release_gate.evaluate(a.milestone, e.state, e.plan); print(json.dumps(rep, indent=1)); return 0 if rep["eligible_for_local_release"] else 1
    e.state.sync_plan(e.plan)
    if a.cmd in ("status", "report"):
        rep = reporting.status_report(e); print(reporting.render(rep))
        if a.cmd == "report": (e.sd / "report.json").write_text(json.dumps(rep, indent=1))
        return 0
    if a.cmd == "handoff": print(reporting.write_handoff(e, a.task)); return 0
    if a.cmd == "retry":
        s = e.state.status(a.task)
        if s not in ("BLOCKED", "FAILED"): print("only BLOCKED/FAILED tasks can be retried"); return 2
        e.state.transition(a.task, "READY", "manual retry", actor="retry" if s == "FAILED" else "orchestrator"); return 0
    if a.cmd == "approve":
        base = a.task.split("+")[0]
        t = e.plan.tasks.get(base) or ({"description": "external AI/code transmission"} if a.task == "external_ai" else None)
        if t is None: print("unknown task"); return 2
        if "+" not in a.task and a.task != "external_ai" and t["governance_level"] != "L3": print("task is not L3"); return 2
        ph = e.gov.approval_phrase(a.task, e.plan.hash)
        print(f"L3 decision for {a.task}: {t['description']}\nType exactly to approve: {ph}")
        typed = input("> ") if sys.stdin.isatty() else ""
        e.gov.record_approval(a.task, e.plan.hash, typed.strip(), interactive=sys.stdin.isatty()); print("approval recorded (human)"); return 0
    # run / resume
    signal.signal(signal.SIGINT, lambda *_: (e.stop.set(), print("\nstopping after the current task (Ctrl-C again aborts; state is recoverable)")) if not e.stop.is_set() else (_ for _ in ()).throw(KeyboardInterrupt()))
    only = set(a.only.split(",")) if getattr(a, "only", None) else None
    out = e.run(max_tasks=getattr(a, "max_tasks", None), only=only)
    print(reporting.render(reporting.status_report(e))); return 0


if __name__ == "__main__":
    try: sys.exit(main())
    except OrchestratorError as ex: print("error:", ex); sys.exit(2)
