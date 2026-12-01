from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from ahc_node import bootstrap
from ahc_node.auth import ActorContext, authenticate
from ahc_node.config import Settings
from ahc_node.node import Node


class NodeTestCase(unittest.TestCase):
    """Fresh node (own temp data dir) per test, with an owner and helper to mint actors."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="ahc-test-")
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)
        self.settings = Settings(data_dir=Path(self._tmp) / "data", allowed_hosts=("localhost", "testserver"))
        self.node = Node(self.settings)
        self.node.initialize()
        self.owner_token = bootstrap.ensure_owner(self.node.db)
        self.owner = authenticate(self.node.db, self.owner_token, "test-session-owner")

    def make_actor(self, actor_type: str, name: str, grants=()) -> ActorContext:
        res = self.node.admin.create_actor(self.owner, name=name, actor_type=actor_type)
        aid = res["actor"]["id"]
        for resource, action, sens in grants:
            self.node.admin.set_grant(self.owner, aid, resource, action, sens)
        return authenticate(self.node.db, res["token"], f"session-{name}")

    def make_ai(self, grants=None) -> ActorContext:
        grants = grants if grants is not None else [
            ("memory", "read", 1), ("memory", "write", 1), ("memory", "delete", 1),
            ("decision", "read", 1), ("decision", "write", 1), ("decision", "approve", 1)]
        return self.make_actor("AI", "assistant", grants)

    def audit_rows(self):
        with self.node.db.read() as c:
            return [dict(r) for r in c.execute("SELECT * FROM audit_log ORDER BY seq")]
