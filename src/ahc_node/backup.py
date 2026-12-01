"""Consistent, verifiable, restorable backups.

Archive (*.ahcbak, a zip) contains exactly two members:
  manifest.json  format, schema version, db size + SHA-256, audit head, counts
  ahc.db         a consistent snapshot taken with SQLite's online backup API (safe while serving)

Restore verifies the archive (exact member set, size, SHA-256), runs PRAGMA integrity_check,
checks schema/migration compatibility and the audit hash chain, then swaps the file in. The
previous database is kept next to it as `ahc.db.pre-restore-<timestamp>`.

Restore is an OFFLINE operation: stop the server first (CLI only, deliberately not in the API).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
from .storage import connect, require_supported_storage
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO

from . import __version__, audit, migrator
from .db import Database
from .security.maintenance import lease
from .errors import BackupError
from .security import fileperms
from .util import utc_now

ARCHIVE_FORMAT = "ahc-backup"
FORMAT_VERSION = 1
_MEMBERS = {"manifest.json", "ahc.db"}
_CHUNK = 1 << 20


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def _open_ro(path: Path) -> sqlite3.Connection:
    conn = connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


def _create_backup(db: Database, dest_dir: Path) -> tuple[Path, dict[str, Any]]:
    dest_dir = Path(dest_dir)
    fileperms.protect_dir(dest_dir)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    final = dest_dir / f"ahc-backup-{stamp}-{secrets.token_hex(2)}.ahcbak"
    tmp_db = dest_dir / f".tmp-{secrets.token_hex(6)}.db"
    tmp_zip = dest_dir / f".tmp-{secrets.token_hex(6)}.zip"
    try:
        src = db._connect()
        try:
            dst = connect(str(tmp_db))
            try:
                src.backup(dst)  # one step = one consistent snapshot, even with concurrent writers
                dst.execute("PRAGMA journal_mode=DELETE")  # single self-contained file
            finally:
                dst.close()
        finally:
            src.close()
        fileperms.protect_file(tmp_db)

        snap = _open_ro(tmp_db)
        try:
            if snap.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BackupError("snapshot failed integrity_check")
            chain = audit.verify_chain(snap)
            manifest = {
                "format": ARCHIVE_FORMAT, "format_version": FORMAT_VERSION, "created_at": utc_now(),
                "app_version": __version__, "schema_version": migrator.check_compatible(snap),
                "db_size": tmp_db.stat().st_size, "db_sha256": _sha256_file(tmp_db),
                "audit_head": {"seq": chain.head_seq, "hash": chain.head_hash},
                "audit_chain_ok": chain.ok,
                "counts": {
                    "memories": snap.execute("SELECT COUNT(*) FROM memories").fetchone()[0],
                    "decisions": snap.execute("SELECT COUNT(*) FROM decisions").fetchone()[0],
                },
            }
        finally:
            snap.close()

        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True))
            zf.write(tmp_db, "ahc.db")
        os.replace(tmp_zip, final)
        fileperms.protect_file(final)
        return final, manifest
    finally:
        for p in (tmp_db, tmp_zip):
            try:
                p.unlink()
            except FileNotFoundError:
                pass


_INTENT_SUFFIX = ".restore-intent.json"
_TMP_NAME = re.compile(r"^\.restore-[0-9a-f]{12}\.db$")


def _crash_point(name: str) -> None:
    """No-op in production. Crash tests replace it in a subprocess to kill the process at a named step."""


def _intent_path(target_db: Path) -> Path:
    return target_db.with_name(target_db.stem + _INTENT_SUFFIX)


def intent_pending(target_db: Path) -> bool:
    return _intent_path(Path(target_db)).exists()


def _carry_over_security_state(old: sqlite3.Connection, stage: sqlite3.Connection) -> int:
    """A restore must never re-open a door that was closed after the backup was taken.

    Carried from the live database into the staged one: revoked tokens stay revoked, DISABLED actors stay
    disabled, and grants for actors known to both databases can only get narrower (intersection, lower
    sensitivity ceiling). Returns the number of changes (audit detail only, no content)."""
    n = 0
    now = utc_now()
    live_tokens = {r[0] for r in old.execute("SELECT token_hash FROM tokens")}
    # Tokens are never deleted, so a token that the live database never issued comes from another lineage
    # (a backup of a different node, or a forged archive): it must not become valid here.
    for (h,) in stage.execute("SELECT token_hash FROM tokens WHERE revoked_at IS NULL").fetchall():
        if h not in live_tokens:
            n += stage.execute("UPDATE tokens SET revoked_at=? WHERE token_hash=?", (now, h)).rowcount
    revoked = [r[0] for r in old.execute("SELECT token_hash FROM tokens WHERE revoked_at IS NOT NULL")]
    for h in revoked:
        n += stage.execute("UPDATE tokens SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL", (now, h)).rowcount
    for (aid,) in old.execute("SELECT id FROM actors WHERE status='DISABLED'").fetchall():
        n += stage.execute("UPDATE actors SET status='DISABLED' WHERE id=? AND status<>'DISABLED'", (aid,)).rowcount
    old_actors = {r[0] for r in old.execute("SELECT id FROM actors")}
    live = {(r[0], r[1], r[2]): r[3] for r in old.execute("SELECT actor_id,resource,action,max_sensitivity FROM grants")}
    for (aid,) in stage.execute("SELECT id FROM actors").fetchall():
        if aid not in old_actors:
            n += stage.execute("UPDATE actors SET status='DISABLED' WHERE id=? AND status='ACTIVE'", (aid,)).rowcount
            n += stage.execute("UPDATE tokens SET revoked_at=? WHERE actor_id=? AND revoked_at IS NULL", (now, aid)).rowcount
    for aid, res, act, sens in stage.execute("SELECT actor_id,resource,action,max_sensitivity FROM grants").fetchall():
        if (aid, res, act) not in live:
            n += stage.execute("DELETE FROM grants WHERE actor_id=? AND resource=? AND action=?", (aid, res, act)).rowcount
        elif live[(aid, res, act)] < sens:
            n += stage.execute("UPDATE grants SET max_sensitivity=? WHERE actor_id=? AND resource=? AND action=?",
                               (live[(aid, res, act)], aid, res, act)).rowcount
    return n


def _apply_intent(target_db: Path, intent: dict[str, Any]) -> None:
    """Roll the restore forward. Idempotent: safe to run again after a crash at any point."""
    from .security.vault import atomic_private, sync_dir
    tmp = target_db.parent / intent["tmp"]
    anchor = target_db.with_suffix('.anchor.json')
    if tmp.exists():
        for suffix in ('-wal', '-shm'):
            Path(str(target_db) + suffix).unlink(missing_ok=True)
        os.replace(tmp, target_db)
        sync_dir(target_db.parent)
    _crash_point('after_replace')
    if intent["anchor"] is not None:
        atomic_private(anchor, json.dumps(intent["anchor"]).encode())
    elif anchor.exists():
        anchor.unlink()
        sync_dir(target_db.parent)
    _crash_point('after_anchor')
    _intent_path(target_db).unlink()
    sync_dir(target_db.parent)


def recover_interrupted_restore(target_db: Path) -> str | None:
    """Called while holding the maintenance lease, before any connection is opened.

    Returns None (nothing to do), 'rolled_forward' or 'cleaned'. Anything inconsistent fails closed with ConfigError;
    nothing is ever guessed or deleted silently except stale staging files that no intent refers to."""
    from .errors import ConfigError
    require_supported_storage()
    target_db = Path(target_db)
    path = _intent_path(target_db)
    if not path.exists():
        for stale in target_db.parent.glob(".restore-*.db"):
            if _TMP_NAME.match(stale.name):
                stale.unlink(missing_ok=True)
        return None
    try:
        intent = json.loads(path.read_text(encoding="utf-8"))
        ok = (isinstance(intent, dict) and intent.get("v") == 1 and isinstance(intent.get("tmp"), str)
              and _TMP_NAME.match(intent["tmp"]) and isinstance(intent.get("sha256"), str)
              and isinstance(intent.get("size"), int)
              and (intent.get("anchor") is None or (isinstance(intent["anchor"], dict) and type(intent["anchor"].get("seq")) is int
                                                    and isinstance(intent["anchor"].get("hash"), str))))
        if not ok:
            raise ValueError("malformed restore intent")
    except (ValueError, OSError) as exc:
        raise ConfigError("Interrupted restore: intent record is unreadable; restore the latest backup manually") from exc
    tmp = target_db.parent / intent["tmp"]
    if tmp.exists():
        if tmp.stat().st_size != intent["size"] or _sha256_file(tmp) != intent["sha256"]:
            raise ConfigError("Interrupted restore: staged database does not match its intent record")
    else:
        # The swap already happened. The live database must contain the audit head recorded in the intent.
        if intent["anchor"] is not None:
            conn = _open_ro(target_db)
            try:
                row = conn.execute("SELECT hash FROM audit_log WHERE seq=?", (intent["anchor"]["seq"],)).fetchone()
            finally:
                conn.close()
            if row is None or row["hash"] != intent["anchor"]["hash"]:
                raise ConfigError("Interrupted restore: live database does not match the restore intent")
    _apply_intent(target_db, intent)
    return "rolled_forward"


def _read_manifest(zf: zipfile.ZipFile) -> dict[str, Any]:
    names = zf.namelist()
    if sorted(names) != sorted(_MEMBERS):  # exact set, no duplicates, no paths, no extras
        raise BackupError("archive must contain exactly manifest.json and ahc.db")
    try:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    except (ValueError, KeyError) as exc:
        raise BackupError("unreadable manifest") from exc
    if manifest.get("format") != ARCHIVE_FORMAT or manifest.get("format_version") != FORMAT_VERSION:
        raise BackupError("unsupported archive format")
    for key in ("db_size", "db_sha256", "audit_head", "schema_version"):
        if key not in manifest:
            raise BackupError("incomplete manifest")
    if not isinstance(manifest["db_size"], int) or manifest["db_size"] <= 0:
        raise BackupError("invalid manifest")
    return manifest


def _stream_db(zf: zipfile.ZipFile, manifest: dict[str, Any], sink: BinaryIO | None) -> None:
    info = zf.getinfo("ahc.db")
    if info.file_size != manifest["db_size"]:
        raise BackupError("database size does not match the manifest")
    h, total = hashlib.sha256(), 0
    with zf.open(info) as src:
        while chunk := src.read(_CHUNK):
            total += len(chunk)
            if total > manifest["db_size"]:  # bounded read: no zip-bomb surprises
                raise BackupError("database is larger than declared")
            h.update(chunk)
            if sink is not None:
                sink.write(chunk)
    if total != manifest["db_size"] or h.hexdigest() != manifest["db_sha256"]:
        raise BackupError("checksum mismatch: archive is corrupted or modified")


def verify_backup(archive: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(archive) as zf:
            manifest = _read_manifest(zf)
            _stream_db(zf, manifest, None)
            return manifest
    except zipfile.BadZipFile as exc:
        raise BackupError("not a valid archive") from exc


def _assert_not_in_use(target: Path) -> None:
    """Refuse to swap the file while any other connection has it open.

    In WAL mode, `locking_mode=EXCLUSIVE` needs exclusive access to the shared-memory index, which
    fails if another connection (e.g. a running server mid-request) is attached.
    """
    if not target.exists():
        return
    conn = None
    try:
        conn = connect(str(target), timeout=1.0, isolation_level=None)
        conn.execute("PRAGMA locking_mode=EXCLUSIVE")
        conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        row = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if row and row[0] == 1:
            raise BackupError("database is in use; stop the server before restoring")
    except sqlite3.OperationalError as exc:
        raise BackupError("database is in use; stop the server before restoring") from exc
    finally:
        if conn is not None:
            conn.close()


def _restore_backup(archive: Path, target_db: Path, *, allow_broken_audit: bool = False) -> dict[str, Any]:
    require_supported_storage()
    target_db = Path(target_db)
    target_db.parent.mkdir(parents=True, exist_ok=True)
    tmp = target_db.parent / f".restore-{secrets.token_hex(6)}.db"
    try:
        try:
            with zipfile.ZipFile(archive) as zf:
                manifest = _read_manifest(zf)
                with open(tmp, "xb") as out:
                    _stream_db(zf, manifest, out)
        except zipfile.BadZipFile as exc:
            raise BackupError("not a valid archive") from exc
        fileperms.protect_file(tmp)

        conn = _open_ro(tmp)
        try:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BackupError("restored database failed integrity_check")
            migrator.check_compatible(conn)
            chain = audit.verify_chain(conn)
            if (chain.head_seq, chain.head_hash) != (manifest["audit_head"]["seq"], manifest["audit_head"]["hash"]) \
                    and chain.ok:
                raise BackupError("audit head does not match the manifest")
            if not chain.ok and not allow_broken_audit:
                raise BackupError("audit hash chain is broken (use allow_broken_audit to override)")
        finally:
            conn.close()

        _assert_not_in_use(target_db)
        previous = None
        previous_head = None
        anchor = target_db.with_suffix('.anchor.json')
        from .security.vault import sync_dir
        from .auth import system_context
        # Prepare the complete replacement before touching the live database.
        stage = connect(str(tmp), isolation_level=None)
        stage.row_factory = sqlite3.Row
        try:
            migrator.migrate(stage)
            stage.execute('PRAGMA secure_delete=ON')
            stage.execute('BEGIN IMMEDIATE')
            stage.execute('DELETE FROM device_identity')
            stage.execute('UPDATE device_peers SET revoked=1')
            stage.execute("DELETE FROM client_challenges")
            stage.execute("UPDATE client_sessions SET revoked_at=COALESCE(revoked_at,'1970-01-01T00:00:00.000000Z')")
            # Restored inbox may depend on another vault. Preserve replay metadata only.
            stage.execute("UPDATE device_inbox SET payload='null', discarded=1")
            carried = 0
            if not target_db.exists():
                # New device / no live database: there is no security state to intersect with, so no credential
                # that exists only in the archive may stay valid. Tokens are credentials, not data: all are revoked
                # (actors and grants are kept so the node is usable again after `reset-owner-token`).
                carried = stage.execute("UPDATE tokens SET revoked_at=? WHERE revoked_at IS NULL", (utc_now(),)).rowcount
            if target_db.exists():
                old = _open_ro(target_db)
                try:
                    previous_head = audit.head(old)
                    carried = _carry_over_security_state(old, stage)
                    # Preserve high-water marks for identities present in both databases.
                    if old.execute("SELECT 1 FROM sqlite_master WHERE name='bundle_versions'").fetchone():
                        columns={r[1] for r in old.execute('PRAGMA table_info(bundle_versions)')}
                        for r in old.execute('SELECT sender,kind,source_id,version,'+('digest' if 'digest' in columns else 'NULL')+' FROM bundle_versions'):
                            if stage.execute('SELECT 1 FROM device_peers WHERE id=?',(r[0],)).fetchone():
                                stage.execute('INSERT INTO bundle_versions(sender,kind,source_id,version,digest) VALUES (?,?,?,?,?) ON CONFLICT(sender,kind,source_id) DO UPDATE SET version=excluded.version,digest=excluded.digest WHERE excluded.version>=bundle_versions.version',tuple(r))
                finally: old.close()
            audit.append(stage, system_context('restore'), 'system.restore', 'database', None,
                         detail={'head_seq':manifest['audit_head']['seq'], 'ok':True, 'count':carried,
                                 'previous_head_seq':previous_head[0] if previous_head else 0,
                                 'previous_head_hash':previous_head[1] if previous_head else audit.GENESIS_HASH})
            stage.execute('COMMIT')
            stage.execute('PRAGMA journal_mode=DELETE')
        finally: stage.close()
        with open(tmp,'rb') as f: os.fsync(f.fileno())
        _crash_point('after_stage')
        check = _open_ro(tmp)
        try:
            new_chain = audit.verify_chain(check)
        finally: check.close()
        if previous_head is not None or target_db.exists():
            import shutil
            previous = target_db.with_name(f"{target_db.name}.pre-restore-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}")
            shutil.copyfile(target_db,previous)
            fileperms.protect_file(previous)
            with open(previous,'rb') as f: os.fsync(f.fileno())
            sync_dir(target_db.parent)
        # Keep a copy of the previous checkpoint. The live anchor is never deleted before the swap and is
        # REPLACED (not removed) afterwards, so there is no window without an anchor.
        saved_anchor = None
        if anchor.exists():
            from .security.vault import atomic_private
            saved_anchor=anchor.with_name(previous.name+'.anchor.json' if previous else anchor.name+'.previous-'+secrets.token_hex(4))
            atomic_private(saved_anchor,anchor.read_bytes())
        intent = {'v': 1, 'tmp': tmp.name, 'size': tmp.stat().st_size, 'sha256': _sha256_file(tmp),
                  'anchor': {'seq': new_chain.head_seq, 'hash': new_chain.head_hash} if (chain.ok and new_chain.ok) else None,
                  'previous': previous.name if previous else None, 'saved_anchor': saved_anchor.name if saved_anchor else None}
        from .security.vault import atomic_private
        atomic_private(_intent_path(target_db), json.dumps(intent, sort_keys=True).encode())
        _crash_point('after_intent')
        _apply_intent(target_db, intent)
        db=Database(target_db)
        db.initialize()
        if chain.ok:
            from .security.anchor import checkpoint
            checkpoint(db)
        return {"manifest": manifest, "previous_db": str(previous) if previous else None}
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def create_backup(db, dest_dir):
    with lease(db.path): return _create_backup(db,dest_dir)

def restore_backup(archive,target_db,*,allow_broken_audit=False):
    with lease(Path(target_db),wait=0): return _restore_backup(archive,target_db,allow_broken_audit=allow_broken_audit)
