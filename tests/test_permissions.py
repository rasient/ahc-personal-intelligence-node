import unittest

from ahc_node.errors import Forbidden, NotFound

from .helpers import NodeTestCase


class PermissionTests(NodeTestCase):
    def test_new_actor_is_default_deny_everywhere(self):
        ai = self.make_ai(grants=[])
        m = self.node.memory.create(self.owner, title="t", content="c", category="note")
        d = self.node.decisions.create(self.owner, title="d", rationale="r", category="note")
        calls = [
            lambda: self.node.memory.get(ai, m["id"]),
            lambda: self.node.memory.list(ai),
            lambda: self.node.memory.search(ai, "t"),
            lambda: self.node.memory.versions(ai, m["id"]),
            lambda: self.node.memory.create(ai, title="x", content="y", category="note"),
            lambda: self.node.memory.update(ai, m["id"], expected_version=1, title="n"),
            lambda: self.node.memory.delete(ai, m["id"], expected_version=1),
            lambda: self.node.decisions.get(ai, d["id"]),
            lambda: self.node.decisions.list(ai),
            lambda: self.node.decisions.versions(ai, d["id"]),
            lambda: self.node.decisions.create(ai, title="x", rationale="y", category="note"),
            lambda: self.node.decisions.transition(ai, d["id"], expected_version=1, to_status="APPROVED"),
            lambda: self.node.audit.list(ai),
            lambda: self.node.audit.verify(ai),
            lambda: self.node.export.export(ai),
            lambda: self.node.backups.create(ai),
            lambda: self.node.admin.list_actors(ai),
            lambda: self.node.admin.create_actor(ai, name="x", actor_type="AI"),
        ]
        for i, call in enumerate(calls):
            with self.subTest(call=i):
                with self.assertRaises(Forbidden):
                    call()

    def test_ai_cannot_modify_own_or_any_permissions(self):
        ai = self.make_ai()
        with self.assertRaises(Forbidden):
            self.node.admin.set_grant(ai, ai.actor_id, "memory", "read", 3)
        with self.assertRaises(Forbidden):
            self.node.admin.set_grant(ai, ai.actor_id, "admin", "manage", 3)

    def test_ai_can_never_hold_forbidden_permissions(self):
        ai = self.make_ai()
        for res, act in (("admin", "manage"), ("memory", "confirm"), ("backup", "create")):
            with self.subTest(res=res):
                with self.assertRaises(Forbidden):
                    self.node.admin.set_grant(self.owner, ai.actor_id, res, act, 0)
        # even if someone injects the row straight into the database, the check still refuses
        with self.node.db.write() as c:
            c.execute("INSERT INTO grants VALUES (?,?,?,?,?,?)", (ai.actor_id, "admin", "manage", 3, "x", "t"))
        with self.assertRaises(Forbidden):
            self.node.admin.create_actor(ai, name="evil", actor_type="HUMAN")

    def test_human_cannot_modify_own_grants(self):
        # admin2 holds memory:read at 3, so every check EXCEPT the self-modification rule would pass.
        h = self.make_actor("HUMAN", "admin2", [("admin", "manage", 3), ("memory", "read", 3)])
        with self.assertRaises(Forbidden):
            self.node.admin.set_grant(h, h.actor_id, "memory", "read", 1)
        with self.assertRaises(Forbidden):
            self.node.admin.revoke_grant(h, h.actor_id, "memory", "read")
        with self.assertRaises(Forbidden):
            self.node.admin.disable_actor(h, h.actor_id)
        reasons = [r["detail"] for r in self.audit_rows() if r["outcome"] == "DENIED"]
        self.assertEqual(reasons.count('{"reason":"self_modification"}'), 3)
        # control: the same call on ANOTHER actor works, so the rule above is what blocked it
        other = self.make_ai(grants=[("memory", "read", 3)])
        self.node.admin.set_grant(h, other.actor_id, "memory", "read", 1)

    def test_cannot_grant_more_than_held(self):
        h = self.make_actor("HUMAN", "limited-admin", [("admin", "manage", 3), ("memory", "read", 1)])
        target = self.make_ai(grants=[])
        with self.assertRaises(Forbidden):
            self.node.admin.set_grant(h, target.actor_id, "memory", "read", 3)
        with self.assertRaises(Forbidden):
            self.node.admin.set_grant(h, target.actor_id, "memory", "write", 0)  # does not hold write
        self.node.admin.set_grant(h, target.actor_id, "memory", "read", 1)

    def test_revoked_grant_and_disabled_actor_lose_access(self):
        ai = self.make_ai()
        self.node.memory.create(ai, title="t", content="c", category="note")
        self.node.admin.revoke_grant(self.owner, ai.actor_id, "memory", "write")
        with self.assertRaises(Forbidden):
            self.node.memory.create(ai, title="t", content="c", category="note")
        self.node.admin.disable_actor(self.owner, ai.actor_id)
        with self.assertRaises(Forbidden):
            self.node.memory.list(ai)

    def test_clearance_hides_existence_and_read_paths_are_checked(self):
        secret = self.node.memory.create(self.owner, title="secret", content="s", category="note", sensitivity=3)
        ai = self.make_ai()  # clearance 1
        with self.assertRaises(NotFound):
            self.node.memory.get(ai, secret["id"])  # not Forbidden: existence is not leaked
        with self.assertRaises(NotFound):
            self.node.memory.versions(ai, secret["id"])
        with self.assertRaises(NotFound):
            self.node.memory.get(ai, "0" * 32)  # indistinguishable from a really missing id
        with self.assertRaises(Forbidden):
            self.node.memory.create(ai, title="x", content="y", category="note", sensitivity=2)

    def test_token_is_stored_only_as_hash(self):
        with self.node.db.read() as c:
            hashes = [r[0] for r in c.execute("SELECT token_hash FROM tokens")]
        self.assertNotIn(self.owner_token, hashes)
        self.assertTrue(all(len(h) == 64 for h in hashes))

    def test_tokens_are_random_and_prefixed(self):
        from ahc_node.security.tokens import generate_token
        tokens = {generate_token() for _ in range(200)}
        self.assertEqual(len(tokens), 200)
        self.assertTrue(all(t.startswith("ahc_") and len(t) >= 47 for t in tokens))

    def test_rotated_token_invalidates_old_one(self):
        from ahc_node.auth import authenticate
        from ahc_node.errors import AuthenticationFailed
        res = self.node.admin.create_actor(self.owner, name="rot2", actor_type="AI")
        new = self.node.admin.rotate_token(self.owner, res["actor"]["id"])["token"]
        with self.assertRaises(AuthenticationFailed):
            authenticate(self.node.db, res["token"], "s")
        self.assertEqual(authenticate(self.node.db, new, "s").actor_id, res["actor"]["id"])


if __name__ == "__main__":
    unittest.main()
