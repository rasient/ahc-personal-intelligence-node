import sqlite3
import unittest

from ahc_node import migrator
from ahc_node.errors import MigrationError

from .helpers import NodeTestCase


class MigrationTests(NodeTestCase):
    def test_all_migrations_applied_and_wal_enabled(self):
        with self.node.db.read() as c:
            versions = [r["version"] for r in c.execute("SELECT version FROM schema_migrations ORDER BY version")]
            self.assertEqual(versions, list(range(1, migrator.latest_version() + 1)))
            self.assertEqual(c.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")

    def test_initialize_is_idempotent(self):
        self.node.initialize()
        self.node.initialize()
        with self.node.db.read() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0], migrator.latest_version())

    def test_modified_applied_migration_is_rejected(self):
        with self.node.db.write() as c:
            c.execute("UPDATE schema_migrations SET checksum='deadbeef' WHERE version=1")
        with self.assertRaises(MigrationError):
            self.node.initialize()

    def test_database_newer_than_software_is_rejected(self):
        with self.node.db.write() as c:
            c.execute("INSERT INTO schema_migrations VALUES (999,'future','x','2030-01-01T00:00:00.000000Z')")
        with self.assertRaises(MigrationError):
            self.node.initialize()

    def test_connections_are_not_shared_between_calls(self):
        # Requirement 3: no global connection; each context yields a distinct connection object.
        with self.node.db.read() as a:
            with self.node.db.read() as b:
                self.assertIsNot(a, b)
        with self.assertRaises(sqlite3.ProgrammingError):
            with self.node.db.read() as c:
                pass
            c.execute("SELECT 1")  # closed after the block


if __name__ == "__main__":
    unittest.main()
