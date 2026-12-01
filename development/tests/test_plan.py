import json, pathlib, unittest
from helpers import mk, chk
from development.orchestrator.plan import Plan, validate
from development.orchestrator.common import PlanError
ROOT = pathlib.Path(__file__).resolve().parents[2]


class PlanTests(unittest.TestCase):
    def test_valid_and_ordered(self):
        o = validate([mk("b", dep=["a"]), mk("a")]); self.assertEqual(o, ["a", "b"])
    def test_cycle_detected(self):
        with self.assertRaisesRegex(PlanError, "cycle"): validate([mk("a", dep=["b"]), mk("b", dep=["a"])])
    def test_self_dependency(self):
        with self.assertRaises(PlanError): validate([mk("a", dep=["a"])])
    def test_unknown_dependency(self):
        with self.assertRaisesRegex(PlanError, "unknown dependency"): validate([mk("a", dep=["zzz"])])
    def test_duplicate_id(self):
        with self.assertRaisesRegex(PlanError, "duplicate"): validate([mk("a"), mk("a")])
    def test_missing_field(self):
        t = mk("a"); del t["rollback"]
        with self.assertRaisesRegex(PlanError, "missing fields"): validate([t])
    def test_bad_level_role_kind(self):
        for k, v in (("governance_level", "L9"), ("role", "wizard"), ("kind", "magic")):
            with self.assertRaises(PlanError): validate([mk("a", **{k: v})])
    def test_empty_run_cannot_pass(self):
        with self.assertRaisesRegex(PlanError, "min_tests"): validate([mk("a", acc=[chk(n=0)])])
    def test_shell_string_command_rejected(self):
        with self.assertRaises(PlanError): validate([mk("a", acc=[{"id": "c", "type": "command", "argv": "rm -rf /"}])])
    def test_engineering_without_checks_rejected(self):
        with self.assertRaises(PlanError): validate([mk("a", acc=[])])
    def test_bad_budget(self):
        with self.assertRaises(PlanError): validate([mk("a", budget={"timeout_s": -1, "max_ai_calls": 1, "max_repairs": 1, "max_tokens": 1})])
    def test_invalid_json_file(self):
        p = pathlib.Path(__file__).with_name("bad.json"); p.write_text("{nope")
        try:
            with self.assertRaises(PlanError): Plan.load(p)
        finally: p.unlink()
    def test_real_plan_is_valid_and_complete(self):
        p = Plan.load(ROOT / "development" / "plan.json")
        self.assertGreaterEqual(len(p.order), 60); self.assertEqual(p.order[-1], "stable")
        ms = {t["milestone"] for t in p.tasks.values()}
        self.assertTrue({"0.4.10", "0.5.0", "0.6.0", "0.7.0", "0.8.0", "0.9.0", "1.0.0"} <= ms)
    def test_every_existing_python_test_file_is_in_exactly_one_acceptance_group(self):
        p = Plan.load(ROOT / "development" / "plan.json"); seen = {}
        for t in p.tasks.values():
            for c in t["acceptance"]:
                if c["type"] == "tests" and c["runner"] == "pytest":
                    for f in c["paths"]:
                        if f != "tests": seen.setdefault(f.split("::")[0], []).append(t["id"])
        existing = {f"tests/{x.name}" for x in (ROOT / "tests").glob("test_*.py")}
        self.assertEqual(sorted(existing - set(seen)), [], "test files outside any group (silently not run)")
        self.assertEqual({k: v for k, v in seen.items() if len(v) > 1 and k in existing}, {}, "test files collected twice")
    def test_real_plan_matches_generator(self):
        import subprocess, sys, tempfile, shutil
        # generator output must equal committed plan (plan.json is protected, not hand-edited)
        src = (ROOT / "development" / "gen_plan.py").read_text()
        tmp = pathlib.Path(tempfile.mkdtemp()); (tmp / "gen_plan.py").write_text(src)
        subprocess.run([sys.executable, str(tmp / "gen_plan.py")], check=True, capture_output=True)
        self.assertEqual(json.loads((tmp / "plan.json").read_text()), json.loads((ROOT / "development" / "plan.json").read_text())); shutil.rmtree(tmp)
if __name__ == "__main__": unittest.main()
