"""Decision Registry: explicit state machine, server-side governance classification, history."""
from __future__ import annotations

from typing import Any

from .. import audit, validation as v
from ..auth import ActorContext
from ..errors import Conflict, Forbidden, GovernanceViolation, InvalidTransition, NotFound, ValidationFailed
from ..security import governance as gov
from ..security import permissions as perm
from ..util import new_id, utc_now
from .base import BaseService

PROPOSED, APPROVED, REJECTED, WITHDRAWN, REVOKED = "PROPOSED", "APPROVED", "REJECTED", "WITHDRAWN", "REVOKED"
STATUSES = (PROPOSED, APPROVED, REJECTED, WITHDRAWN, REVOKED)

# Requirements 8 and 9: the ONLY legal transitions. Closed states have no way out; to "reopen" a
# closed decision a new one must be proposed.
TRANSITIONS: dict[str, frozenset[str]] = {
    PROPOSED: frozenset({APPROVED, REJECTED, WITHDRAWN}),
    APPROVED: frozenset({REVOKED}),
    REJECTED: frozenset(),
    WITHDRAWN: frozenset(),
    REVOKED: frozenset(),
}
_EDITABLE = ("title", "rationale", "category", "sensitivity")


def _to_dict(r) -> dict[str, Any]:
    return {**{k: r[k] for k in (
        "id", "title", "rationale", "category", "sensitivity", "decision_class", "status", "version",
        "created_by", "created_at", "updated_by", "updated_at", "decided_by", "decided_at", "decision_note")}, "governance_level": gov.level(r["decision_class"], r["category"]), "constitutional": r["decision_class"] == gov.CONSTITUTIONAL}


def _insert_version(conn, row, change: str, note: str | None, ctx: ActorContext) -> None:
    conn.execute(
        "INSERT INTO decision_versions (decision_id, version, title, rationale, category, sensitivity, "
        "decision_class, status, change_type, note, actor_id, actor_type, session_id, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (row["id"], row["version"], row["title"], row["rationale"], row["category"], row["sensitivity"],
         row["decision_class"], row["status"], change, note, ctx.actor_id, ctx.actor_type,
         ctx.session_id, row["updated_at"]),
    )


def _visible_row(conn, decision_id: str, max_s: int):
    row = conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
    if row is None:
        raise NotFound()
    if row["sensitivity"] > max_s:
        raise Forbidden(reason="insufficient_clearance", masked=True)
    return row


def _clean_class(value: Any) -> str | None:
    if value is None:
        return None
    if value not in gov.CLASSES:
        raise ValidationFailed("unknown decision class")
    return value


def authorize_transition(ctx: ActorContext, decision_class: str, target: str, is_creator: bool) -> None:
    """Who may move a decision into `target`. Human-only for anything not AUTONOMOUS_ALLOWED."""
    if target == WITHDRAWN:
        if ctx.actor_type == "HUMAN" or is_creator:
            return
        raise Forbidden(reason="not_creator")
    if decision_class == gov.AUTONOMOUS_ALLOWED:
        return
    if ctx.actor_type != "HUMAN":
        raise GovernanceViolation(reason="human_required")


class DecisionService(BaseService):
    def create(self, ctx: ActorContext, *, title: Any, rationale: Any, category: Any,
               sensitivity: Any = v.DEFAULT_SENSITIVITY, requested_class: Any = None) -> dict[str, Any]:
        title = v.clean_title(title)
        rationale = v.clean_content(rationale, "rationale", allow_empty=False)
        category = v.clean_category(category)
        sensitivity = v.clean_sensitivity(sensitivity)
        requested = _clean_class(requested_class)
        with self._guard(ctx, "decision.create", "decision"):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "decision", "write")
                if sensitivity > max_s:
                    raise Forbidden(reason="sensitivity_above_clearance")
                cls = gov.effective_class(category, requested, None, f"{title} {rationale}")
                reclassified = requested is not None and gov.CLASS_ORDER[requested] < gov.CLASS_ORDER[cls]
                did, now = new_id(), utc_now()
                conn.execute(
                    "INSERT INTO decisions (id, title, rationale, category, sensitivity, decision_class, status, "
                    "version, created_by, created_at, updated_by, updated_at) VALUES (?,?,?,?,?,?,?,1,?,?,?,?)",
                    (did, title, rationale, category, sensitivity, cls, PROPOSED,
                     ctx.actor_id, now, ctx.actor_id, now),
                )
                row = conn.execute("SELECT * FROM decisions WHERE id = ?", (did,)).fetchone()
                _insert_version(conn, row, "CREATE", None, ctx)
                audit.append(conn, ctx, "decision.create", "decision", did, detail={
                    "version": 1, "status": PROPOSED, "decision_class": cls, "reclassified": reclassified})
                return _to_dict(row)

    def get(self, ctx: ActorContext, decision_id: str) -> dict[str, Any]:
        with self._guard(ctx, "decision.read", "decision", decision_id):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "decision", "read")
                return _to_dict(_visible_row(conn, decision_id, max_s))

    def list(self, ctx: ActorContext, *, status: Any = None, limit: Any = None, after_seq: int = 0) -> dict[str, Any]:
        limit = v.clean_limit(limit)
        if status is not None and status not in STATUSES:
            raise ValidationFailed("unknown status")
        with self._guard(ctx, "decision.list", "decision"):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "decision", "read")
                sql, args = "SELECT *, seq AS _seq FROM decisions WHERE sensitivity <= ? AND seq > ?", [max_s, int(after_seq)]
                if status is not None:
                    sql += " AND status = ?"
                    args.append(status)
                sql += " ORDER BY seq LIMIT ?"
                args.append(limit + 1)
                rows = conn.execute(sql, args).fetchall()
        more = len(rows) > limit
        rows = rows[:limit]
        return {"items": [_to_dict(r) for r in rows], "next_cursor": rows[-1]["_seq"] if more else None}

    def versions(self, ctx: ActorContext, decision_id: str) -> list[dict[str, Any]]:
        with self._guard(ctx, "decision.versions", "decision", decision_id):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "decision", "read")
                _visible_row(conn, decision_id, max_s)
                rows = conn.execute(
                    "SELECT * FROM decision_versions WHERE decision_id = ? AND sensitivity <= ? ORDER BY version",
                    (decision_id, max_s)).fetchall()
        return [{k: r[k] for k in r.keys()} for r in rows]

    def update(self, ctx: ActorContext, decision_id: str, *, expected_version: Any,
               requested_class: Any = None, **changes: Any) -> dict[str, Any]:
        expected_version = v.clean_version(expected_version)
        requested = _clean_class(requested_class)
        if set(changes) - set(_EDITABLE):
            raise ValidationFailed("unknown or read-only field")
        cleaners = {"title": v.clean_title,
                    "rationale": lambda x: v.clean_content(x, "rationale", allow_empty=False),
                    "category": v.clean_category, "sensitivity": v.clean_sensitivity}
        cleaned = {k: cleaners[k](val) for k, val in changes.items()}
        if not cleaned and requested is None:
            raise ValidationFailed("no changes supplied")
        with self._guard(ctx, "decision.update", "decision", decision_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "decision", "write")
                row = _visible_row(conn, decision_id, max_s)
                if row["version"] != expected_version:
                    raise Conflict(current_version=row["version"])
                if row["status"] != PROPOSED:
                    raise InvalidTransition("Only PROPOSED decisions can be edited.", reason="not_editable")
                if ctx.actor_type != "HUMAN" and row["created_by"] != ctx.actor_id:
                    raise Forbidden(reason="not_creator")
                new = {k: row[k] for k in _EDITABLE}
                new.update(cleaned)
                if new["sensitivity"] > max_s:
                    raise Forbidden(reason="sensitivity_above_clearance")
                if ctx.actor_type == "AI" and new["sensitivity"] < row["sensitivity"]:
                    raise Forbidden(reason="ai_cannot_lower_sensitivity")
                # Requirement 4: class can only go up. Never down, whoever asks.
                cls = gov.effective_class(new["category"], requested, row["decision_class"],
                                          f"{new['title']} {new['rationale']}")
                now = utc_now()
                cur = conn.execute(
                    "UPDATE decisions SET title=?, rationale=?, category=?, sensitivity=?, decision_class=?, "
                    "version=version+1, updated_by=?, updated_at=? WHERE id=? AND version=? AND status='PROPOSED'",
                    (new["title"], new["rationale"], new["category"], new["sensitivity"], cls,
                     ctx.actor_id, now, decision_id, expected_version))
                if cur.rowcount != 1:
                    raise Conflict()
                row = conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
                _insert_version(conn, row, "UPDATE", None, ctx)
                audit.append(conn, ctx, "decision.update", "decision", decision_id, detail={
                    "version": row["version"], "fields": sorted(cleaned), "decision_class": cls})
                return _to_dict(row)

    def transition(self, ctx: ActorContext, decision_id: str, *, expected_version: Any, to_status: Any,
                   note: Any = None) -> dict[str, Any]:
        expected_version = v.clean_version(expected_version)
        if to_status not in STATUSES:
            raise ValidationFailed("unknown status")
        note = v.clean_content(note, "note", v.MAX_NOTE) if note is not None else None
        action = "write" if to_status == WITHDRAWN else "approve"
        with self._guard(ctx, "decision.transition", "decision", decision_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "decision", action)
                row = _visible_row(conn, decision_id, max_s)
                if row["version"] != expected_version:
                    raise Conflict(current_version=row["version"])
                current = row["status"]
                if to_status not in TRANSITIONS[current]:
                    raise InvalidTransition(reason="closed" if not TRANSITIONS[current] else "illegal_transition",
                                            current_status=current)
                authorize_transition(ctx, row["decision_class"], to_status, row["created_by"] == ctx.actor_id)
                if gov.level(row["decision_class"], row["category"]) == gov.DELEGATED_DOCUMENTED and to_status == APPROVED and not (note and note.strip()):
                    raise ValidationFailed("delegated approval requires documented rationale")
                now = utc_now()
                cur = conn.execute(
                    "UPDATE decisions SET status=?, version=version+1, updated_by=?, updated_at=?, "
                    "decided_by=?, decided_at=?, decision_note=? WHERE id=? AND version=? AND status=?",
                    (to_status, ctx.actor_id, now, ctx.actor_id, now, note, decision_id, expected_version, current))
                if cur.rowcount != 1:
                    raise Conflict()
                row = conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
                _insert_version(conn, row, "TRANSITION", note, ctx)
                audit.append(conn, ctx, "decision.transition", "decision", decision_id, detail={
                    "version": row["version"], "from": current, "to": to_status,
                    "decision_class": row["decision_class"]})
                return _to_dict(row)
