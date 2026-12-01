import http.server, json, os, pathlib, socket, subprocess, sys, threading, unittest
from helpers import WS, mk, FACTS, mkdiff, resp, BUG, FIX
from development.orchestrator import providers as P
from development.orchestrator.common import OrchestratorError, GovernanceViolation
from development.orchestrator.git_manager import GitConflict
ROOT = pathlib.Path(__file__).resolve().parents[2]


class _H(http.server.BaseHTTPRequestHandler):
    seen = []
    def do_POST(self):
        n = int(self.headers["Content-Length"]); body = json.loads(self.rfile.read(n)); _H.seen.append((self.path, body, self.headers.get("Authorization")))
        out = json.dumps({"choices": [{"message": {"content": json.dumps({"summary": "s", "diff": "d"})}}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
    def log_message(self, *a): pass


class ProviderTests(unittest.TestCase):
    def test_openai_compatible_against_local_fake_server(self):
        srv = http.server.HTTPServer(("127.0.0.1", 0), _H); threading.Thread(target=srv.serve_forever, daemon=True).start(); self.addCleanup(srv.shutdown)
        os.environ["FAKE_KEY_ENV"] = "k-123"; self.addCleanup(os.environ.pop, "FAKE_KEY_ENV")
        p = P.OpenAICompatible(f"http://127.0.0.1:{srv.server_port}/v1", "m", key_env="FAKE_KEY_ENV")
        cap = p.capability({}); self.assertTrue(cap["available"] and cap["permitted"]); self.assertEqual(cap["cost"], "free-local"); self.assertEqual(cap["network"], "loopback")
        self.assertIn("summary", p.complete("hello", {})); self.assertEqual(_H.seen[-1][0], "/v1/chat/completions"); self.assertEqual(_H.seen[-1][2], "Bearer k-123")
    def test_unreachable_local_server_is_unavailable_not_an_error(self):
        s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        c = P.OpenAICompatible(f"http://127.0.0.1:{port}/v1", "m").capability({}); self.assertFalse(c["available"])
    def test_external_endpoint_denied_without_l3_and_makes_no_connection(self):
        orig = socket.create_connection
        def boom(*a, **k): raise AssertionError("connection attempted")
        socket.create_connection = boom
        try:
            p = P.OpenAICompatible("https://api.example.com/v1", "m", external_ok=True)
            c = p.capability({}); self.assertFalse(c["permitted"]); self.assertEqual(c["network"], "external")
            with self.assertRaises(OrchestratorError): p.complete("secret source", {})
            self.assertFalse(P.OpenAICompatible("https://api.example.com/v1", "m", external_ok=False).capability({"external_ai_approved": True})["permitted"])
            self.assertTrue(p.capability({"external_ai_approved": True})["permitted"])
        finally: socket.create_connection = orig
    def test_cli_agents_need_l3_and_are_never_invoked(self):
        for a in (P.codex_cli(), P.claude_code()):
            self.assertFalse(a.capability({})["permitted"])
            with self.assertRaises(OrchestratorError): a.complete("x", {"external_ai_approved": True, "executor": None})
    def test_maturity_table_never_claims_validated(self):
        self.assertFalse(any("validated" in lvl for _, lvl in P.STATUS_TABLE)); self.assertEqual(P.ollama("m").level, "implemented")
    def test_selection_prefers_free_local_and_independent_family(self):
        a = P.Scripted([], family="openai", name="a"); b = P.Scripted([], family="anthropic", name="b")
        self.assertEqual(P.select([a, b], {})[0].name, "a"); self.assertEqual(P.select([a, b], {}, want_family_not="openai")[0].name, "b")
        self.assertIsNone(P.select([a], {}, want_family_not="openai")[0])
        paid = P.OpenAICompatible("https://x.example/v1", "m", external_ok=True); self.assertIsNone(P.select([paid], {})[0])
    def test_manual_handoff_waits_then_returns_response(self):
        import tempfile
        d = pathlib.Path(tempfile.mkdtemp()); m = P.ManualHandoff(d); self.assertIsNone(m.complete("prompt", {}, tid="t", n=1)); self.assertEqual(m.request_path("t", 1).read_text(), "prompt")
        m.response_path("t", 1).write_text("{}"); self.assertEqual(m.complete("prompt", {}, tid="t", n=1), "{}")


class GitTests(WS):
    def test_init_worktree_commit_merge_tag_and_no_push(self):
        e = self.engine([mk("a")]); g = e.git; head = g.head(); self.assertTrue(g.has_commits())
        wt, br = g.new_worktree("a"); (wt / "new.txt").write_text("hi"); c = g.commit_all(wt, "add file", "a"); self.assertTrue(c)
        self.assertFalse((self.ws / "new.txt").exists()); g.merge_ff(br); self.assertTrue((self.ws / "new.txt").exists()); g.discard_worktree("a")
        self.assertIn("ahc-checkpoint-a-done", (g.checkpoint("a"), self.git("tag"))[1]); self.assertEqual(g.local_tag("0.5.0"), "ahc-v0.5.0-local")
        for sub in (["push"], ["push", "--force"], ["remote", "add", "o", "x"], ["push", "origin", "main"]):
            with self.assertRaises(GovernanceViolation): g.git(*sub)
    def test_empty_commit_returns_none_and_dirty_main_blocks_merge(self):
        e = self.engine([mk("a")]); g = e.git; wt, br = g.new_worktree("a"); self.assertIsNone(g.commit_all(wt, "nothing", "a"))
        (wt / "x").write_text("1"); g.commit_all(wt, "x", "a"); (self.ws / "user.txt").write_text("wip")
        with self.assertRaises(GitConflict): g.merge_ff(br)
        self.assertEqual((self.ws / "user.txt").read_text(), "wip")
    def test_cannot_delete_or_merge_non_orchestrator_branches(self):
        e = self.engine([mk("a")])
        with self.assertRaises(GovernanceViolation): e.git.merge_ff("main")
        with self.assertRaises(GovernanceViolation): e.git.git("branch", "-D", "main")
    def test_existing_repo_history_is_preserved_by_init(self):
        self.git("init", "-q"); self.git("add", "-A"); self.git("commit", "-qm", "user history"); h = self.git("rev-parse", "HEAD")
        e = self.engine([mk("a")]); self.assertEqual(self.git("rev-parse", "HEAD"), h)


class CliTests(unittest.TestCase):
    def run_cli(self, *a, cwd=None, inp=None):
        return subprocess.run([sys.executable, str(ROOT / "development" / "run.py"), *a], capture_output=True, text=True, cwd=cwd, input=inp, timeout=120)
    def test_plan_command_and_launchers(self):
        r = self.run_cli("plan"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("plan OK", r.stdout)
        self.assertTrue((ROOT / "development" / "start.ps1").exists() and (ROOT / "development" / "start.sh").exists())
    def test_invalid_plan_is_rejected_with_clear_error(self):
        import tempfile
        p = pathlib.Path(tempfile.mkdtemp()) / "p.json"; p.write_text(json.dumps([mk("a", dep=["b"]), mk("b", dep=["a"])]))
        r = self.run_cli("--plan", str(p), "plan"); self.assertNotEqual(r.returncode, 0); self.assertIn("cycle", r.stdout + r.stderr)
    def test_l3_approval_refuses_non_interactive_stdin(self):
        import tempfile
        d = pathlib.Path(tempfile.mkdtemp()); (d / "plan.json").write_text(json.dumps([mk("pub", level="L3")]))
        r = self.run_cli("--workspace", str(d), "--plan", str(d / "plan.json"), "--state", str(d / "st"), "approve", "pub", inp="APPROVE:pub:whatever\n")
        self.assertNotEqual(r.returncode, 0); self.assertFalse((d / "st" / "approvals" / "pub.json").exists())
    def test_release_authorized_is_always_false_in_reports(self):
        import tempfile
        d = pathlib.Path(tempfile.mkdtemp()); (d / "plan.json").write_text(json.dumps([mk("a")]))
        r = self.run_cli("--workspace", str(d), "--plan", str(d / "plan.json"), "--state", str(d / "st"), "report"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(json.loads((d / "st" / "report.json").read_text())["release_authorized"])
    def test_verify_detects_tampering(self):
        import tempfile, sqlite3
        d = pathlib.Path(tempfile.mkdtemp()); (d / "plan.json").write_text(json.dumps([mk("a")])); base = ["--workspace", str(d), "--plan", str(d / "plan.json"), "--state", str(d / "st")]
        self.run_cli(*base, "status"); self.assertEqual(self.run_cli(*base, "verify").returncode, 0)
        c = sqlite3.connect(d / "st" / "state.db"); c.execute("UPDATE tasks SET status='COMPLETED'"); c.commit(); c.close()
        self.assertEqual(self.run_cli(*base, "verify").returncode, 1)
    def test_providers_command_lists_maturity_and_no_external_default(self):
        r = self.run_cli("providers"); self.assertIn("maturity", r.stdout); self.assertNotIn('"network": "external", "family": "openai", "reason": "ok"', r.stdout)
if __name__ == "__main__": unittest.main()
