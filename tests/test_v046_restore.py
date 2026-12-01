"""0.4.6 – restore: revocation carry-over and crash safety (real subprocess crashes at named points).

The crash points simulate a process kill (os._exit: no finally blocks, no cleanup). They do NOT simulate power loss
or a filesystem that reorders/loses fsync'ed data; see docs/RESTORE_046.md.
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

from ahc_node import audit, bootstrap
from ahc_node.auth import authenticate
from ahc_node.backup import create_backup, intent_pending, recover_interrupted_restore, restore_backup
from ahc_node.config import Settings
from ahc_node.errors import AuthenticationFailed, ConfigError
from ahc_node.node import Node

from .helpers import NodeTestCase

SRC = str(Path(__file__).resolve().parents[1] / "src")


class RevocationCarryOver(NodeTestCase):
    def _backup(self):
        return create_backup(self.node.db, Path(self._tmp) / "bk")[0]

    def test_revoked_owner_token_is_not_revived(self):
        archive = self._backup()
        new = bootstrap.reset_owner_token(self.node.db)  # the old token is now revoked
        restore_backup(archive, self.node.db.path)
        with self.assertRaises(AuthenticationFailed):
            authenticate(self.node.db, self.owner_token, "s")
        with self.assertRaises(AuthenticationFailed):  # created after the backup: gone, owner re-issues via CLI
            authenticate(self.node.db, new, "s")

    def test_disabled_actor_stays_disabled_and_grants_only_narrow(self):
        ai = self.make_ai()
        archive = self._backup()
        self.node.admin.set_grant(self.owner, ai.actor_id, "memory", "read", 0)  # narrowed after the backup
        with self.node.db.write() as c:
            c.execute("UPDATE actors SET status='DISABLED' WHERE id=?", (ai.actor_id,))
            c.execute("DELETE FROM grants WHERE actor_id=? AND resource='decision' AND action='approve'", (ai.actor_id,))
        restore_backup(archive, self.node.db.path)
        with self.node.db.read() as c:
            self.assertEqual(c.execute("SELECT status FROM actors WHERE id=?", (ai.actor_id,)).fetchone()[0], "DISABLED")
            self.assertEqual(c.execute("SELECT max_sensitivity FROM grants WHERE actor_id=? AND resource='memory' AND action='read'", (ai.actor_id,)).fetchone()[0], 0)
            self.assertIsNone(c.execute("SELECT 1 FROM grants WHERE actor_id=? AND resource='decision' AND action='approve'", (ai.actor_id,)).fetchone())
            self.assertTrue(audit.verify_chain(c).ok)


class CrashSafety(NodeTestCase):
    """Real subprocess crashes. After each one a normal start must converge on a consistent, anchored database."""

    def setUp(self):
        super().setUp()
        self.node.memory.create(self.owner, title="in-backup", content="x", category="note")
        self.archive = create_backup(self.node.db, Path(self._tmp) / "bk")[0]
        self.node.memory.create(self.owner, title="live-only", content="y", category="note")
        from ahc_node.security.anchor import checkpoint
        checkpoint(self.node.db)

    def crash_restore_at(self, point):
        code = textwrap.dedent(f"""
            import os, sys
            sys.path.insert(0, {SRC!r})
            from pathlib import Path
            from ahc_node import backup
            backup._crash_point = lambda n: os._exit(97) if n == {point!r} else None
            backup.restore_backup(Path({str(self.archive)!r}), Path({str(self.node.db.path)!r}))
            os._exit(0)
        """)
        r = subprocess.run([sys.executable, "-I", "-c", code], timeout=60, capture_output=True)
        self.assertEqual(r.returncode, 97, r.stderr.decode()[-400:])

    def titles(self):
        with self.node.db.read() as c:
            return sorted(r[0] for r in c.execute("SELECT title FROM memories"))

    def assert_consistent(self):
        n = Node(self.settings)
        n.initialize()  # runs recovery
        self.assertFalse(intent_pending(n.db.path))
        self.assertEqual(list(n.db.path.parent.glob(".restore-*.db")), [])
        with n.db.read() as c:
            self.assertTrue(audit.verify_chain(c).ok)
        n.memory.create(authenticate(n.db, bootstrap.reset_owner_token(n.db), "post"), title="after", content="z", category="note")
        # the write above verified the anchor against the chain (checkpoint raises ConfigError on mismatch)
        anchor = json.loads(n.db.path.with_suffix(".anchor.json").read_text())
        with n.db.read() as c:
            self.assertEqual(c.execute("SELECT hash FROM audit_log WHERE seq=?", (anchor["seq"],)).fetchone()[0], anchor["hash"])
        return n

    def test_crash_before_intent_keeps_old_database(self):
        self.crash_restore_at("after_stage")
        self.assertIn("live-only", self.titles())
        n = self.assert_consistent()
        with n.db.read() as c:
            self.assertIn("live-only", [r[0] for r in c.execute("SELECT title FROM memories")])

    def test_crash_after_intent_rolls_forward(self):
        self.crash_restore_at("after_intent")
        self.assertTrue(intent_pending(self.node.db.path))
        with self.assertRaises(ConfigError):  # nothing may use the half-restored state
            with self.node.db.read():
                pass
        n = self.assert_consistent()
        with n.db.read() as c:
            titles = [r[0] for r in c.execute("SELECT title FROM memories")]
        self.assertIn("in-backup", titles)
        self.assertNotIn("live-only", titles)

    def test_crash_after_swap_before_anchor(self):
        self.crash_restore_at("after_replace")
        n = self.assert_consistent()
        with n.db.read() as c:
            self.assertNotIn("live-only", [r[0] for r in c.execute("SELECT title FROM memories")])

    def test_crash_after_anchor_before_intent_removed(self):
        self.crash_restore_at("after_anchor")
        n = self.assert_consistent()
        with n.db.read() as c:
            self.assertIn("in-backup", [r[0] for r in c.execute("SELECT title FROM memories")])

    def test_recovery_is_idempotent(self):
        self.crash_restore_at("after_replace")
        path = self.node.db.path
        self.assertEqual(recover_interrupted_restore(path), "rolled_forward")
        self.assertIsNone(recover_interrupted_restore(path))

    def test_tampered_staging_file_fails_closed(self):
        self.crash_restore_at("after_intent")
        tmp = next(self.node.db.path.parent.glob(".restore-*.db"))
        with open(tmp, "r+b") as f:
            f.seek(100); f.write(b"\xff\xff")
        with self.assertRaises(ConfigError):
            recover_interrupted_restore(self.node.db.path)
        self.assertTrue(intent_pending(self.node.db.path))  # still pending: nothing was guessed

    def test_malformed_intent_fails_closed(self):
        self.crash_restore_at("after_intent")
        intent = self.node.db.path.with_name(self.node.db.path.stem + ".restore-intent.json")
        intent.write_text("{not json")
        with self.assertRaises(ConfigError):
            Node(self.settings).initialize()

    def test_live_database_must_match_intent_after_swap(self):
        self.crash_restore_at("after_replace")
        intent = self.node.db.path.with_name(self.node.db.path.stem + ".restore-intent.json")
        data = json.loads(intent.read_text()); data["anchor"]["hash"] = "0" * 64
        intent.write_text(json.dumps(data))
        with self.assertRaises(ConfigError):
            recover_interrupted_restore(self.node.db.path)
