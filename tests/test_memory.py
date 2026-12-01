import unittest

from ahc_node.errors import Conflict, Forbidden, GovernanceViolation, NotFound, ValidationFailed

from .helpers import NodeTestCase


class MemoryTests(NodeTestCase):
    def test_crud_roundtrip(self):
        m = self.node.memory.create(self.owner, title="Árvíztűrő", content="Hello világ", category="Note", tags=["B", "a", "a"])
        self.assertEqual((m["version"], m["category"], m["tags"]), (1, "note", ["a", "b"]))
        self.assertEqual(self.node.memory.get(self.owner, m["id"])["title"], "Árvíztűrő")
        u = self.node.memory.update(self.owner, m["id"], expected_version=1, content="changed")
        self.assertEqual(u["version"], 2)
        d = self.node.memory.delete(self.owner, m["id"], expected_version=2)
        self.assertTrue(d["deleted"])
        with self.assertRaises(NotFound):
            self.node.memory.get(self.owner, m["id"])

    def test_real_version_history(self):
        m = self.node.memory.create(self.owner, title="t", content="v1", category="note")
        self.node.memory.update(self.owner, m["id"], expected_version=1, content="v2")
        self.node.memory.update(self.owner, m["id"], expected_version=2, content="v3")
        hist = self.node.memory.versions(self.owner, m["id"])
        self.assertEqual([h["version"] for h in hist], [1, 2, 3])
        self.assertEqual([h["content"] for h in hist], ["v1", "v2", "v3"])
        self.assertEqual([h["change_type"] for h in hist], ["CREATE", "UPDATE", "UPDATE"])
        self.assertTrue(all(h["actor_type"] == "HUMAN" for h in hist))

    def test_optimistic_locking(self):
        m = self.node.memory.create(self.owner, title="t", content="c", category="note")
        self.node.memory.update(self.owner, m["id"], expected_version=1, title="first")
        with self.assertRaises(Conflict) as cm:
            self.node.memory.update(self.owner, m["id"], expected_version=1, title="stale")
        self.assertEqual(cm.exception.extra["current_version"], 2)
        with self.assertRaises(Conflict):
            self.node.memory.delete(self.owner, m["id"], expected_version=1)
        self.assertEqual(self.node.memory.get(self.owner, m["id"])["title"], "first")

    def test_update_requires_actual_change_and_rejects_readonly_fields(self):
        m = self.node.memory.create(self.owner, title="t", content="c", category="note")
        with self.assertRaises(ValidationFailed):
            self.node.memory.update(self.owner, m["id"], expected_version=1, title="t")
        with self.assertRaises(ValidationFailed):
            self.node.memory.update(self.owner, m["id"], expected_version=1, confirmation_status="HUMAN_CONFIRMED")
        with self.assertRaises(ValidationFailed):
            self.node.memory.update(self.owner, m["id"], expected_version=1, governance_class="AUTONOMOUS_ALLOWED")

    def test_ai_edit_of_human_confirmed_memory_loses_confirmation(self):
        """Requirement 5."""
        m = self.node.memory.create(self.owner, title="t", content="human wrote this", category="note")
        self.assertEqual(m["confirmation_status"], "HUMAN_CONFIRMED")
        ai = self.make_ai()
        u = self.node.memory.update(ai, m["id"], expected_version=1, content="ai rewrote this")
        self.assertEqual(u["confirmation_status"], "AI_MODIFIED")
        again = self.node.memory.update(ai, m["id"], expected_version=2, content="ai again")
        self.assertEqual(again["confirmation_status"], "AI_MODIFIED")
        c = self.node.memory.confirm(self.owner, m["id"], expected_version=3)
        self.assertEqual(c["confirmation_status"], "HUMAN_CONFIRMED")
        hist = self.node.memory.versions(self.owner, m["id"])
        self.assertEqual([h["confirmation_status"] for h in hist],
                         ["HUMAN_CONFIRMED", "AI_MODIFIED", "AI_MODIFIED", "HUMAN_CONFIRMED"])

    def test_ai_created_memory_is_proposed_and_ai_cannot_confirm(self):
        ai = self.make_ai()
        m = self.node.memory.create(ai, title="t", content="c", category="note")
        self.assertEqual(m["confirmation_status"], "AI_PROPOSED")
        with self.assertRaises(Forbidden):
            self.node.memory.confirm(ai, m["id"], expected_version=1)
        with self.node.db.write() as c:  # even with an injected grant the AI is refused
            c.execute("INSERT INTO grants VALUES (?,?,?,?,?,?)", (ai.actor_id, "memory", "confirm", 3, "x", "t"))
        with self.assertRaises(Forbidden):
            self.node.memory.confirm(ai, m["id"], expected_version=1)

    def test_ai_cannot_delete_confirmed_or_touch_constitutional_memory(self):
        ai = self.make_ai()
        confirmed = self.node.memory.create(self.owner, title="t", content="c", category="note")
        with self.assertRaises(GovernanceViolation):
            self.node.memory.delete(ai, confirmed["id"], expected_version=1)
        const = self.node.memory.create(self.owner, title="rule", content="c", category="constitution")
        self.assertEqual(const["governance_class"], "CONSTITUTIONAL")
        with self.assertRaises(GovernanceViolation):
            self.node.memory.update(ai, const["id"], expected_version=1, content="x")
        with self.assertRaises(GovernanceViolation):
            self.node.memory.create(ai, title="new rule", content="c", category="Alkotmány")

    def test_ai_cannot_lower_sensitivity_or_relax_class_by_recategorising(self):
        ai = self.make_ai()
        m = self.node.memory.create(ai, title="t", content="c", category="finance", sensitivity=1)
        self.assertEqual(m["governance_class"], "HUMAN_REQUIRED")
        with self.assertRaises(Forbidden):
            self.node.memory.update(ai, m["id"], expected_version=1, sensitivity=0)
        u = self.node.memory.update(ai, m["id"], expected_version=1, category="note")
        self.assertEqual(u["governance_class"], "HUMAN_REQUIRED")  # sticky for AI

    def test_validation(self):
        bad = [dict(title="", content="c", category="note"), dict(title="t", content="c", category="no spaces!"),
               dict(title="t", content="c\x00", category="note"), dict(title="t", content="c", category="note", sensitivity=9),
               dict(title="t", content="c", category="note", tags="abc"), dict(title="t" * 500, content="c", category="note")]
        for kw in bad:
            with self.subTest(kw=kw):
                with self.assertRaises(ValidationFailed):
                    self.node.memory.create(self.owner, **kw)


class SearchTests(NodeTestCase):
    def test_fts_basic_diacritics_prefix_and_ranking(self):
        a = self.node.memory.create(self.owner, title="Árvíztűrő tükörfúrógép", content="mondat", category="note")
        self.node.memory.create(self.owner, title="other", content="nothing relevant", category="note")
        res = self.node.memory.search(self.owner, "arvizturo")
        self.assertEqual([r["id"] for r in res], [a["id"]])
        self.assertEqual(self.node.memory.search(self.owner, "tükörf")[0]["id"], a["id"])  # prefix

    def test_search_reflects_update_and_delete(self):
        m = self.node.memory.create(self.owner, title="alpha", content="first", category="note")
        self.assertEqual(len(self.node.memory.search(self.owner, "first")), 1)
        self.node.memory.update(self.owner, m["id"], expected_version=1, content="second")
        self.assertEqual(len(self.node.memory.search(self.owner, "first")), 0)
        self.assertEqual(len(self.node.memory.search(self.owner, "second")), 1)
        self.node.memory.delete(self.owner, m["id"], expected_version=2)
        self.assertEqual(len(self.node.memory.search(self.owner, "second")), 0)

    def test_fts_syntax_injection_is_neutralised(self):
        self.node.memory.create(self.owner, title="hello world", content="c", category="note")
        for q in ['hello" OR "x', "hello AND NOT", "NEAR(", "col:hello", '"', "hello*", "title:*"]:
            with self.subTest(q=q):
                try:
                    self.node.memory.search(self.owner, q)
                except ValidationFailed:
                    pass  # no searchable word at all is a clean validation error, never an SQL error
        with self.assertRaises(ValidationFailed):
            self.node.memory.search(self.owner, "***")

    def test_limit_applies_after_permission_filtering(self):
        """Requirement 20: 10 secret hits rank first, but a limit-2 search must still return the
        2 visible ones instead of 2 filtered-away rows."""
        for i in range(10):
            self.node.memory.create(self.owner, title="needle needle needle", content="needle " * 20, category="note", sensitivity=3)
        visible = [self.node.memory.create(self.owner, title=f"visible {i}", content="a needle in text", category="note", sensitivity=0)
                   for i in range(3)]
        ai = self.make_ai(grants=[("memory", "read", 0)])
        res = self.node.memory.search(ai, "needle", limit=2)
        self.assertEqual(len(res), 2)
        self.assertTrue(all(r["sensitivity"] == 0 for r in res))
        self.assertTrue({r["id"] for r in res} <= {v["id"] for v in visible})
        self.assertEqual(len(self.node.memory.list(ai)["items"]), 3)

    def test_list_pagination(self):
        for i in range(5):
            self.node.memory.create(self.owner, title=f"m{i}", content="c", category="note")
        p1 = self.node.memory.list(self.owner, limit=2)
        p2 = self.node.memory.list(self.owner, limit=2, after_seq=p1["next_cursor"])
        p3 = self.node.memory.list(self.owner, limit=2, after_seq=p2["next_cursor"])
        self.assertEqual([len(p["items"]) for p in (p1, p2, p3)], [2, 2, 1])
        self.assertIsNone(p3["next_cursor"])


if __name__ == "__main__":
    unittest.main()

    def test_search_equal_rank_has_stable_order(self):
        ids = [self.node.memory.create(self.owner, title='stableword', content='stableword', category='note')['id'] for _ in range(4)]
        result = self.node.memory.search(self.owner, 'stableword', limit=2)
        self.assertEqual([r['id'] for r in result], sorted(ids)[:2])
