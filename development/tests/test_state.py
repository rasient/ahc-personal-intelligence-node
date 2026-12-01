import json, os, pathlib, sqlite3, tempfile, unittest, shutil
from helpers import mk
from development.orchestrator.plan import Plan
from development.orchestrator.state import State, RunLock
from development.orchestrator.common import StateError, Locked
from development.orchestrator.executor import make_evidence


class StateTests(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.d, True)
        self.s = State(self.d / "st")
        p = self.d / "plan.json"; p.write_text(json.dumps([mk("a"), mk("b", dep=["a"])])); self.plan = Plan.load(p); self.s.sync_plan(self.plan)
    def run_to_testing(self, t="a"):
        self.s.transition(t, "READY", "x"); self.s.transition(t, "RUNNING", "x"); self.s.transition(t, "TESTING", "x")
    def test_illegal_transition(self):
        with self.assertRaisesRegex(StateError, "illegal"): self.s.transition("a", "COMPLETED", "cheat")
    def test_completed_requires_authenticated_evidence(self):
        self.run_to_testing()
        with self.assertRaises(StateError): self.s.transition("a", "COMPLETED", "no evidence", required_checks=["c1"])
        with self.assertRaises(StateError): self.s.transition("a", "COMPLETED", "no checks at all")
    def test_failing_evidence_does_not_complete(self):
        self.run_to_testing(); make_evidence(self.s, "a", "c1", "tests", False, {})
        with self.assertRaises(StateError): self.s.transition("a", "COMPLETED", "x", required_checks=["c1"])
    def test_evidence_cannot_be_forged_through_api(self):
        with self.assertRaisesRegex(StateError, "orchestrator"): self.s.add_evidence("a", "c1", "tests", True, {})
    def test_evidence_tamper_detected(self):
        self.run_to_testing(); make_evidence(self.s, "a", "c1", "tests", False, {"x": 1})
        self.s.db.execute("UPDATE evidence SET passed=1")           # attacker edits the DB without the key
        with self.assertRaisesRegex(StateError, "authentication"): self.s.transition("a", "COMPLETED", "x", required_checks=["c1"])
        self.assertTrue(any("MAC" in p for p in self.s.verify()))
    def test_transition_log_tamper_detected(self):
        self.s.transition("a", "READY", "ok"); self.s.db.execute("UPDATE transitions SET reason='forged' WHERE seq=(SELECT MAX(seq) FROM transitions)")
        self.assertTrue(any("chain" in p for p in self.s.verify()))
    def test_status_edit_without_log_detected(self):
        self.s.db.execute("UPDATE tasks SET status='COMPLETED' WHERE id='a'")
        self.assertTrue(any("not backed" in p for p in self.s.verify()))
    def test_stale_evidence_not_reusable_after_rerun(self):
        self.run_to_testing(); make_evidence(self.s, "a", "c1", "tests", True, {})
        self.s.transition("a", "READY", "interrupted"); self.s.transition("a", "RUNNING", "again"); self.s.transition("a", "TESTING", "x")
        with self.assertRaises(StateError): self.s.transition("a", "COMPLETED", "x", required_checks=["c1"])   # evidence predates the new run
    def test_compare_and_set_prevents_duplicate_start(self):
        self.s.transition("a", "READY", "x"); self.s.transition("a", "RUNNING", "x", expect="READY")
        with self.assertRaises(StateError): self.s.transition("a", "RUNNING", "again", expect="READY")
    def test_recovery_of_interrupted_tasks(self):
        self.s.transition("a", "READY", "x"); self.s.transition("a", "RUNNING", "x")
        self.assertEqual(self.s.recover(), ["a"]); self.assertEqual(self.s.status("a"), "READY")
        self.assertEqual(self.s.row("a")["attempts"], 1)
    def test_failed_needs_explicit_retry(self):
        self.s.transition("a", "READY", "x"); self.s.transition("a", "RUNNING", "x"); self.s.transition("a", "FAILED", "boom")
        with self.assertRaises(StateError): self.s.transition("a", "READY", "auto")
        self.s.transition("a", "READY", "manual", actor="retry")
    def test_state_is_durable_across_reopen(self):
        self.s.transition("a", "READY", "x"); self.s.db.close()
        s2 = State(self.d / "st"); self.assertEqual(s2.status("a"), "READY"); self.assertEqual(s2.verify(), [])
    def test_plan_change_invalidates_completed_task(self):
        self.run_to_testing(); make_evidence(self.s, "a", "c1", "tests", True, {}); self.s.transition("a", "COMPLETED", "ok", required_checks=["c1"])
        p = self.d / "plan2.json"; t = mk("a"); t["description"] = "changed"; p.write_text(json.dumps([t, mk("b", dep=["a"])]))
        self.s.sync_plan(Plan.load(p)); self.assertEqual(self.s.status("a"), "PENDING")
    def test_run_lock_exclusion_and_stale_cleanup(self):
        l1 = RunLock(self.d / "st"); l1.acquire()
        with self.assertRaises(Locked): RunLock(self.d / "st").acquire() if False else self._other_acquire()
        l1.release()
        (self.d / "st" / "run.lock").write_text(json.dumps({"pid": 2 ** 22 - 3}))     # dead pid -> stale
        l2 = RunLock(self.d / "st"); l2.acquire(); l2.release()
    def _other_acquire(self):
        # a different live process (the parent of this process) holds the lock
        (self.d / "st" / "run.lock").write_text(json.dumps({"pid": os.getppid()})); RunLock(self.d / "st").acquire()
if __name__ == "__main__": unittest.main()
