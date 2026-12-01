"""Central SQLite connection policy. Encrypted live storage is deliberately unavailable."""
import os
import sqlite3
from .errors import ConfigError


def require_supported_storage():
    if os.environ.get('AHC_STORAGE_MODE', 'sqlite') != 'sqlite':
        raise ConfigError('Requested storage mode unavailable; refusing plaintext fallback')


def connect(*args, **kwargs):
    require_supported_storage()
    return sqlite3.connect(*args, **kwargs)
