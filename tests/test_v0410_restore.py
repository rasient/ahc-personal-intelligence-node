"""0.4.10 – restore credential rules for a NEW device and for a foreign-lineage archive (audit findings F-A, F-B)."""
import contextlib
import io
import tempfile
from pathlib import Path

from ahc_node import bootstrap, cli
from ahc_node.auth import authenticate
from ahc_node.backup import create_backup, restore_backup
from ahc_node.config import Settings
from ahc_node.errors import AuthenticationFailed
from ahc_node.node import Node

from .helpers import NodeTestCase


def _node(root):
    n = Node(Settings(data_dir=Path(root)))
    n.initialize()
    return n


class NewDeviceRestore(NodeTestCase):
    def test_no_credential_from_the_archive_is_valid_on_a_new_device(self):
        ai = self.make_ai()
        archive = create_backup(self.node.db, Path(self._tmp) / "bk")[0]
        fresh = Path(tempfile.mkdtemp()) / "new"; fresh.mkdir()
        restore_backup(archive, fresh / "ahc.db")
        n2 = _node(fresh)
        with self.assertRaises(AuthenticationFailed):
            authenticate(n2.db, self.owner_token, "s")
        with n2.db.read() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM tokens WHERE revoked_at IS NULL").fetchone()[0], 0)
            # actors and grants are data: they survive, so the node is usable again after re-issuing the owner token
            self.assertGreater(c.execute("SELECT COUNT(*) FROM grants WHERE actor_id=?", (ai.actor_id,)).fetchone()[0], 0)

    def test_owner_recovers_with_reset_owner_token(self):
        archive = create_backup(self.node.db, Path(self._tmp) / "bk")[0]
        fresh = Path(tempfile.mkdtemp()) / "new"; fresh.mkdir()
        restore_backup(archive, fresh / "ahc.db")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(cli.main(["--data-dir", str(fresh), "reset-owner-token"]), 0)
        n2 = _node(fresh)
        token = (fresh / "owner.token").read_text().strip()
        self.assertEqual(authenticate(n2.db, token, "s").name, "owner")
        with self.assertRaises(AuthenticationFailed):
            authenticate(n2.db, self.owner_token, "s")

    def test_restore_audit_counts_the_revocations_only_as_a_number(self):
        archive = create_backup(self.node.db, Path(self._tmp) / "bk")[0]
        fresh = Path(tempfile.mkdtemp()) / "new"; fresh.mkdir()
        restore_backup(archive, fresh / "ahc.db")
        n2 = _node(fresh)
        with n2.db.read() as c:
            detail = c.execute("SELECT detail FROM audit_log WHERE action='system.restore'").fetchone()[0]
        self.assertIn('"count":', detail.replace(" ", ""))
        self.assertNotIn("ahc_", detail)


class ForeignLineageArchive(NodeTestCase):
    def test_other_nodes_owner_token_is_not_valid_after_restoring_its_backup_here(self):
        other = _node(Path(tempfile.mkdtemp()) / "other")
        foreign_token = bootstrap.ensure_owner(other.db)
        archive = create_backup(other.db, Path(self._tmp) / "bk")[0]
        restore_backup(archive, self.node.db.path)  # the live database here is a different node
        with self.assertRaises(AuthenticationFailed):
            authenticate(self.node.db, foreign_token, "s")
