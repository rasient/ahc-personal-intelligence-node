import hashlib
import json
import os
import sqlite3
import threading
import unittest
import zipfile
from pathlib import Path

from ahc_node import audit
from ahc_node.backup import create_backup, restore_backup, verify_backup
from ahc_node.db import Database
from ahc_node.errors import BackupError, Forbidden

from .helpers import NodeTestCase


def rewrite_zip(src: Path, dst: Path, mutate):
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        members = {n: zin.read(n) for n in zin.namelist()}
        for name, data in mutate(members).items():
            zout.writestr(name, data)


class BackupRestoreTests(NodeTestCase):
    def seed(self):
        m = self.node.memory.create(self.owner, title="before", content="original text", category="note", sensitivity=2)
        d = self.node.decisions.create(self.owner, title="d", rationale="r", category="note")
        self.node.memory.update(self.owner, m["id"], expected_version=1, content="v2")
        return m, d

    def test_backup_verify_and_restore_roundtrip(self):
        m, d = self.seed()
        path, manifest = create_backup(self.node.db, self.settings.backup_dir)
        self.assertEqual(verify_backup(path)["db_sha256"], manifest["db_sha256"])
        self.assertTrue(manifest["audit_chain_ok"])
        with self.node.db.read() as c:
            head_before = audit.head(c)

        self.node.memory.delete(self.owner, m["id"], expected_version=2)
        self.node.memory.create(self.owner, title="after", content="new", category="note")
        self.node.decisions.transition(self.owner, d["id"], expected_version=1, to_status="APPROVED")

        result = restore_backup(path, self.settings.db_path)
        self.assertTrue(Path(result["previous_db"]).exists())

        restored = Database(self.settings.db_path)
        with restored.read() as c:
            titles = sorted(r["title"] for r in c.execute("SELECT title FROM memories WHERE deleted_at IS NULL"))
            self.assertEqual(titles, ["before"])
            self.assertEqual(c.execute("SELECT status FROM decisions").fetchone()[0], "PROPOSED")
            self.assertEqual(c.execute("SELECT COUNT(*) FROM memory_versions").fetchone()[0], 2)  # history survives
            self.assertEqual(len(c.execute("SELECT * FROM memory_fts WHERE memory_fts MATCH 'original'").fetchall()), 0)
            self.assertEqual(len(c.execute("SELECT * FROM memory_fts WHERE memory_fts MATCH 'v2'").fetchall()), 1)
            chain = audit.verify_chain(c)
            self.assertTrue(chain.ok)
            last = c.execute("SELECT action FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()[0]
            self.assertEqual(last, "system.restore")  # restore itself is audited
            self.assertEqual(chain.checked, head_before[0] + 1)
        from ahc_node.auth import authenticate
        from ahc_node.node import Node
        ctx = authenticate(restored, self.owner_token, "s")  # tokens existing at backup time still work
        node2 = Node(self.settings)
        node2.memory.create(ctx, title="post-restore", content="works", category="note")
        self.assertEqual(len(node2.memory.search(ctx, "works")), 1)

    def test_backup_is_consistent_under_concurrent_writes(self):
        for i in range(20):
            self.node.memory.create(self.owner, title=f"m{i}", content="c", category="note")
        stop = threading.Event()

        def writer():
            while not stop.is_set():
                self.node.memory.create(self.owner, title="w", content="c", category="note")

        t = threading.Thread(target=writer)
        t.start()
        try:
            path, manifest = create_backup(self.node.db, self.settings.backup_dir)
        finally:
            stop.set()
            t.join()
        verify_backup(path)
        tmp = self.settings.data_dir / "chk.db"
        with zipfile.ZipFile(path) as z:
            tmp.write_bytes(z.read("ahc.db"))
        c = sqlite3.connect(str(tmp))
        c.row_factory = sqlite3.Row
        try:
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertTrue(audit.verify_chain(c).ok)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM memories").fetchone()[0], manifest["counts"]["memories"])
        finally:
            c.close()

    def test_tampered_archive_is_rejected(self):
        self.seed()
        path, _ = create_backup(self.node.db, self.settings.backup_dir)
        bad = self.settings.data_dir / "bad.ahcbak"

        def flip_byte(members):
            db = bytearray(members["ahc.db"])
            db[-1] ^= 0xFF
            members["ahc.db"] = bytes(db)
            return members
        rewrite_zip(path, bad, flip_byte)
        with self.assertRaises(BackupError):
            verify_backup(bad)
        live_before = self.settings.db_path.read_bytes()[:100]
        with self.assertRaises(BackupError):
            restore_backup(bad, self.settings.db_path)
        self.assertEqual(self.settings.db_path.read_bytes()[:100], live_before)  # live DB untouched
        self.assertEqual([p.name for p in self.settings.data_dir.glob(".restore-*")], [])  # no temp debris

    def test_malformed_archives_are_rejected(self):
        self.seed()
        path, _ = create_backup(self.node.db, self.settings.backup_dir)
        cases = {
            "extra member": lambda m: {**m, "extra.txt": b"x"},
            "path traversal member": lambda m: {**m, "../../evil.db": b"x"},
            "missing manifest": lambda m: {"ahc.db": m["ahc.db"]},
            "wrong format": lambda m: {**m, "manifest.json": json.dumps({**json.loads(m["manifest.json"]), "format": "x"}).encode()},
            "size lie": lambda m: {**m, "manifest.json": json.dumps({**json.loads(m["manifest.json"]), "db_size": 5}).encode()},
        }
        for label, mutate in cases.items():
            with self.subTest(label):
                bad = self.settings.data_dir / "bad.ahcbak"
                rewrite_zip(path, bad, mutate)
                with self.assertRaises(BackupError):
                    restore_backup(bad, self.settings.db_path)
        garbage = self.settings.data_dir / "garbage.ahcbak"
        garbage.write_bytes(b"not a zip at all")
        with self.assertRaises(BackupError):
            restore_backup(garbage, self.settings.db_path)

    def test_restore_refuses_when_audit_chain_broken_unless_overridden(self):
        self.seed()
        with self.node.db.write() as c:
            c.execute("DROP TRIGGER audit_log_no_update")
            c.execute("UPDATE audit_log SET actor_type='AI' WHERE seq=2")
        path, manifest = create_backup(self.node.db, self.settings.backup_dir)
        self.assertFalse(manifest["audit_chain_ok"])
        with self.assertRaises(BackupError):
            restore_backup(path, self.settings.db_path)
        restore_backup(path, self.settings.db_path, allow_broken_audit=True)

    def test_restore_refuses_database_from_newer_schema(self):
        self.seed()
        path, _ = create_backup(self.node.db, self.settings.backup_dir)

        def make_newer(members):
            tmp = self.settings.data_dir / "newer.db"
            tmp.write_bytes(members["ahc.db"])
            c = sqlite3.connect(str(tmp))
            c.execute("INSERT INTO schema_migrations VALUES (999,'future','x','2030-01-01T00:00:00.000000Z')")
            c.commit()
            c.close()
            blob = tmp.read_bytes()
            man = json.loads(members["manifest.json"])
            man.update(db_size=len(blob), db_sha256=hashlib.sha256(blob).hexdigest())  # a *consistent* archive
            return {"ahc.db": blob, "manifest.json": json.dumps(man).encode()}
        bad = self.settings.data_dir / "newer.ahcbak"
        rewrite_zip(path, bad, make_newer)
        verify_backup(bad)  # the archive itself is intact...
        with self.assertRaises(Exception) as cm:  # ...but its schema is not understood
            restore_backup(bad, self.settings.db_path)
        self.assertEqual(cm.exception.code, "migration_error")

    def test_restore_refuses_when_database_in_use(self):
        self.seed()
        path, _ = create_backup(self.node.db, self.settings.backup_dir)
        conn = sqlite3.connect(str(self.settings.db_path), isolation_level=None)
        try:
            conn.execute("BEGIN")
            conn.execute("SELECT COUNT(*) FROM memories").fetchone()  # open read snapshot
            with self.assertRaises(BackupError):
                restore_backup(path, self.settings.db_path)
        finally:
            conn.close()

    def test_restore_into_empty_location(self):
        self.seed()
        path, _ = create_backup(self.node.db, self.settings.backup_dir)
        target = self.settings.data_dir / "fresh" / "ahc.db"
        r = restore_backup(path, target)
        self.assertIsNone(r["previous_db"])
        with Database(target).read() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM memories").fetchone()[0], 1)

    def test_backup_requires_human_with_grant(self):
        ai = self.make_ai()
        with self.assertRaises(Forbidden):
            self.node.backups.create(ai)
        res = self.node.backups.create(self.owner)
        self.assertTrue((Path(res["directory"]) / res["file"]).exists())
        self.assertEqual(self.audit_rows()[-1]["action"], "backup.create")

    @unittest.skipIf(os.name == "nt", "POSIX permission bits")
    def test_backup_file_is_private_on_posix(self):
        path, _ = create_backup(self.node.db, self.settings.backup_dir)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)


if __name__ == "__main__":
    unittest.main()
