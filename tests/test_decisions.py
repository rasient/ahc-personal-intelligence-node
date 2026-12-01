import sqlite3
import unittest

from ahc_node.errors import Conflict, Forbidden, GovernanceViolation, InvalidTransition, NotFound

from .helpers import NodeTestCase


class DecisionTests(NodeTestCase):
    def new(self, ctx=None, category="note", **kw):
        return self.node.decisions.create(ctx or self.owner, title="t", rationale="r", category=category, **kw)

    def test_happy_path_and_history(self):
        d = self.new()
        self.assertEqual((d["status"], d["version"], d["decision_class"]), ("PROPOSED", 1, "AUTONOMOUS_ALLOWED"))
        a = self.node.decisions.transition(self.owner, d["id"], expected_version=1, to_status="APPROVED", note="ok")
        r = self.node.decisions.transition(self.owner, d["id"], expected_version=2, to_status="REVOKED")
        self.assertEqual((a["status"], r["status"]), ("APPROVED", "REVOKED"))
        hist = self.node.decisions.versions(self.owner, d["id"])
        self.assertEqual([h["status"] for h in hist], ["PROPOSED", "APPROVED", "REVOKED"])
        self.assertEqual(hist[1]["note"], "ok")

    def test_illegal_transitions_rejected(self):
        d = self.new()
        for target in ("REVOKED", "PROPOSED"):
            with self.subTest(target=target):
                with self.assertRaises(InvalidTransition):
                    self.node.decisions.transition(self.owner, d["id"], expected_version=1, to_status=target)

    def test_closed_decisions_cannot_be_reactivated(self):
        """Requirement 9, for each terminal state."""
        for closer in ("REJECTED", "WITHDRAWN"):
            with self.subTest(closer=closer):
                d = self.new()
                self.node.decisions.transition(self.owner, d["id"], expected_version=1, to_status=closer)
                for target in ("PROPOSED", "APPROVED", "REJECTED", "WITHDRAWN", "REVOKED"):
                    with self.assertRaises(InvalidTransition):
                        self.node.decisions.transition(self.owner, d["id"], expected_version=2, to_status=target)
                with self.assertRaises(InvalidTransition):
                    self.node.decisions.update(self.owner, d["id"], expected_version=2, title="reopened")
        d = self.new()
        self.node.decisions.transition(self.owner, d["id"], expected_version=1, to_status="APPROVED")
        self.node.decisions.transition(self.owner, d["id"], expected_version=2, to_status="REVOKED")
        with self.assertRaises(InvalidTransition):
            self.node.decisions.transition(self.owner, d["id"], expected_version=3, to_status="APPROVED")

    def test_database_triggers_are_a_backstop(self):
        d = self.new()
        self.node.decisions.transition(self.owner, d["id"], expected_version=1, to_status="REJECTED")
        with self.assertRaises(sqlite3.DatabaseError):
            with self.node.db.write() as c:
                c.execute("UPDATE decisions SET status='APPROVED' WHERE id=?", (d["id"],))
        d2 = self.new()
        self.node.decisions.transition(self.owner, d2["id"], expected_version=1, to_status="APPROVED")
        with self.assertRaises(sqlite3.DatabaseError):
            with self.node.db.write() as c:
                c.execute("UPDATE decisions SET title='changed after approval' WHERE id=?", (d2["id"],))

    def test_optimistic_lock(self):
        d = self.new()
        self.node.decisions.update(self.owner, d["id"], expected_version=1, title="new title")
        with self.assertRaises(Conflict):
            self.node.decisions.transition(self.owner, d["id"], expected_version=1, to_status="APPROVED")

    def test_server_overrides_ai_classification(self):
        """Requirement 4."""
        ai = self.make_ai()
        d = self.new(ai, category="constitution", requested_class="AUTONOMOUS_ALLOWED")
        self.assertEqual(d["decision_class"], "CONSTITUTIONAL")
        self.assertTrue([r for r in self.audit_rows() if r["action"] == "decision.create"][-1]["detail"].count('"reclassified":true'))
        u = self.node.decisions.update(ai, d["id"], expected_version=1, requested_class="AUTONOMOUS_ALLOWED", title="again")
        self.assertEqual(u["decision_class"], "CONSTITUTIONAL")
        u = self.node.decisions.update(ai, d["id"], expected_version=2, category="note", requested_class="AUTONOMOUS_ALLOWED")
        self.assertEqual(u["decision_class"], "CONSTITUTIONAL")  # recategorising cannot downgrade
        self.assertEqual(self.new(ai, category="whatever")["decision_class"], "HUMAN_REQUIRED")
        lifted = self.node.decisions.create(ai, title="change privacy settings", rationale="r", category="note")
        self.assertEqual(lifted["decision_class"], "HUMAN_REQUIRED")

    def test_ai_cannot_approve_human_required_or_constitutional(self):
        ai = self.make_ai()
        for category, cls in (("constitution", "CONSTITUTIONAL"), ("finance", "HUMAN_REQUIRED")):
            with self.subTest(category=category):
                d = self.new(ai, category=category)
                self.assertEqual(d["decision_class"], cls)
                for target in ("APPROVED", "REJECTED"):
                    with self.assertRaises(GovernanceViolation):
                        self.node.decisions.transition(ai, d["id"], expected_version=1, to_status=target)
                ok = self.node.decisions.transition(self.owner, d["id"], expected_version=1, to_status="APPROVED")
                self.assertEqual(ok["status"], "APPROVED")
                with self.assertRaises(GovernanceViolation):  # AI can't revoke a human-gated approval
                    self.node.decisions.transition(ai, d["id"], expected_version=2, to_status="REVOKED")

    def test_ai_may_decide_autonomous_class_and_withdraw_own(self):
        ai = self.make_ai()
        d = self.new(ai)
        self.assertEqual(self.node.decisions.transition(ai, d["id"], expected_version=1, to_status="APPROVED")["status"], "APPROVED")
        d2 = self.new(ai, category="finance")
        self.assertEqual(self.node.decisions.transition(ai, d2["id"], expected_version=1, to_status="WITHDRAWN")["status"], "WITHDRAWN")
        other = self.new(self.owner)
        with self.assertRaises(Forbidden):  # not the creator
            self.node.decisions.transition(ai, other["id"], expected_version=1, to_status="WITHDRAWN")

    def test_ai_cannot_edit_someone_elses_proposal(self):
        ai = self.make_ai()
        d = self.new(self.owner)
        with self.assertRaises(Forbidden):
            self.node.decisions.update(ai, d["id"], expected_version=1, title="hijack")

    def test_clearance_applies_to_decisions(self):
        d = self.new(self.owner, sensitivity=3)
        ai = self.make_ai()
        with self.assertRaises(NotFound):
            self.node.decisions.get(ai, d["id"])
        self.assertEqual(self.node.decisions.list(ai)["items"], [])


if __name__ == "__main__":
    unittest.main()
