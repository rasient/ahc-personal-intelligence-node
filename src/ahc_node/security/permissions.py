"""Default-deny permission model.

A grant is (actor, resource, action, max_sensitivity). No row -> denied. `max_sensitivity` is the
highest data sensitivity (0..3) the actor may touch with that action. Some (resource, action)
pairs can never be held by an AI actor, whatever the database says.
"""
from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from ..errors import Forbidden

if TYPE_CHECKING:  # pragma: no cover
    from ..auth import ActorContext

RESOURCE_ACTIONS: dict[str, frozenset[str]] = {
    "memory": frozenset({"read", "write", "delete", "confirm"}),
    "decision": frozenset({"read", "write", "approve"}),
    "task": frozenset({"read", "write", "confirm"}),
    "audit": frozenset({"read"}),
    "export": frozenset({"read"}),
    "backup": frozenset({"create"}),
    "admin": frozenset({"manage"}),
}

# Requirement 11: an AI can never manage permissions, confirm memory as a human, or take backups.
AI_FORBIDDEN: frozenset[tuple[str, str]] = frozenset(
    {("admin", "manage"), ("memory", "confirm"), ("backup", "create"), ("task", "confirm")}
)


def is_valid_pair(resource: str, action: str) -> bool:
    return action in RESOURCE_ACTIONS.get(resource, frozenset())


def clearance(conn: sqlite3.Connection, ctx: "ActorContext", resource: str, action: str) -> int:
    """Return the actor's max sensitivity for (resource, action) or raise Forbidden."""
    if not is_valid_pair(resource, action):
        raise Forbidden(reason="unknown_permission")
    if ctx.actor_type not in ("HUMAN", "AI") or ctx.actor_id is None:
        raise Forbidden(reason="actor_type")
    if ctx.actor_type == "AI" and (resource, action) in AI_FORBIDDEN:
        raise Forbidden(reason="ai_forbidden")
    row = conn.execute(
        "SELECT g.max_sensitivity, a.actor_type FROM grants g JOIN actors a ON a.id = g.actor_id "
        "WHERE g.actor_id = ? AND g.resource = ? AND g.action = ? AND a.status = 'ACTIVE'",
        (ctx.actor_id, resource, action),
    ).fetchone()
    if row is None:
        raise Forbidden(reason="no_grant")
    if row["actor_type"] != ctx.actor_type:
        raise Forbidden(reason="actor_type")
    return int(row["max_sensitivity"])


def clearance_or_none(conn: sqlite3.Connection, ctx: "ActorContext", resource: str, action: str) -> int | None:
    try:
        return clearance(conn, ctx, resource, action)
    except Forbidden:
        return None
