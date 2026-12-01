"""Cooperative cross-process maintenance lock; never unlink the lock file."""
import os, threading, time
from contextlib import contextmanager
from ..errors import Conflict
_local=threading.local()
@contextmanager
def lease(path, wait=10):
    path=path.resolve().with_suffix('.maintenance.lock')
    held=getattr(_local,'held',set())
    if path in held:
        yield
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(path,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        deadline=time.monotonic()+wait
        while True:
          try:
            from ..platform_adapter import adapter
            adapter().try_lock(fd)
            break
          except OSError:
            if time.monotonic()>=deadline: raise Conflict('database maintenance or another operation in progress') from None
            time.sleep(.025)
        _local.held=held|{path}
        try: yield
        finally: _local.held=held
    finally: os.close(fd)
