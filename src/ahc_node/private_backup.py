"""Authenticated portable backup wrapper; live SQLite remains plaintext.
Private temporary files may leave filesystem remnants. No silent format fallback.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from .backup import create_backup, verify_backup, restore_backup
from .security.envelope import encrypt, decrypt, MAX
from .security import fileperms
from .security.vault import atomic_private
from .errors import BackupError


def _read(path, limit):
    with Path(path).open('rb') as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise BackupError('Encrypted backup size limit exceeded')
    return data


def create_private_backup(db, dest, password):
    dest = Path(dest)
    if not fileperms.protect_dir(dest).ok:
        raise BackupError('Cannot protect backup directory')
    with TemporaryDirectory(dir=dest) as tmp:
        archive, manifest = create_backup(db, Path(tmp))
        try:
            blob = encrypt(_read(archive, MAX), password)
        except ValueError as exc:
            raise BackupError('Backup encryption failed') from exc
        final = dest / (archive.name + '.ahcenc')
        if final.exists():
            raise BackupError('Backup destination already exists')
        atomic_private(final, blob)
        return final, manifest


def open_private_backup(archive, password, *, target=None):
    try:
        plain = decrypt(_read(archive, MAX + 52), password)
    except ValueError as exc:
        raise BackupError('Encrypted backup authentication failed') from exc
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        if not fileperms.protect_dir(directory).ok:
            raise BackupError('Cannot protect temporary directory')
        path = directory / 'snapshot.ahcbak'
        atomic_private(path, plain)
        if target is None:
            return verify_backup(path)
        return restore_backup(path, target)
