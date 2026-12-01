from __future__ import annotations

from . import audit
from .auth import system_context
from .db import Database
from .security import permissions as perm
from .security.tokens import generate_token, hash_token
from .util import utc_now, token_expiry

OWNER_ID = "owner"


def ensure_owner(db: Database) -> str | None:
    """Create the initial HUMAN owner with every permission. Returns the token (shown once) or
    None if the owner already exists."""
    with db.write() as conn:
        if conn.execute("SELECT 1 FROM actors WHERE id = ?", (OWNER_ID,)).fetchone():
            return None
        now = utc_now()
        conn.execute("INSERT INTO actors (id, actor_type, name, status, created_at, created_by) "
                     "VALUES (?, 'HUMAN', 'owner', 'ACTIVE', ?, 'system')", (OWNER_ID, now))
        for resource, actions in perm.RESOURCE_ACTIONS.items():
            for action in sorted(actions):
                conn.execute("INSERT INTO grants (actor_id, resource, action, max_sensitivity, granted_by, granted_at) "
                             "VALUES (?,?,?,3,'system',?)", (OWNER_ID, resource, action, now))
        token = generate_token()
        conn.execute("INSERT INTO tokens (token_hash, actor_id, created_at, expires_at) VALUES (?,?,?,?)",
                     (hash_token(token), OWNER_ID, now, token_expiry("HUMAN")))
        audit.append(conn, system_context("init"), "system.init", "actor", OWNER_ID,
                     detail={"target_actor": OWNER_ID, "actor_type": "HUMAN"})
    return token


def reset_owner_token(db: Database) -> str:
    """Local-only recovery path (needs filesystem access to the data directory)."""
    with db.write() as conn:
        now = utc_now()
        conn.execute("UPDATE tokens SET revoked_at=? WHERE actor_id=? AND revoked_at IS NULL", (now, OWNER_ID))
        conn.execute("UPDATE client_sessions SET revoked_at=? WHERE revoked_at IS NULL", (now,))
        token = generate_token()
        conn.execute("INSERT INTO tokens (token_hash, actor_id, created_at, expires_at) VALUES (?,?,?,?)",
                     (hash_token(token), OWNER_ID, now, token_expiry("HUMAN")))
        audit.append(conn, system_context("reset"), "system.reset_owner_token", "actor", OWNER_ID,
                     detail={"target_actor": OWNER_ID})
    return token
