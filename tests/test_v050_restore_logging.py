"""0.5.0 task `restore-logging-audit`: backup/restore must not emit or store credential material anywhere observable
(stdout/stderr, logging records, audit rows, backup manifest). Credentials considered: every token of every actor and every
stored token hash."""
import contextlib
import io
import json
import logging
import tempfile
import zipfile
from pathlib import Path

from ahc_node import cli
from ahc_node.backup import create_backup, restore_backup

from .helpers import NodeTestCase


class RestoreLogging(NodeTestCase):
    def _secrets(self):
        ai = self.make_ai()
        with self.node.db.read() as c:
            hashes = [r[0] for r in c.execute("SELECT token_hash FROM tokens")]
        return [self.owner_token, *hashes], ai

    def _capture(self, fn):
        buf = io.StringIO(); records = []
        class H(logging.Handler):
            def emit(self, r): records.append(self.format(r))
        h = H(); root = logging.getLogger(); root.addHandler(h); old = root.level; root.setLevel(logging.DEBUG)
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf): result = fn()
        finally: root.removeHandler(h); root.setLevel(old)
        return result, buf.getvalue() + "\n".join(records)

    def test_cli_backup_and_restore_output_never_contains_tokens_or_hashes(self):
        secrets, _ = self._secrets(); data = Path(self.settings.data_dir)
        _, out1 = self._capture(lambda: cli.main(["--data-dir", str(data), "backup", "--dest", str(Path(self._tmp) / "bk")]))
        archive = sorted((Path(self._tmp) / "bk").glob("*"))[0]
        fresh = Path(tempfile.mkdtemp()) / "new"; fresh.mkdir()
        _, out2 = self._capture(lambda: restore_backup(archive, fresh / "ahc.db"))
        for s in secrets:
            self.assertNotIn(s, out1); self.assertNotIn(s, out2)
        self.assertGreaterEqual(len(secrets), 3)   # owner token + >=2 stored hashes: the check is not vacuous

    def test_manifest_and_audit_rows_contain_no_credentials(self):
        secrets, _ = self._secrets(); archive = create_backup(self.node.db, Path(self._tmp) / "bk")[0]
        with zipfile.ZipFile(archive) as zf: manifest = zf.read("manifest.json").decode()
        for s in secrets: self.assertNotIn(s, manifest)
        fresh = Path(tempfile.mkdtemp()) / "new"; fresh.mkdir(); restore_backup(archive, fresh / "ahc.db")
        import sqlite3
        c = sqlite3.connect(fresh / "ahc.db")
        rows = " ".join(str(v) for r in c.execute("SELECT * FROM audit_log") for v in r)
        for s in secrets: self.assertNotIn(s, rows)
        json.loads(manifest)
