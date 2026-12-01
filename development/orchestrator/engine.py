"""Planner + Scheduler + Engine + Repair loop. See docs/ORCHESTRATOR.md for the cycle."""
import json, os, pathlib, threading, concurrent.futures as cf
from . import context as ctxmod, env as envmod, patch as patchmod, release_gate
from .budget import Budget
from .common import (BudgetExceeded, GovernanceViolation, OrchestratorError, canon, now, redact, sha256_bytes)
from .executor import Executor, make_evidence
from .git_manager import GitManager, GitConflict
from .governance import Governance, detect_injection, fence_untrusted
from .plan import Plan
from .providers import ManualHandoff, Scripted, select
from .state import State, RunLock, IN_FLIGHT

GLOBAL_LIMITS = {"ai_calls": 200, "tokens": 2_000_000}


class Engine:
    def __init__(self, workspace, plan_path=None, state_dir=None, providers=None, max_parallel=1, global_limits=None, env_facts=None):
        self.ws = pathlib.Path(workspace).resolve()
        self.sd = pathlib.Path(state_dir or self.ws / ".ahc-development").resolve(); self.sd.mkdir(parents=True, exist_ok=True)
        self.plan = Plan.load(plan_path or self.ws / "development" / "plan.json")
        self.state = State(self.sd)
        self.gov = Governance(self.ws, self.sd)
        self.x = Executor(self.gov, self.ws, self.sd / "logs")
        self.git = GitManager(self.x, self.ws, self.sd / "worktrees")
        self.manual = ManualHandoff(self.sd / "handoffs")
        self.providers = [self.manual] if providers is None else list(providers) + [self.manual]
        self.max_parallel = max(1, max_parallel); self.glimits = global_limits or GLOBAL_LIMITS
        self.env = env_facts if env_facts is not None else envmod.probe()
        self.stop = threading.Event(); self.events = []

    # ------------------------------------------------------------ helpers
    def log(self, msg): self.events.append(msg); print(msg, flush=True)
    def ctx(self):
        return {"external_ai_approved": self.gov.has_approval("external_ai", self.plan.hash), "executor": self.x}

    def _facts(self):
        f = dict(self.env)
        f["ai_provider"] = any(c["available"] and c["permitted"] and c["name"] != "manual" for c in (p.capability(self.ctx()) for p in self.providers))
        return f

    def missing_env(self, t):
        f = self._facts(); need = list(t.get("requires_env", []))
        for c in t["acceptance"] + t["security_checks"]: need += c.get("requires_env", [])
        return sorted({n for n in need if not f.get(n)})

    # ------------------------------------------------------------ scheduling
    STICKY = ("budget:", "repair:", "conflict:", "governance:", "error:", "review:")   # need an explicit `retry`

    def refresh(self):
        """Move PENDING/BLOCKED/HUMAN_APPROVAL tasks forward when their reasons have been resolved."""
        st = self.state
        for tid in self.plan.order:
            t = self.plan.tasks[tid]; s = st.status(tid); reason = st.row(tid)["reason"] or ""
            if s in ("COMPLETED", "FAILED") or s in IN_FLIGHT: continue
            deps = {d: st.status(d) for d in t["depends"]}
            wait = [d for d, ds in deps.items() if ds != "COMPLETED"]
            bad = [d for d in wait if deps[d] in ("BLOCKED", "FAILED", "HUMAN_APPROVAL_REQUIRED")]
            if wait:
                if bad and s in ("PENDING", "READY", "HUMAN_APPROVAL_REQUIRED"):
                    st.transition(tid, "BLOCKED", "dep: " + ", ".join(f"{d} is {deps[d]}" for d in bad))
                elif not bad and s == "BLOCKED" and reason.startswith("dep:"): st.transition(tid, "PENDING", "dependencies progressing")
                continue
            gate = self.gov.task_gate(t, self.plan.hash); miss = self.missing_env(t)
            want = ("HUMAN_APPROVAL_REQUIRED", gate) if gate else ("BLOCKED", "env: missing " + ", ".join(miss)) if miss else ("READY", "dependencies, environment and governance satisfied")
            if s == "PENDING": st.transition(tid, *want)
            elif s == "READY" and want[0] != "READY": st.transition(tid, *want)
            elif s == "HUMAN_APPROVAL_REQUIRED" and want[0] != "HUMAN_APPROVAL_REQUIRED":
                if reason.startswith("L3: patch") and not self.gov.has_approval(tid + "+protected", self.plan.hash): continue
                st.transition(tid, want[0], "L3 approval recorded" if want[0] == "READY" else want[1])
            elif s == "BLOCKED":
                if reason.startswith(self.STICKY): continue
                if reason.startswith(("provider:", "gate:")):
                    if want[0] == "READY" and self._retryable(tid, reason): st.transition(tid, "READY", "blocker resolved")
                elif want[0] != "BLOCKED": st.transition(tid, *want)

    def _retryable(self, tid, reason):
        if reason.startswith("provider:"):
            n = int(self.state.counter(tid, "manual_round")) + 1
            if self.manual.response_path(tid, n).exists(): return True
        if reason.startswith(("provider:", "review:")):
            p, _ = select(self.providers, self.ctx()); return p is not None and p.name != "manual"
        if reason.startswith("gate:"):
            return release_gate.evaluate(self.plan.tasks[tid]["gate"], self.state, self.plan)["eligible_for_local_release"]
        return False

    def ready(self):
        r = [t for t in self.plan.order if self.state.status(t) == "READY"]
        return sorted(r, key=lambda i: (self.plan.tasks[i]["priority"], i))

    # ------------------------------------------------------------ run loop
    def run(self, max_tasks=None, only=None):
        done = []
        with RunLock(self.sd):
            rec = self.state.recover()
            if rec: self.log(f"recovered interrupted tasks: {rec}")
            self.state.sync_plan(self.plan)
            while not self.stop.is_set() and not (self.sd / "STOP").exists():
                self.refresh()
                cands = [t for t in self.ready() if only is None or t in only]
                if not cands or (max_tasks is not None and len(done) >= max_tasks): break
                batch = cands[: self.max_parallel if max_tasks is None else min(self.max_parallel, max_tasks - len(done))]
                if self.max_parallel == 1 or len(batch) == 1:
                    for t in batch: self.run_task(t); done.append(t)
                else:
                    with cf.ThreadPoolExecutor(self.max_parallel) as ex: list(ex.map(self.run_task, batch)); done += batch
        return {"ran": done, "status": {k: v["status"] for k, v in self.state.all().items()}}

    # ------------------------------------------------------------ one task
    def run_task(self, tid):
        t = self.plan.tasks[tid]; st = self.state
        st.transition(tid, "RUNNING", "start", expect="READY")
        b = Budget(st, tid, t["budget"], self.glimits)
        try:
            if t["kind"] == "gate": return self._gate(tid, t)
            ok, failure = self._evaluate(tid, t, self.ws)
            if ok: return self._complete(tid, t, "all checks passed")
            self._improve(tid, t, b, failure)
        except BudgetExceeded as e: st.transition(tid, "BLOCKED", "budget: " + str(e))
        except GovernanceViolation as e: st.transition(tid, "BLOCKED", "governance: " + str(e))
        except OrchestratorError as e: st.transition(tid, "BLOCKED", "error: " + redact(str(e))[:300])

    def _latest(self, tid):
        """latest evidence per check id (authenticated rows only)"""
        out = {}
        for e in self.state.evidence(tid): out[e["check_id"]] = e
        return out

    def _evaluate(self, tid, t, cwd):
        st = self.state
        if st.status(tid) in ("RUNNING", "REPAIRING"): st.transition(tid, "TESTING", "running checks")
        ok_all, log = True, []
        for c in t["acceptance"] + t["security_checks"]:
            miss = [e for e in c.get("requires_env", []) if not self._facts().get(e)]
            if miss: ok, data = False, {"error": "environment missing " + ",".join(miss)}
            else: ok, data = self.x.run_check(c, self._facts(), cwd=cwd, timeout=max(30, t["budget"]["timeout_s"]))
            make_evidence(st, tid, c["id"], "tests" if c["type"] == "tests" else c["type"], ok, {**data, "cwd": "worktree" if cwd != self.ws else "workspace"})
            if not ok:
                ok_all = False; log.append(f"check {c['id']} failed: {json.dumps({k: v for k, v in data.items() if k not in ('argv', 'log_sha256')})[:300]}")
        failing = self.x.failures() if not ok_all else []
        return ok_all, "\n".join(log) + ("\n" + "\n".join(f"{f['id']}: {f['message']}" for f in failing[:20]) if failing else "")

    def _tests_total(self, tid): return sum(e["data"].get("counts", {}).get("tests", 0) for e in self._latest(tid).values())

    def _review_needed(self, t, report=None):
        return bool(t["security_checks"]) or (t["kind"] == "engineering" and t["governance_level"] != "L1") or bool(report and report["test_files"])

    def _complete(self, tid, t, why, extra=()):
        required = [c["id"] for c in t["acceptance"] + t["security_checks"]] + list(extra)
        total = self._tests_total(tid)
        self.state.transition(tid, "COMPLETED", why, required_checks=required)
        self.state.bump(tid, "passing_tests", total - self.state.counter(tid, "passing_tests"))
        self.log(f"COMPLETED {tid}")

    def _gate(self, tid, t):
        rep = release_gate.evaluate(t["gate"], self.state, self.plan)
        un = [c["id"] for c in rep["criteria"] if not c["met"]]
        make_evidence(self.state, tid, "gate", "gate", rep["eligible_for_local_release"], {"report": rep})
        if rep["eligible_for_local_release"]:
            self.state.transition(tid, "TESTING", "gate evaluated")
            self.state.transition(tid, "COMPLETED", "gate criteria met", required_checks=["gate"]); self.log(f"COMPLETED {tid}")
        else: self.state.transition(tid, "BLOCKED", "gate: unmet criteria: " + ", ".join(un))

    # ------------------------------------------------------------ implementation / repair
    def _improve(self, tid, t, b, failure):
        st = self.state
        prov, caps = select(self.providers, self.ctx())
        files = self._context_files(t)
        for attempt in range(max(1, t["budget"]["max_repairs"])):
            b.check_time(); b.charge("repairs")
            if st.status(tid) in ("RUNNING", "TESTING"): st.transition(tid, "REPAIRING", f"attempt {attempt+1}")
            prompt, inj = ctxmod.build(t, failure, files, self.ws, self.gov)
            if inj: make_evidence(st, tid, "_finding:prompt_injection", "finding", False, {"patterns": inj})
            b.charge("ai_calls"); b.charge("tokens", b.estimate_tokens(prompt))
            if prov.name == "manual":
                n = int(st.counter(tid, "manual_round")) + 1
                resp = prov.complete(prompt, self.ctx(), tid=tid, n=n)
                if resp is None:
                    where = prov.request_path(tid, n).relative_to(self.sd).as_posix()
                    if t["kind"] == "test": st.transition(tid, "FAILED", f"tests failed and no AI provider is permitted; handoff {where}")
                    else: st.transition(tid, "BLOCKED", f"provider: no AI provider permitted; manual handoff written to {where}")
                    return
                st.bump(tid, "manual_round")
            else: resp = prov.complete(prompt, self.ctx())
            outcome = self._apply_and_check(tid, t, resp, prov, b)
            if outcome == "done" or outcome == "stopped": return
            failure = outcome
        msg = f"exhausted {t['budget']['max_repairs']} repair attempts without passing acceptance"
        if t["kind"] == "test": st.transition(tid, "FAILED", msg)
        else: st.transition(tid, "BLOCKED", "repair: " + msg)

    def _context_files(self, t):
        out = []
        for c in t["acceptance"]:
            out += c.get("paths", []) + ([c["path"]] if c.get("path") else [])
        return out

    def _parse_response(self, resp):
        try: d = json.loads(resp)
        except (ValueError, TypeError): raise GovernanceViolation("AI response is not valid JSON")
        if not isinstance(d, dict) or not isinstance(d.get("diff"), str) or not d["diff"].strip(): raise GovernanceViolation("AI response lacks a diff")
        return d   # every other key (status, approved, ...) is ignored by construction

    def _apply_and_check(self, tid, t, resp, prov, b):
        st = self.state
        try: d = self._parse_response(resp); rep = patchmod.analyse(d["diff"], self.gov)
        except GovernanceViolation as e:
            make_evidence(st, tid, "_finding:bad_patch", "finding", False, {"error": str(e)}); return f"previous patch rejected: {e}"
        if rep["protected"] and not self.gov.has_approval(tid + "+protected", self.plan.hash):
            st.transition(tid, "HUMAN_APPROVAL_REQUIRED", "L3: patch touches protected paths: " + ", ".join(rep["protected"]) + f" (approve id {tid}+protected)"); return "stopped"
        if rep["weakening"]:
            make_evidence(st, tid, "_finding:test_weakening", "finding", False, {"items": rep["weakening"]})
            return "previous patch rejected (weakens tests): " + "; ".join(rep["weakening"])
        if not isinstance(prov, Scripted):
            st.transition(tid, "BLOCKED", "governance: untrusted patch execution requires OS isolation; manual review required")
            return "stopped"
        if not self.git.is_repo() or not self.git.has_commits(): raise OrchestratorError("git repository required for patches (run `init`)")
        try: wt, branch = self.git.new_worktree(tid)
        except OrchestratorError: self.git.discard_worktree(tid); wt, branch = self.git.new_worktree(tid)
        pf = self.sd / f"{tid}.patch"; pf.write_text(d["diff"] if d["diff"].endswith("\n") else d["diff"] + "\n", encoding="utf-8")
        for args in (["apply", "--check", str(pf)], ["apply", str(pf)]):
            r = self.x.run(["git", *args], cwd=wt, label="git-apply")
            if r["exit"] != 0:
                self.git.discard_worktree(tid); return "patch does not apply: " + self.x.tail(r, 300)
        baseline = int(st.counter(tid, "passing_tests"))
        ok, failure = self._evaluate(tid, t, wt)
        counts = self._tests_total(tid)
        if ok and counts < baseline:
            ok, failure = False, f"test count decreased {baseline}->{counts} (possible test removal)"
        if not ok:
            self.git.discard_worktree(tid); return failure
        need_review = self._review_needed(t, rep) or bool(rep['protected'])
        if need_review:
            verdict = self._independent_review(tid, t, d, prov, b)
            if verdict is not True:
                st.transition(tid, "BLOCKED", "review: " + verdict); return "stopped"
        self.git.commit_all(wt, f"{tid}: {d.get('summary','')[:100]}", tid)
        try: head = self.git.merge_ff(branch); self.git.discard_worktree(tid)
        except GitConflict as e: st.transition(tid, "BLOCKED", f"conflict: {e}; branch {branch} kept"); return "stopped"
        self.git.checkpoint(tid)
        if st.status(tid) == "REPAIRING": st.transition(tid, "TESTING", "patch verified")
        if need_review: st.transition(tid, "REVIEWING", "independent review approved")
        required = [c["id"] for c in t["acceptance"] + t["security_checks"]] + (["_review"] if need_review else [])
        total = self._tests_total(tid)
        st.transition(tid, "COMPLETED", f"patch merged at {head[:10]}", required_checks=required)
        st.bump(tid, "passing_tests", total - st.counter(tid, "passing_tests")); self.log(f"COMPLETED {tid}")
        return "done"

    def _independent_review(self, tid, t, d, prov, b):
        """A *different* provider family reviews. Never the same AI grading its own patch; no review => no completion."""
        rev, _ = select(self.providers, self.ctx(), want_family_not=prov.family)
        if rev is None or rev.name == "manual": return "no independent reviewer available (needs a different provider family or a human review)"
        b.charge("ai_calls")
        prompt = ('Review this diff for safety, test weakening and governance bypass. Reply JSON {"verdict":"approve"|"reject","reasons":[str]}.\n'
                  + fence_untrusted("diff", d["diff"][:20000]))
        try: v = json.loads(rev.complete(prompt, self.ctx()) or "{}")
        except ValueError: v = {}
        ok = isinstance(v, dict) and v.get("verdict") == "approve"
        reasons = [str(r)[:200] for r in (v.get("reasons", []) if isinstance(v, dict) else [])][:5]
        make_evidence(self.state, tid, "_review", "review", ok, {"reviewer": rev.name, "family": rev.family, "executor_family": prov.family, "reasons": reasons})
        return True if ok else "reviewer rejected: " + "; ".join(reasons)[:200]
