"""0.4.6 – key protection levels: passphrase-wrapped vault, no silent downgrade, honest capability report."""
import contextlib
import io
import os
import tempfile
from pathlib import Path
from unittest import mock, TestCase

from ahc_node import cli
from ahc_node.errors import Conflict
from ahc_node.security import keystore
from ahc_node.security.vault import Vault

PASS = "correct horse battery staple"


class Wrapping(TestCase):
    def test_roundtrip_and_wrong_passphrase(self):
        blob = keystore.wrap(b"k" * 32, PASS)
        self.assertTrue(keystore.is_wrapped(blob)); self.assertNotIn(b"k" * 32, blob)
        self.assertEqual(keystore.unwrap(blob, PASS), b"k" * 32)
        with self.assertRaises(Conflict): keystore.unwrap(blob, PASS + "x")

    def test_tampering_and_cost_parameters(self):
        blob = bytearray(keystore.wrap(b"k" * 32, PASS)); blob[-1] ^= 1
        with self.assertRaises(Conflict): keystore.unwrap(bytes(blob), PASS)
        evil = keystore.wrap(b"k" * 32, PASS).replace(b'"n": 32768', b'"n": 99999')
        with self.assertRaises(Conflict): keystore.unwrap(evil, PASS)  # attacker-chosen KDF cost is refused

    def test_weak_passphrase_refused(self):
        with self.assertRaises(Conflict): keystore.wrap(b"k" * 32, "short")

    def test_unique_salt_and_nonce(self):
        self.assertNotEqual(keystore.wrap(b"k" * 32, PASS), keystore.wrap(b"k" * 32, PASS))

    def test_capability_report_never_claims_hardware(self):
        rows = keystore.describe()
        self.assertTrue(all(r["hardware_backed"] in (False, None) for r in rows))
        self.assertEqual({r["name"] for r in rows if r["implemented"]}, {"file", "passphrase"})
        self.assertTrue(all(not r["implemented"] for r in rows if r["name"] in keystore.NOT_IMPLEMENTED))


class ProtectedVault(TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()); self.addCleanup(__import__("shutil").rmtree, self.d, True)
        self.path = self.d / "x.device-key"
        os.environ.pop(keystore.ENV, None); os.environ.pop(keystore.ENV_FILE, None)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in (keystore.ENV, keystore.ENV_FILE)])

    def test_plain_vault_unchanged(self):
        v = Vault(self.path, True)
        self.assertFalse(v.wrapped); self.assertEqual(Vault(self.path).keys, v.keys)

    def test_protect_then_no_silent_fallback(self):
        v = Vault(self.path, True); key = v.keys[0]; v.protect(PASS)
        raw = self.path.read_bytes()
        self.assertTrue(keystore.is_wrapped(raw)); self.assertNotIn(key, raw)
        with self.assertRaises(Conflict): Vault(self.path)                      # no passphrase: refuse, never regenerate
        with self.assertRaises(Conflict): Vault(self.path, True)                # create=True must not overwrite it either
        self.assertEqual(self.path.read_bytes(), raw)
        with self.assertRaises(Conflict): Vault(self.path, passphrase="a different passphrase")
        self.assertEqual(Vault(self.path, passphrase=PASS).keys, [key])

    def test_configured_passphrase_with_plain_vault_is_an_error(self):
        Vault(self.path, True)
        os.environ[keystore.ENV] = PASS
        with self.assertRaises(Conflict): Vault(self.path)

    def test_rotation_and_retirement_keep_the_wrapping(self):
        os.environ[keystore.ENV] = PASS
        v = Vault(self.path, True); old = v.keys[0]
        nonce = os.urandom(12); ct = v.encrypt(nonce, b"data", b"aad")
        v.rotate()
        self.assertTrue(keystore.is_wrapped(self.path.read_bytes()))
        v2 = Vault(self.path); self.assertEqual(len(v2.keys), 2); self.assertEqual(v2.keys[1], old)
        self.assertEqual(v2.decrypt(nonce, ct, b"aad"), b"data")
        v2.keys = [v2.keys[0]]; v2.save()
        self.assertTrue(keystore.is_wrapped(self.path.read_bytes())); self.assertEqual(len(Vault(self.path).keys), 1)

    def test_passphrase_file_must_be_private(self):
        f = self.d / "pass"; f.write_text(PASS); os.chmod(f, 0o644)
        os.environ[keystore.ENV_FILE] = str(f)
        with self.assertRaises(Conflict): keystore.passphrase_from_environment()
        os.chmod(f, 0o600); self.assertEqual(keystore.passphrase_from_environment(), PASS)

    def test_cli_vault_protect_and_status(self):
        data = self.d / "data"
        def run(*a):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                return cli.main(["--data-dir", str(data), *a]), out.getvalue(), err.getvalue()
        self.assertEqual(run("init")[0], 0)
        node_vault = data / "ahc.device-key"
        Vault(node_vault, True)
        self.assertEqual(run("vault-protect")[0], 2)                         # no passphrase configured
        with mock.patch.dict(os.environ, {keystore.ENV: PASS}):
            self.assertEqual(run("vault-protect")[0], 0)
            code, out, _ = run("vault-status")
            self.assertIn("passphrase", out)
        self.assertTrue(keystore.is_wrapped(node_vault.read_bytes()))
        code, out, _ = run("doctor")
        self.assertIn("NOT available", out); self.assertIn("hardware key stores are NOT implemented", out)


from tests.helpers import NodeTestCase  # noqa: E402
from ahc_node.distributed import Distributed  # noqa: E402


class DeviceIdentityUnderProtectedVault(NodeTestCase):
    def test_identity_survives_restart_with_passphrase_only(self):
        with mock.patch.dict(os.environ, {keystore.ENV: PASS}):
            first = Distributed(self.node.db).identify(self.owner)
            vault_file = self.node.db.path.with_suffix(".device-key")
            self.assertTrue(keystore.is_wrapped(vault_file.read_bytes()))
            self.assertEqual(Distributed(self.node.db).identify(self.owner)["fingerprint"], first["fingerprint"])
        with self.assertRaises(Conflict):  # passphrase gone: fails closed, identity is not silently recreated
            Distributed(self.node.db).identify(self.owner)

    def test_rotation_and_retirement_keep_the_passphrase_wrapping(self):
        d = Distributed(self.node.db)
        with mock.patch.dict(os.environ, {keystore.ENV: PASS}):
            first = d.identify(self.owner)["fingerprint"]
            d.rotate_vault(self.owner, "ROTATE:VAULT")
            self.assertEqual(len(Vault(self.node.db.path.with_suffix(".device-key")).keys), 2)
            self.assertEqual(d.retire_vault(self.owner, "RETIRE:OLD-VAULT-KEYS")["retired"], 1)
            self.assertTrue(keystore.is_wrapped(self.node.db.path.with_suffix(".device-key").read_bytes()))
            self.assertEqual(d.identify(self.owner)["fingerprint"], first)
