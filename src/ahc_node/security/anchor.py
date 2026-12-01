"""Local checkpoint, not an independent trust anchor. Detects rollback past checkpoint."""
import json
import os
import tempfile
from .. import audit
from ..errors import ConfigError
from .fileperms import write_private_file


def checkpoint(db, force=True):
    with db.write(checkpoint_after=False) as conn:
        checkpoint_connection(db, conn, force)


def checkpoint_connection(db, conn, force=False):
    path = db.path.with_suffix('.anchor.json')
    # Avoid scanning the entire chain on every ordinary write.
    seq, _ = audit.head(conn)
    if not force and path.exists():
        try:
            old = json.loads(path.read_text(encoding='utf-8'))
            if type(old['seq']) is not int or old['seq'] < 0 or old['seq'] > seq:
                raise ValueError('invalid checkpoint sequence')
            row = conn.execute('SELECT hash FROM audit_log WHERE seq=?', (old['seq'],)).fetchone()
            if old['hash'] != (audit.GENESIS_HASH if old['seq'] == 0 else row['hash'] if row else None):
                raise ValueError('checkpoint mismatch')
            if seq - old['seq'] < 100:
                return
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise ConfigError('Audit checkpoint verification failed') from exc
    result = audit.verify_chain(conn)
    if not result.ok:
        raise ConfigError('Audit chain verification failed')
    previous = None
    if path.exists():
        try:
            previous = json.loads(path.read_text(encoding='utf-8'))
            seq = previous['seq']
            row = conn.execute('SELECT hash FROM audit_log WHERE seq=?', (seq,)).fetchone()
            if seq == 0:
                valid = previous['hash'] == audit.GENESIS_HASH
            else:
                valid = row is not None and row['hash'] == previous['hash']
            if not valid:
                raise ValueError('checkpoint mismatch')
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise ConfigError('Audit checkpoint verification failed') from exc
    if force or previous is None or result.head_seq - previous['seq'] >= 100:
        from .vault import atomic_private
        atomic_private(path, json.dumps({'seq':result.head_seq,'hash':result.head_hash}).encode())
