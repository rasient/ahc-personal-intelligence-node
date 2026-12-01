"""Versioned SQL migrations with checksum verification (applied migrations must not change)."""
from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .errors import MigrationError
from .util import utc_now

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str
    checksum: str


def discover() -> list[Migration]:
    found: list[Migration] = []
    for p in sorted(MIGRATIONS_DIR.glob("*.sql")):
        m = _NAME.match(p.name)
        if not m:
            raise MigrationError(f"bad migration file name: {p.name}")
        sql = p.read_text(encoding="utf-8")
        found.append(Migration(int(m.group(1)), m.group(2), sql, hashlib.sha256(sql.encode()).hexdigest()))
    versions = [m.version for m in found]
    if versions != list(range(1, len(versions) + 1)):
        raise MigrationError("migration versions must be contiguous starting at 1")
    return found


def latest_version() -> int:
    return len(discover())


def _applied(conn: sqlite3.Connection) -> dict[int, sqlite3.Row]:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    if not exists:
        return {}
    return {r["version"]: r for r in conn.execute("SELECT * FROM schema_migrations")}


def check_compatible(conn: sqlite3.Connection) -> int:
    """Raise if the database has unknown/modified migrations. Returns the applied version."""
    known = {m.version: m for m in discover()}
    applied = _applied(conn)
    for v, row in applied.items():
        if v not in known:
            raise MigrationError("database schema is newer than this software")
        if row["checksum"] != known[v].checksum:
            raise MigrationError(f"migration {v} was modified after being applied")
    return max(applied) if applied else 0


def migrate(conn: sqlite3.Connection) -> int:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    check_compatible(conn)
    applied = _applied(conn)
    for m in discover():
        if m.version in applied:
            continue
        script = (
            "BEGIN IMMEDIATE;\n"
            + m.sql
            + f"\nINSERT INTO schema_migrations (version, name, checksum, applied_at) "
            f"VALUES ({m.version}, '{m.name}', '{m.checksum}', '{utc_now()}');\nCOMMIT;\n"
        )
        try:
            conn.executescript(script)
        except sqlite3.Error as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigrationError(f"migration {m.version} failed: {exc}") from exc
    return latest_version()
