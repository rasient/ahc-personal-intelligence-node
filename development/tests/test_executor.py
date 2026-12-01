import os, pathlib, shutil, sys, tempfile, textwrap, unittest
from development.orchestrator.executor import Executor, scrub_env
from development.orchestrator.governance import Governance
from development.orchestrator.common import GovernanceViolation, redact


class ExecTests(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp()).resolve(); self.addCleanup(shutil.rmtree, self.d, True)
        self.g = Governance(self.d); self.x = Executor(self.g, self.d, self.d / "logs")
    def w(self, name, body): (self.d / name).write_text(textwrap.dedent(body)); return name
    def test_timeout_kills_process_tree(self):
        s = self.w("sleep.py", "import time\ntime.sleep(60)\n")
        r = self.x.run([sys.executable, s], timeout=1); self.assertTrue(r["timed_out"]); self.assertLess(r["duration_s"], 10)
    def test_environment_is_scrubbed(self):
        os.environ["OPENAI_API_KEY"] = "sk-" + "a" * 30; os.environ["MY_PASSWORD"] = "hunter2hunter2"; self.addCleanup(os.environ.pop, "OPENAI_API_KEY"); self.addCleanup(os.environ.pop, "MY_PASSWORD")
        s = self.w("env.py", "import os\nprint(sorted(k for k in os.environ if 'KEY' in k or 'PASS' in k))\n")
        r = self.x.run([sys.executable, s]); self.assertIn("[]", pathlib.Path(r["log_path"]).read_text())
        self.assertNotIn("OPENAI_API_KEY", scrub_env())
    def test_no_stdin_and_log_hash(self):
        s = self.w("stdin.py", "import sys\nprint(repr(sys.stdin.read()))\n"); r = self.x.run([sys.executable, s]); self.assertEqual(r["exit"], 0)
        self.assertEqual(len(r["log_sha256"]), 64); self.assertIn("''", pathlib.Path(r["log_path"]).read_text())
    def test_forbidden_command_never_starts(self):
        marker = self.d / "pwned"
        with self.assertRaises(GovernanceViolation): self.x.run(["sh", "-c", f"touch {marker}"])
        self.assertFalse(marker.exists())
    def test_cwd_outside_workspace_rejected(self):
        with self.assertRaises(GovernanceViolation): self.x.run([sys.executable, "-m", "pytest"], cwd=tempfile.gettempdir())
    def test_failing_command_reports_exit_code(self):
        r = self.x.run([sys.executable, "does_not_exist.py"]); self.assertNotEqual(r["exit"], 0); self.assertFalse(r["timed_out"])
    def _check(self, tests, n, **k):
        self.w("test_t.py", tests); (self.d / "conftest.py").write_text("")
        return self.x.run_check({"id": "c", "type": "tests", "runner": "pytest", "paths": ["test_t.py"], "min_tests": n, **k}, {"fastapi_mode": "shim"})
    def test_passing_run_counts_tests(self):
        ok, data = self._check("def test_a(): pass\ndef test_b(): pass\n", 2); self.assertTrue(ok); self.assertEqual(data["counts"]["tests"], 2)
    def test_failing_test_fails_check(self):
        ok, data = self._check("def test_a(): assert 0\n", 1); self.assertFalse(ok); self.assertEqual(data["counts"]["failures"], 1)
    def test_fewer_tests_than_required_fails(self):
        ok, _ = self._check("def test_a(): pass\n", 2); self.assertFalse(ok)
    def test_skips_are_not_passes(self):
        ok, data = self._check("import pytest\n@pytest.mark.skip\ndef test_a(): pass\ndef test_b(): pass\n", 2); self.assertFalse(ok); self.assertEqual(data["counts"]["skipped"], 1)
    def test_fake_success_output_is_ignored(self):
        # a "test" that only prints a success banner and exits 0 is not a pytest result: counts come from junit XML
        self.w("fake.py", "print('=== 99 passed in 0.01s ===')\n")
        ok, data = self.x.run_check({"id": "f", "type": "tests", "runner": "pytest", "paths": ["fake.py"], "min_tests": 1}, {})
        self.assertFalse(ok)
    def test_empty_collection_fails(self):
        self.w("test_e.py", "x = 1\n"); ok, _ = self.x.run_check({"id": "e", "type": "tests", "runner": "pytest", "paths": ["test_e.py"], "min_tests": 1}, {}); self.assertFalse(ok)
    def test_redaction(self):
        self.assertNotIn("sk-" + "b" * 30, redact("key sk-" + "b" * 30 + " end")); self.assertNotIn("hunter2hunter2", redact("password=hunter2hunter2"))
if __name__ == "__main__": unittest.main()
