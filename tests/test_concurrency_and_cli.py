import contextlib
import io
import os
import tempfile
import threading
import unittest
from pathlib import Path

from ahc_node import audit, cli
from ahc_node.errors import Conflict

from .helpers import NodeTestCase


class ConcurrencyTests(NodeTestCase):
    def test_parallel_writers_keep_audit_chain_valid(self):
        errors = []

        def work(n):
            try:
                for i in range(15):
                    self.node.memory.create(self.owner, title=f"t{n}-{i}", content="c", category="note")
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=work, args=(n,)) for n in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        with self.node.db.read() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM memories").fetchone()[0], 90)
            r = audit.verify_chain(c)
        self.assertTrue(r.ok)
        self.assertEqual(r.checked, 91)  # 90 creates + init

    def test_exactly_one_of_two_racing_updates_wins(self):
        m = self.node.memory.create(self.owner, title="t", content="c", category="note")
        results = []
        barrier = threading.Barrier(2)

        def attempt(label):
            barrier.wait()
            try:
                self.node.memory.update(self.owner, m["id"], expected_version=1, content=label)
                results.append("ok")
            except Conflict:
                results.append("conflict")

        ts = [threading.Thread(target=attempt, args=(x,)) for x in ("a", "b")]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(results), ["conflict", "ok"])
        self.assertEqual(self.node.memory.get(self.owner, m["id"])["version"], 2)


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_init_backup_verify_restore_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = str(Path(tmp) / "data")
            code, out, _ = self.run_cli("--data-dir", d, "init")
            self.assertEqual(code, 0)
            token_file = Path(d) / "owner.token"
            token = token_file.read_text().strip()
            self.assertTrue(token.startswith("ahc_"))
            self.assertNotIn(token, out)  # token is never printed
            if os.name != "nt":
                self.assertEqual(token_file.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.run_cli("--data-dir", d, "init")[0], 0)  # idempotent
            self.assertEqual(token_file.read_text().strip(), token)

            code, out, _ = self.run_cli("--data-dir", d, "verify-audit")
            self.assertEqual(code, 0)
            self.assertIn("audit chain: OK", out)

            self.assertEqual(self.run_cli("--data-dir", d, "backup")[0], 0)
            archive = next((Path(d) / "backups").glob("*.ahcbak"))
            self.assertEqual(self.run_cli("--data-dir", d, "verify-backup", str(archive))[0], 0)
            self.assertEqual(self.run_cli("--data-dir", d, "restore", str(archive))[0], 2)  # needs --yes
            self.assertEqual(self.run_cli("--data-dir", d, "restore", str(archive), "--yes")[0], 0)
            self.assertEqual(self.run_cli("--data-dir", d, "doctor")[0], 0)

            self.assertEqual(self.run_cli("--data-dir", d, "reset-owner-token")[0], 0)
            self.assertNotEqual(token_file.read_text().strip(), token)

    def test_serve_refuses_remote_bind_without_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = self.run_cli("--data-dir", tmp, "serve", "--host", "0.0.0.0")
            self.assertEqual(code, 1)
            self.assertIn("loopback", err)


if __name__ == "__main__":
    unittest.main()
