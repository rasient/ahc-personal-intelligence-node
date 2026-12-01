import os
import stat
import tempfile
import unittest
from pathlib import Path

from ahc_node import config
from ahc_node.errors import ConfigError
from ahc_node.security import fileperms


class ConfigTests(unittest.TestCase):
    def test_default_binding_is_loopback(self):
        self.assertEqual(config.DEFAULT_HOST, "127.0.0.1")
        self.assertTrue(config.is_loopback(config.DEFAULT_HOST))
        self.assertEqual(config.Settings(data_dir=Path("x")).host, "127.0.0.1")

    def test_non_loopback_refused_without_explicit_flag(self):
        for host in ("0.0.0.0", "192.168.1.5", "::", "example.com", ""):
            with self.subTest(host=host):
                with self.assertRaises(ConfigError):
                    config.Settings(data_dir=Path("x"), host=host)
        for host in ("127.0.0.1", "localhost", "::1", "[::1]", "127.5.5.5"):
            config.Settings(data_dir=Path("x"), host=host)
        config.Settings(data_dir=Path("x"), host="0.0.0.0", allow_remote=True)

    def test_default_data_dir_per_platform_and_override(self):
        self.assertEqual(config.default_data_dir({"AHC_DATA_DIR": "/tmp/custom"}), Path("/tmp/custom"))
        d = config.default_data_dir({})
        self.assertTrue(str(d).lower().endswith("ahc"))
        self.assertNotIn(str(Path(__file__).resolve().parents[1]), str(d.resolve()))  # never inside a checkout

    def test_allowed_hosts_env(self):
        s = config.load_settings({"AHC_ALLOWED_HOSTS": "a.local, B.local"}, data_dir="x")
        self.assertEqual(s.allowed_hosts, ("a.local", "b.local"))


class FilePermTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    @unittest.skipIf(os.name == "nt", "POSIX modes")
    def test_posix_private_file_and_dir(self):
        d = Path(self.tmp.name) / "data"
        self.assertTrue(fileperms.protect_dir(d).ok)
        self.assertEqual(stat.S_IMODE(d.stat().st_mode), 0o700)
        f = d / "owner.token"
        f.write_text("old")
        os.chmod(f, 0o644)  # pre-existing, too-open file must be tightened
        self.assertTrue(fileperms.write_private_file(f, b"secret").ok)
        self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
        self.assertEqual(f.read_bytes(), b"secret")
        self.assertEqual(fileperms.check_private(f), [])
        os.chmod(f, 0o644)
        self.assertTrue(fileperms.check_private(f))

    @unittest.skipIf(os.name == "nt", "POSIX modes")
    def test_database_and_wal_files_are_private(self):
        from ahc_node.db import Database
        db = Database(Path(self.tmp.name) / "data" / "ahc.db")
        db.initialize()
        with db.write() as c:
            c.execute("INSERT INTO actors (id, actor_type, name, created_at) VALUES ('x','AI','x','t')")
        for p in Path(self.tmp.name, "data").glob("ahc.db*"):
            self.assertEqual(stat.S_IMODE(p.stat().st_mode) & 0o077, 0, p.name)

    def test_windows_branch_uses_icacls_without_touching_posix_modes(self):
        # Exercises the Windows code path with a stub. It does NOT prove real NTFS behaviour.
        calls = []
        real_run, real_flag = fileperms.subprocess.run, fileperms.IS_WINDOWS
        fileperms.subprocess.run = lambda cmd, **kw: calls.append(cmd) or None
        fileperms.IS_WINDOWS = True
        os.environ.setdefault("USERNAME", "tester")
        try:
            f = Path(self.tmp.name) / "t.token"
            f.write_text("x")
            res = fileperms.protect_file(f)
        finally:
            fileperms.subprocess.run, fileperms.IS_WINDOWS = real_run, real_flag
        self.assertTrue(res.ok)
        self.assertEqual(calls[0][0], "icacls")
        self.assertIn("/inheritance:r", calls[0])


class ValidationHelpersTests(unittest.TestCase):
    def test_fts_query_quotes_everything(self):
        from ahc_node.validation import fts_query
        self.assertEqual(fts_query('hello "world" OR x'), '"hello" "world" "OR" "x"*')


if __name__ == "__main__":
    unittest.main()
