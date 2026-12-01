"""Bearer tokens: 256-bit random from the OS CSPRNG. Only the SHA-256 hash is stored in the database.

SHA-256 (not a slow KDF) is appropriate here because the secret has full entropy; there is nothing
to brute-force. Tokens are never written to the repository or logs; the owner token goes to a
private file in the data directory (see fileperms.write_private_file).
"""
from __future__ import annotations

import hashlib
import secrets

TOKEN_PREFIX = "ahc_"


def generate_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
