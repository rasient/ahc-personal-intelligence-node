"""SQLite access. No shared global connection: every operation opens its own short-lived
connection, used by exactly one thread (check_same_thread stays enabled).

Writes use BEGIN IMMEDIATE, which serialises writers. That is what makes the audit hash chain
(read last hash -> append) race-free.
"""
from __future__ import annotations

import sqlite3
from .storage import connect, require_supported_storage
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from . import migrator
from .errors import ConfigError
from .security import fileperms
from .security.maintenance import lease


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._local = threading.local()

    def _connect(self) -> sqlite3.Connection:
        from .backup import intent_pending
        if intent_pending(self.path):
            raise ConfigError("An interrupted restore is pending; run 'ahc-node init' (or 'doctor') to complete it")
        conn = connect(str(self.path), isolation_level=None, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA secure_delete=ON")
        return conn

    @contextmanager
    def read(self):
        if getattr(self._local, "conn", None) is not None:
            yield self._local.conn
            return
        with lease(self.path):
            with self._read() as conn: yield conn

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        """Consistent read snapshot (deferred transaction; WAL readers never block writers)."""
        conn = self._connect()
        try:
            conn.execute("BEGIN")
            yield conn
        finally:
            try:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
            finally:
                conn.close()

    @contextmanager
    def write(self, *, checkpoint_after=True):
        active = getattr(self._local, "conn", None)
        if active is not None:
            # Nested service operations share the outer transaction, with rollback isolation.
            active.execute("SAVEPOINT ahc_nested")
            try:
                yield active
            except BaseException:
                active.execute("ROLLBACK TO ahc_nested")
                raise
            finally:
                active.execute("RELEASE ahc_nested")
            return
        with lease(self.path):
            with self._write(checkpoint_after=checkpoint_after) as conn:
                self._local.conn = conn
                try:
                    yield conn
                finally:
                    self._local.conn = None

    @contextmanager
    def _write(self, *, checkpoint_after=True) -> Iterator[sqlite3.Connection]:
        """One atomic transaction. Data change and audit entry MUST happen inside the same block."""
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        # Checkpoint only nodes with an existing anchor; legacy/offline databases remain usable.
        if checkpoint_after and self.path.with_suffix('.anchor.json').exists():
            from .security.anchor import checkpoint
            checkpoint(self, force=False)

    def initialize(self) -> None:
        with lease(self.path): self._initialize()

    def _initialize(self) -> None:
        fileperms.protect_dir(self.path.parent)
        from .backup import recover_interrupted_restore
        recover_interrupted_restore(self.path)
        conn = self._connect()
        try:
            mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise ConfigError("SQLite WAL mode is not available on this filesystem")
            migrator.migrate(conn)
            from .distributed import Distributed
            conn.execute("BEGIN IMMEDIATE")
            try:
                Distributed(self).migrate_payloads(conn)
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
        fileperms.protect_file(self.path)
