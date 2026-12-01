"""Local platform adapters and a read-only, versioned capability contract."""
import os
import platform
import sqlite3
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from . import __version__

@dataclass(frozen=True)
class PlatformAdapter:
    family: str
    lock_backend: str

    def data_dir(self, env, home):
        if env.get('AHC_DATA_DIR'):
            return Path(env['AHC_DATA_DIR']).expanduser()
        if self.family == 'windows':
            return Path(env.get('LOCALAPPDATA') or home / 'AppData' / 'Local') / 'AHC'
        if self.family == 'macos':
            return home / 'Library' / 'Application Support' / 'AHC'
        return Path(env.get('XDG_DATA_HOME') or home / '.local' / 'share') / 'ahc'

    def try_lock(self, fd):
        if self.lock_backend == 'msvcrt':
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        elif self.lock_backend == 'flock':
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            raise RuntimeError('unsupported lock platform')


def adapter(system=None, os_name=None):
    system = sys.platform if system is None else system
    os_name = os.name if os_name is None else os_name
    family = ('windows' if os_name == 'nt' else 'android' if system == 'android' or (system.startswith('linux') and hasattr(sys, 'getandroidapilevel')) else 'macos' if system == 'darwin' else 'linux' if system.startswith('linux') else 'other')
    return PlatformAdapter(family, 'msvcrt' if os_name == 'nt' else 'flock' if os_name == 'posix' else 'unsupported')


def architecture(machine):
    m = machine.lower()
    if m in ('amd64','x86_64','x64'): return 'x86_64'
    if m in ('aarch64','arm64'): return 'arm64'
    if m in ('i386','i486','i586','i686','x86'): return 'x86'
    if m.startswith('arm'): return 'arm'
    return 'other'


def capabilities():
    a = adapter()
    with sqlite3.connect(':memory:') as c:
        try:
            c.execute('CREATE VIRTUAL TABLE probe USING fts5(text)')
            fts = True
        except sqlite3.Error:
            fts = False
    return {'protocol': {'major': 1, 'minor': 0, 'transport': 'local-http-json', 'schema': None, 'contract': 'docs/API.md', 'auth': 'bearer'},
            'node_version': __version__, 'runtime': {'family': a.family, 'architecture': architecture(platform.machine()), 'pointer_bits': struct.calcsize('P')*8, 'lock_backend': a.lock_backend, 'fts5': fts, 'logical_cpus': os.cpu_count(), 'gpu': 'not_probed'},
            'interfaces': {'web': 'implemented', 'native_mobile': 'planned', 'wearables': 'planned', 'xr': 'planned', 'robotics': 'planned', 'iot': 'planned'},
            'policy': {'admin_remote': False, 'sync_default_enabled': False, 'external_ai_default_enabled': False, 'capabilities_grant_permissions': False}}
