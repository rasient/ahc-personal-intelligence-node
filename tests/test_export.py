import unittest

from ahc_node.services.export import verify_export_document

from .helpers import NodeTestCase


class ExportTests(NodeTestCase):
    def test_export_is_consistent_verifiable_and_anchored(self):
        m = self.node.memory.create(self.owner, title="a", content="b", category="note")
        self.node.memory.update(self.owner, m["id"], expected_version=1, content="c")
        self.node.decisions.create(self.owner, title="d", rationale="r", category="note")
        doc = self.node.export.export(self.owner)
        self.assertTrue(verify_export_document(doc))
        self.assertEqual((len(doc["data"]["memories"]), len(doc["data"]["memory_versions"]), len(doc["data"]["decisions"]),
                          len(doc["data"]["decision_versions"])), (1, 2, 1, 1))
        self.assertEqual(self.audit_rows()[-1]["action"], "export.create")
        self.assertGreaterEqual(doc["audit_anchor"]["seq"], 3)
        doc["data"]["memories"][0]["content"] = "tampered"
        self.assertFalse(verify_export_document(doc))

    def test_export_is_filtered_by_clearance_and_needs_read_grants(self):
        self.node.memory.create(self.owner, title="public", content="p", category="note", sensitivity=0)
        self.node.memory.create(self.owner, title="secret", content="TOPSECRET", category="note", sensitivity=3)
        ai = self.make_actor("AI", "exporter", [("export", "read", 1), ("memory", "read", 1)])
        doc = self.node.export.export(ai)
        self.assertEqual([m["title"] for m in doc["data"]["memories"]], ["public"])
        self.assertNotIn("TOPSECRET", str(doc))
        ai2 = self.make_actor("AI", "exporter2", [("export", "read", 3)])  # no memory:read -> nothing leaks
        self.assertEqual(self.node.export.export(ai2)["data"]["memories"], [])


if __name__ == "__main__":
    unittest.main()
