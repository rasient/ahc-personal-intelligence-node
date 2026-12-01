"""0.4.6 – client gateway: failed authentication is audited; challenge lifecycle."""
import json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ahc_node import audit, client_access as ca
from ahc_node.errors import AuthenticationFailed

from .helpers import NodeTestCase


class ClientAuthAudit(NodeTestCase):
    def setUp(self):
        super().setUp()
        ca._last_deny[0] = 0.0
        self.key = Ed25519PrivateKey.generate()
        self.pub = self.key.public_key().public_bytes_raw().hex()

    def issue(self, resource="memory"):
        return ca.issue(self.node.db, self.owner_token, "127.0.0.1", resource, f"ALLOW:127.0.0.1:{resource}:0:{self.pub}", self.pub)

    def args(self, s):
        return (self.node.db, s["token"], "127.0.0.1", "memory")

    def sign(self, s, nonce, key=None):
        return (key or self.key).sign(ca.proof_message(s["id"], "memory", nonce)).hex()

    def denials(self):
        return [r for r in self.audit_rows() if r["action"] == "client.auth_failed"]

    def test_wrong_token_is_audited_without_secrets(self):
        s = self.issue()
        with self.assertRaises(AuthenticationFailed):
            ca.read(self.node.db, "client_" + "A" * 40, "127.0.0.1", "memory")
        rows = self.denials()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["outcome"], "DENIED")
        self.assertEqual(json.loads(rows[0]["detail"]), {"reason": "invalid_session"})
        self.assertNotIn("AAAA", json.dumps(rows[0], default=str))
        self.assertNotIn(s["token"], json.dumps(rows[0], default=str))

    def test_bad_proof_is_audited_with_session_and_burns_the_challenge(self):
        s = self.issue(); ch = ca.challenge(*self.args(s))
        bad = self.sign(s, ch["nonce"], Ed25519PrivateKey.generate())
        with self.assertRaises(AuthenticationFailed):
            ca.read(*self.args(s), ch["nonce"], bad)
        row = self.denials()[-1]
        self.assertEqual(json.loads(row["detail"]), {"reason": "proof_invalid"})
        self.assertEqual(row["resource_id"], s["id"])
        # the challenge is burned: even the correct signature no longer works
        ca._last_deny[0] = 0.0
        with self.assertRaises(AuthenticationFailed):
            ca.read(*self.args(s), ch["nonce"], self.sign(s, ch["nonce"]))
        self.assertEqual(json.loads(self.denials()[-1]["detail"]), {"reason": "challenge_invalid"})
        self.assertNotIn(ch["nonce"], json.dumps(self.audit_rows(), default=str))

    def test_denial_audit_is_rate_limited(self):
        self.issue()
        for _ in range(20):
            with self.assertRaises(AuthenticationFailed):
                ca.read(self.node.db, "client_" + "B" * 40, "127.0.0.1", "memory")
        self.assertEqual(len(self.denials()), 1)
        with self.node.db.read() as c:
            self.assertTrue(audit.verify_chain(c).ok)

    def test_success_is_not_a_denial_and_proof_is_single_use(self):
        s = self.issue(); ch = ca.challenge(*self.args(s)); sig = self.sign(s, ch["nonce"])
        self.assertEqual(ca.read(*self.args(s), ch["nonce"], sig)["protocol"], "1.0")
        self.assertEqual(self.denials(), [])
        with self.assertRaises(AuthenticationFailed):
            ca.read(*self.args(s), ch["nonce"], sig)  # replay

    def test_nonce_is_bound_to_its_session(self):
        a, b = self.issue(), self.issue()
        ch = ca.challenge(*self.args(a))
        with self.assertRaises(AuthenticationFailed):  # same key, other session: message and challenge row differ
            ca.read(*self.args(b), ch["nonce"], self.sign(b, ch["nonce"]))

    def test_expired_challenge_is_rejected(self):
        s = self.issue(); ch = ca.challenge(*self.args(s))
        with self.node.db.write() as c:
            c.execute("UPDATE client_challenges SET expires_at='2000-01-01T00:00:00.000000Z'")
        with self.assertRaises(AuthenticationFailed):
            ca.read(*self.args(s), ch["nonce"], self.sign(s, ch["nonce"]))

    def test_one_outstanding_challenge_per_session(self):
        s = self.issue(); first = ca.challenge(*self.args(s)); second = ca.challenge(*self.args(s))
        with self.assertRaises(AuthenticationFailed):
            ca.read(*self.args(s), first["nonce"], self.sign(s, first["nonce"]))
        ca._last_deny[0] = 0.0
        self.assertEqual(ca.read(*self.args(s), second["nonce"], self.sign(s, second["nonce"]))["protocol"], "1.0")

    def test_stolen_token_without_key_is_useless_and_audited(self):
        s = self.issue()
        with self.assertRaises(AuthenticationFailed):
            ca.read(*self.args(s))  # token only, no proof
        self.assertEqual(json.loads(self.denials()[-1]["detail"]), {"reason": "proof_missing"})

    def test_challenge_failures_are_audited_too(self):
        s = self.issue()
        with self.assertRaises(AuthenticationFailed):
            ca.challenge(self.node.db, "client_" + "C" * 40, "127.0.0.1", "memory")
        self.assertEqual(json.loads(self.denials()[-1]["detail"]), {"reason": "invalid_session"})
        ca._last_deny[0] = 0.0
        keyless = ca.issue(self.node.db, self.owner_token, "127.0.0.1", "task", "ALLOW:127.0.0.1:task:0")
        with self.assertRaises(AuthenticationFailed):
            ca.challenge(self.node.db, keyless["token"], "127.0.0.1", "task")
        row = self.denials()[-1]
        self.assertEqual(json.loads(row["detail"]), {"reason": "no_key_bound"}); self.assertEqual(row["resource_id"], keyless["id"])
