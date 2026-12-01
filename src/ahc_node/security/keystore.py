"""Key protection levels for the device vault (0.4.6). Honest by construction.

What exists and what does not:

* ``file``        implemented. Key material in a 0600 file. Protection = filesystem permissions ONLY. Not hardware backed.
* ``passphrase``  implemented. The same keyring wrapped with scrypt + AES-256-GCM. Protection = passphrase strength.
                  Software only: NOT hardware backed. The passphrase comes from AHC_VAULT_PASSPHRASE or
                  AHC_VAULT_PASSPHRASE_FILE (a protected file); the environment is readable by same-user processes.
* OS key stores (Windows DPAPI/Credential Manager, macOS Keychain, Linux Secret Service, Android Keystore,
  iOS/iPadOS Keychain/Secure Enclave, TPM, HSM) are NOT implemented. ``describe()`` says so; selecting one fails closed.

There is never an automatic fallback: a passphrase-protected vault without a passphrase, or a configured passphrase
with an unprotected vault, is an error, not a silent downgrade.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..errors import Conflict

MAGIC = b"AHCKS1"
_N, _R, _P = 2 ** 15, 8, 1
_MAXMEM = 128 * 1024 * 1024
ENV, ENV_FILE = "AHC_VAULT_PASSPHRASE", "AHC_VAULT_PASSPHRASE_FILE"

NOT_IMPLEMENTED = {
    "windows-dpapi": "Windows DPAPI / Credential Manager",
    "macos-keychain": "macOS Keychain",
    "linux-secret-service": "Linux Secret Service",
    "android-keystore": "Android Keystore",
    "ios-keychain": "iOS/iPadOS Keychain / Secure Enclave",
    "tpm": "TPM-sealed key",
    "hsm": "hardware security module",
}


def is_wrapped(blob: bytes) -> bool:
    return blob.startswith(MAGIC)


def _derive(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=_MAXMEM, dklen=32)


def wrap(data: bytes, passphrase: str) -> bytes:
    if not isinstance(passphrase, str) or len(passphrase) < 12:
        raise Conflict("vault passphrase must be at least 12 characters")
    salt, nonce = os.urandom(16), os.urandom(12)
    header = json.dumps({"n": _N, "r": _R, "p": _P, "salt": salt.hex()}, sort_keys=True).encode()
    ct = AESGCM(_derive(passphrase, salt, _N, _R, _P)).encrypt(nonce, data, MAGIC + header)
    return MAGIC + len(header).to_bytes(2, "big") + header + nonce + ct


def unwrap(blob: bytes, passphrase: str) -> bytes:
    try:
        hl = int.from_bytes(blob[6:8], "big")
        header = blob[8:8 + hl]
        meta = json.loads(header)
        n, r, p = meta["n"], meta["r"], meta["p"]
        if (n, r, p) != (_N, _R, _P):  # no attacker-chosen cost parameters
            raise ValueError
        nonce, ct = blob[8 + hl:20 + hl], blob[20 + hl:]
        return AESGCM(_derive(passphrase, bytes.fromhex(meta["salt"]), n, r, p)).decrypt(nonce, ct, MAGIC + header)
    except Exception:
        raise Conflict("vault passphrase invalid or vault file damaged") from None


def passphrase_from_environment() -> str | None:
    path = os.environ.get(ENV_FILE)
    if path:
        p = Path(path)
        try:
            st = p.stat()
            if not stat.S_ISREG(st.st_mode) or (os.name != "nt" and (st.st_mode & 0o077 or st.st_uid != os.getuid())):
                raise ValueError
            return p.read_text(encoding="utf-8").rstrip("\r\n")
        except Exception:
            raise Conflict("vault passphrase file is missing or not private") from None
    return os.environ.get(ENV) or None


def describe(vault_path: Path | None = None) -> list[dict]:
    """Truthful status of every protection level; never claims hardware backing."""
    state = "absent"
    if vault_path is not None and Path(vault_path).exists():
        try:
            state = "passphrase" if is_wrapped(Path(vault_path).read_bytes()[:6]) else "file"
        except OSError:
            state = "unreadable"
    rows = [
        {"name": "file", "implemented": True, "hardware_backed": False, "protection": "filesystem permissions only", "active": state == "file"},
        {"name": "passphrase", "implemented": True, "hardware_backed": False, "protection": "scrypt + AES-256-GCM, software only", "active": state == "passphrase"},
    ]
    rows += [{"name": k, "implemented": False, "hardware_backed": None, "protection": f"{v}: not implemented", "active": False} for k, v in NOT_IMPLEMENTED.items()]
    return rows
