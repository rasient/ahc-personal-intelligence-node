"""Local keyring. Retain old keys for offline backups and interrupted rotation."""
import os, stat, json, base64, hashlib, tempfile
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from ..errors import Conflict
from . import fileperms, keystore

def sync_dir(path):
    if os.name != 'nt':
        fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)

def atomic_private(path,data):
    fd,name=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        if not fileperms.protect_file(name).ok: raise Conflict('cannot protect vault')
        os.replace(name,path); sync_dir(path.parent)
    finally:
        if os.path.exists(name): os.unlink(name)

class Vault:
    """Keyring of 32-byte AES keys. Plain (0600 file) or passphrase-wrapped (security/keystore.py); never silently downgraded."""
    def __init__(self,path,create=False,passphrase=None):
        self.path=path
        self.passphrase=passphrase if passphrase is not None else keystore.passphrase_from_environment()
        if not path.exists() and not path.is_symlink() and create:
            self.keys=[os.urandom(32)]; self.save()
        try:
            fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)|getattr(os,'O_BINARY',0))
            with os.fdopen(fd,'rb') as f:
                s=os.fstat(f.fileno())
                if path.is_symlink() or not stat.S_ISREG(s.st_mode) or s.st_nlink!=1: raise ValueError()
                if os.name!='nt' and (s.st_uid!=os.getuid() or s.st_mode&0o077): raise ValueError()
                if os.name=='nt' and fileperms.check_private(path): raise ValueError()
                data=f.read(65537)
        except Exception: raise Conflict('device vault unavailable or unsafe') from None
        self.wrapped=keystore.is_wrapped(data)
        if self.wrapped:
            if not self.passphrase: raise Conflict('device vault is passphrase-protected; no passphrase provided')
            data=keystore.unwrap(data,self.passphrase)
        elif self.passphrase:
            raise Conflict('a vault passphrase is configured but the vault is not protected; run vault-protect (no silent downgrade)')
        try:
            if len(data)==32: self.keys=[data]
            else: self.keys=[base64.b64decode(k,validate=True) for k in json.loads(data)['keys']]
            if not self.keys or len(self.keys)>128 or any(len(k)!=32 for k in self.keys): raise ValueError()
        except Exception: raise Conflict('device vault unavailable or unsafe') from None
    def save(self):
        data=json.dumps({'keys':[base64.b64encode(k).decode() for k in self.keys]}).encode()
        if self.passphrase: data=keystore.wrap(data,self.passphrase)
        atomic_private(self.path,data)
    def protect(self,passphrase):
        """Wrap an unprotected vault. Explicit, one-way unless unprotect() is called deliberately."""
        if self.wrapped: raise Conflict('vault is already passphrase-protected')
        self.passphrase=passphrase; self.wrapped=True; self.save()
    def rotate(self):
        if len(self.keys)>=128: raise Conflict('vault keyring limit reached')
        self.keys.insert(0,os.urandom(32)); self.save()
    def encrypt(self,nonce,data,aad): return AESGCM(self.keys[0]).encrypt(nonce,data,aad)
    def decrypt(self,nonce,data,aad):
        for key in self.keys:
            try: return AESGCM(key).decrypt(nonce,data,aad)
            except Exception: pass
        raise Conflict('vault authentication failed')
