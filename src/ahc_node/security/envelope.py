"""Authenticated passphrase encryption for portable exports; not database encryption."""
import os
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
MAGIC=b'AHCENC1\x00'
MAX=32*1024*1024

def _key(password,salt):
    if not isinstance(password,str) or not 12<=len(password)<=1024: raise ValueError('passphrase length must be 12–1024 characters')
    return Scrypt(salt=salt,length=32,n=2**17,r=8,p=1).derive(password.encode('utf-8'))

def encrypt(data,password):
    if len(data)>MAX: raise ValueError('document too large')
    salt=os.urandom(16); nonce=os.urandom(12); header=MAGIC+salt+nonce
    return header+AESGCM(_key(password,salt)).encrypt(nonce,data,header)

def decrypt(blob,password):
    if not blob.startswith(MAGIC) or not 52<=len(blob)<=MAX+52: raise ValueError('invalid encrypted document')
    header=blob[:36]
    try: return AESGCM(_key(password,header[8:24])).decrypt(header[24:36],blob[36:],header)
    except InvalidTag: raise ValueError('authentication failed') from None
