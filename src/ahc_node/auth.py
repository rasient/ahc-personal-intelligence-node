from __future__ import annotations

import uuid
from dataclasses import dataclass

from .db import Database
from .errors import AuthenticationFailed
from .security.tokens import hash_token
from .util import utc_now


@dataclass(frozen=True)
class ActorContext:
    actor_id: str | None
    actor_type: str  # HUMAN | AI | SYSTEM | UNKNOWN
    name: str
    session_id: str


def system_context(label: str = "local") -> ActorContext:
    return ActorContext("system", "SYSTEM", "system", f"{label}-{uuid.uuid4().hex[:12]}")


def anonymous_context(session_id: str) -> ActorContext:
    return ActorContext(None, "UNKNOWN", "anonymous", session_id)


def authenticate(db: Database, token: str | None, session_id: str) -> ActorContext:
    if not token or len(token) > 256:
        raise AuthenticationFailed()
    with db.read() as conn:
        row = conn.execute(
            "SELECT a.id, a.actor_type, a.name FROM tokens t JOIN actors a ON a.id = t.actor_id "
            "WHERE t.token_hash = ? AND t.revoked_at IS NULL AND a.status = 'ACTIVE' "
            "AND t.expires_at > ? AND a.actor_type IN ('HUMAN','AI')",
            (hash_token(token), utc_now()),
        ).fetchone()
    if row is None:
        raise AuthenticationFailed()
    return ActorContext(row["id"], row["actor_type"], row["name"], session_id)
