"""Local file hardening; not isolation from the same OS principal."""
import os, stat, pathlib, tempfile
from .common import GovernanceViolation

def read_private(path, limit=65536):
    p = pathlib.Path(path)
    if p.is_symlink(): raise GovernanceViolation('symlink denied')
    fd = os.open(p, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(fd, 'rb') as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1: raise GovernanceViolation('unsafe private file')
        if os.name == 'posix' and (st.st_uid != os.getuid() or st.st_mode & 0o077): raise GovernanceViolation('unsafe private file permissions')
        data = f.read(limit+1)
        if len(data)>limit: raise GovernanceViolation('private file too large')
        return data

def write_private(path, data):
    p = pathlib.Path(path); p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
