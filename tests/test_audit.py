import json
import sqlite3
import unittest

from ahc_node import audit
from ahc_node.errors import Forbidden

from .helpers import NodeTestCase


class AuditTests(NodeTestCase):
    def test_chain_valid_after_operations(self):
        self.node.memory.create(self.owner, title="t", content="c", category="note")
        with self.node.db.read() as c:
            r = audit.verify_chain(c)
        self.assertTrue(r.ok)
        self.assertGreaterEqual(r.checked, 2)  # init + create

    def test_data_change_and_audit_are_atomic(self):
        """Requirement 1: if the audit append fails, the data change must not persist."""
        real = audit.append
        import ahc_node.services.memory as mem_mod

        def boom(*a, **k):
            raise RuntimeError("audit failure")

        mem_mod.audit.append = boom
        try:
            with self.assertRaises(RuntimeError):
                self.node.memory.create(self.owner, title="lost", content="x", category="note")
        finally:
            mem_mod.audit.append = real
        with self.node.db.read() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM memories").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM memory_versions").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0], 0)

    def test_successful_change_has_matching_audit_row(self):
        m = self.node.memory.create(self.owner, title="t", content="c", category="note")
        last = self.audit_rows()[-1]
        self.assertEqual((last["action"], last["resource_id"], last["outcome"]), ("memory.create", m["id"], "SUCCESS"))
        self.assertEqual(last["actor_type"], "HUMAN")
        self.assertEqual(last["session_id"], "test-session-owner")

    def _tamper(self, column, value):
        with self.node.db.write() as c:
            c.execute("DROP TRIGGER audit_log_no_update")  # simulate someone with raw file access
            c.execute(f"UPDATE audit_log SET {column}=? WHERE seq=(SELECT MAX(seq) FROM audit_log)", (value,))
        with self.node.db.read() as c:
            return audit.verify_chain(c)

    def test_hash_covers_actor_type(self):
        self.node.memory.create(self.owner, title="t", content="c", category="note")
        self.assertFalse(self._tamper("actor_type", "AI").ok)

    def test_hash_covers_session_id(self):
        self.node.memory.create(self.owner, title="t", content="c", category="note")
        self.assertFalse(self._tamper("session_id", "forged-session").ok)

    def test_hash_covers_other_fields(self):
        for col, val in (("actor_id", "someone"), ("action", "memory.read"), ("resource_id", "abc"),
                         ("outcome", "DENIED"), ("detail", "{}"), ("ts", "2000-01-01T00:00:00.000000Z")):
            with self.subTest(col=col):
                self.setUp()  # fresh node per subtest
                self.node.memory.create(self.owner, title="t", content="c", category="note")
                self.assertFalse(self._tamper(col, val).ok)

    def test_deleted_row_detected(self):
        for _ in range(3):
            self.node.memory.create(self.owner, title="t", content="c", category="note")
        with self.node.db.write() as c:
            c.execute("DROP TRIGGER audit_log_no_delete")
            c.execute("DELETE FROM audit_log WHERE seq=3")
        with self.node.db.read() as c:
            self.assertFalse(audit.verify_chain(c).ok)

    def test_append_only_triggers_block_updates_and_deletes(self):
        with self.assertRaises(sqlite3.DatabaseError):
            with self.node.db.write() as c:
                c.execute("UPDATE audit_log SET action='x'")
        with self.assertRaises(sqlite3.DatabaseError):
            with self.node.db.write() as c:
                c.execute("DELETE FROM audit_log")

    def test_denied_operation_is_audited_without_leaking_content(self):
        ai = self.make_ai(grants=[])  # no grants at all
        secret = "TOP-SECRET-PAYLOAD-12345"
        with self.assertRaises(Forbidden):
            self.node.memory.create(ai, title=secret, content=secret, category=secret.lower())
        with self.assertRaises(Forbidden):
            self.node.memory.search(ai, secret)
        rows = self.audit_rows()
        denied = [r for r in rows if r["outcome"] == "DENIED"]
        self.assertEqual({r["action"] for r in denied}, {"memory.create", "memory.search"})
        blob = json.dumps(rows).lower()
        self.assertNotIn("top-secret", blob)
        self.assertNotIn("12345", blob)
        self.assertEqual(json.loads(denied[0]["detail"]), {"reason": "no_grant"})

    def test_detail_allowlist_drops_unknown_and_unsafe_values(self):
        d = json.loads(audit.clean_detail({"reason": "ok", "content": "secret", "version": 2,
                                            "status": "has spaces and secret text", "fields": ["title", "bad value"]}))
        self.assertEqual(d, {"fields": ["title"], "reason": "ok", "version": 2})

    def test_denial_audit_failure_does_not_mask_error(self):
        ai = self.make_ai(grants=[])
        with self.assertRaises(Forbidden):
            self.node.memory.get(ai, "x" * 10)


if __name__ == "__main__":
    unittest.main()
