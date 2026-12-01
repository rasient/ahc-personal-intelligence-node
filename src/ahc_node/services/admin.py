"""Actors, tokens and grants. Only HUMAN actors holding admin:manage may use this; nobody can
modify their own grants; granters can't hand out more than they hold; AI actors can never be given
the AI-forbidden permissions (requirements 10-12)."""
from __future__ import annotations

from typing import Any

from .. import audit, validation as v
from ..auth import ActorContext
from ..errors import Forbidden, NotFound, ValidationFailed
from ..security import permissions as perm
from ..security.tokens import generate_token, hash_token
from ..util import new_id, utc_now, token_expiry
from .base import BaseService


def _require_admin(conn, ctx: ActorContext) -> None:
    if ctx.actor_type != "HUMAN":
        raise Forbidden(reason="human_required")
    perm.clearance(conn, ctx, "admin", "manage")


def _actor(conn, actor_id: str):
    row = conn.execute("SELECT * FROM actors WHERE id = ?", (actor_id,)).fetchone()
    if row is None or row["actor_type"] == "SYSTEM":
        raise NotFound()
    return row


def _issue_token(conn, actor_id: str) -> str:
    token = generate_token()
    conn.execute("INSERT INTO tokens (token_hash, actor_id, created_at, expires_at) VALUES (?,?,?,?)",
                 (hash_token(token), actor_id, utc_now(), token_expiry(_actor(conn, actor_id)["actor_type"])))
    return token


class AdminService(BaseService):
    def whoami(self, ctx: ActorContext) -> dict[str, Any]:
        with self.db.read() as conn:
            grants = conn.execute(
                "SELECT resource, action, max_sensitivity FROM grants WHERE actor_id = ? ORDER BY resource, action",
                (ctx.actor_id,)).fetchall()
        return {"actor_id": ctx.actor_id, "actor_type": ctx.actor_type, "name": ctx.name,
                "grants": [dict(g) for g in grants]}

    def create_actor(self, ctx: ActorContext, *, name: Any, actor_type: Any) -> dict[str, Any]:
        name = v.clean_title(name, "name")
        if actor_type not in ("HUMAN", "AI"):
            raise ValidationFailed("actor_type must be HUMAN or AI")
        with self._guard(ctx, "admin.create_actor", "actor"):
            with self.db.write() as conn:
                _require_admin(conn, ctx)
                aid, now = new_id(), utc_now()
                conn.execute("INSERT INTO actors (id, actor_type, name, status, created_at, created_by) "
                             "VALUES (?,?,?,'ACTIVE',?,?)", (aid, actor_type, name, now, ctx.actor_id))
                token = _issue_token(conn, aid)  # shown once; only its hash is stored
                audit.append(conn, ctx, "admin.create_actor", "actor", aid,
                             detail={"target_actor": aid, "actor_type": actor_type})
        return {"actor": {"id": aid, "name": name, "actor_type": actor_type, "status": "ACTIVE"},
                "token": token, "note": "Store this token now; it cannot be shown again. The actor has NO permissions yet."}

    def list_actors(self, ctx: ActorContext) -> list[dict[str, Any]]:
        with self._guard(ctx, "admin.list_actors", "actor"):
            with self.db.read() as conn:
                _require_admin(conn, ctx)
                rows = conn.execute("SELECT id, name, actor_type, status, created_at FROM actors "
                                    "WHERE actor_type <> 'SYSTEM' ORDER BY created_at").fetchall()
                out = []
                for r in rows:
                    d = dict(r)
                    d["grants"] = [dict(g) for g in conn.execute(
                        "SELECT resource, action, max_sensitivity FROM grants WHERE actor_id = ? "
                        "ORDER BY resource, action", (r["id"],))]
                    out.append(d)
                return out

    def set_grant(self, ctx: ActorContext, actor_id: str, resource: Any, action: Any, max_sensitivity: Any) -> dict[str, Any]:
        max_sensitivity = v.clean_sensitivity(max_sensitivity)
        if not isinstance(resource, str) or not isinstance(action, str) or not perm.is_valid_pair(resource, action):
            raise ValidationFailed("unknown resource/action")
        with self._guard(ctx, "admin.grant", "actor", actor_id):
            with self.db.write() as conn:
                _require_admin(conn, ctx)
                if actor_id == ctx.actor_id:
                    raise Forbidden(reason="self_modification")
                target = _actor(conn, actor_id)
                if target["actor_type"] == "AI" and (resource, action) in perm.AI_FORBIDDEN:
                    raise Forbidden(reason="ai_forbidden")
                if perm.clearance(conn, ctx, resource, action) < max_sensitivity:
                    raise Forbidden(reason="cannot_grant_more_than_held")
                conn.execute(
                    "INSERT INTO grants (actor_id, resource, action, max_sensitivity, granted_by, granted_at) "
                    "VALUES (?,?,?,?,?,?) ON CONFLICT (actor_id, resource, action) DO UPDATE SET "
                    "max_sensitivity=excluded.max_sensitivity, granted_by=excluded.granted_by, granted_at=excluded.granted_at",
                    (actor_id, resource, action, max_sensitivity, ctx.actor_id, utc_now()))
                audit.append(conn, ctx, "admin.grant", "actor", actor_id, detail={
                    "target_actor": actor_id, "resource": resource, "action": action,
                    "max_sensitivity": max_sensitivity})
        return {"actor_id": actor_id, "resource": resource, "action": action, "max_sensitivity": max_sensitivity}

    def revoke_grant(self, ctx: ActorContext, actor_id: str, resource: Any, action: Any) -> dict[str, Any]:
        with self._guard(ctx, "admin.revoke_grant", "actor", actor_id):
            with self.db.write() as conn:
                _require_admin(conn, ctx)
                if actor_id == ctx.actor_id:
                    raise Forbidden(reason="self_modification")
                _actor(conn, actor_id)
                cur = conn.execute("DELETE FROM grants WHERE actor_id=? AND resource=? AND action=?",
                                   (actor_id, resource, action))
                if cur.rowcount != 1:
                    raise NotFound()
                audit.append(conn, ctx, "admin.revoke_grant", "actor", actor_id, detail={
                    "target_actor": actor_id, "resource": resource, "action": action})
        return {"revoked": True}

    def disable_actor(self, ctx: ActorContext, actor_id: str) -> dict[str, Any]:
        with self._guard(ctx, "admin.disable_actor", "actor", actor_id):
            with self.db.write() as conn:
                _require_admin(conn, ctx)
                if actor_id == ctx.actor_id:
                    raise Forbidden(reason="self_modification")
                _actor(conn, actor_id)
                now = utc_now()
                conn.execute("UPDATE actors SET status='DISABLED' WHERE id=?", (actor_id,))
                conn.execute("UPDATE tokens SET revoked_at=? WHERE actor_id=? AND revoked_at IS NULL", (now, actor_id))
                audit.append(conn, ctx, "admin.disable_actor", "actor", actor_id, detail={"target_actor": actor_id})
        return {"disabled": True}

    def rotate_token(self, ctx: ActorContext, actor_id: str) -> dict[str, Any]:
        """Replace all tokens of an actor. Allowed for oneself (rotation changes no permissions)."""
        with self._guard(ctx, "admin.rotate_token", "actor", actor_id):
            with self.db.write() as conn:
                _require_admin(conn, ctx)
                target = _actor(conn, actor_id)
                if target["status"] != "ACTIVE":
                    raise ValidationFailed("actor is disabled")
                conn.execute("UPDATE tokens SET revoked_at=? WHERE actor_id=? AND revoked_at IS NULL",
                             (utc_now(), actor_id))
                if actor_id == "owner":
                    conn.execute("UPDATE client_sessions SET revoked_at=? WHERE revoked_at IS NULL",(utc_now(),))
                token = _issue_token(conn, actor_id)
                audit.append(conn, ctx, "admin.rotate_token", "actor", actor_id, detail={"target_actor": actor_id})
        return {"actor_id": actor_id, "token": token}

    def revoke_tokens(self, ctx, actor_id):
        with self._guard(ctx, "admin.revoke_tokens", "actor", actor_id):
            with self.db.write() as conn:
                _require_admin(conn, ctx)
                _actor(conn, actor_id)
                conn.execute("UPDATE tokens SET revoked_at=? WHERE actor_id=? AND revoked_at IS NULL", (utc_now(), actor_id))
                if actor_id == "owner":
                    conn.execute("UPDATE client_sessions SET revoked_at=? WHERE revoked_at IS NULL",(utc_now(),))
                audit.append(conn, ctx, "admin.revoke_tokens", "actor", actor_id)
        return {"revoked": True}
