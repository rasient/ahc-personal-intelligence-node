"""Memory CRUD + search with permissions, governance, version history and optimistic locking."""
from __future__ import annotations

import json
from datetime import datetime
import math
import sqlite3
from typing import Any

from .. import audit, validation as v
from ..auth import ActorContext
from ..errors import Conflict, Forbidden, GovernanceViolation, NotFound, ValidationFailed
from ..security import governance as gov
from ..security import permissions as perm
from ..util import new_id, utc_now
from .base import BaseService

HUMAN_CONFIRMED = "HUMAN_CONFIRMED"
AI_PROPOSED = "AI_PROPOSED"
AI_MODIFIED = "AI_MODIFIED"
_META = ("memory_type", "source", "provenance_json", "confidence", "valid_from", "valid_until")
_UPDATABLE = ("title", "content", "category", "tags", "sensitivity")


def _dump_tags(tags: list[str]) -> str:
    return json.dumps(tags, ensure_ascii=False, separators=(",", ":"))


def _to_dict(r: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": r["id"], "title": r["title"], "content": r["content"], "category": r["category"],
        "tags": json.loads(r["tags"]), "sensitivity": r["sensitivity"],
        "governance_class": r["governance_class"], "confirmation_status": r["confirmation_status"],
        "version": r["version"], "created_by": r["created_by"], "created_at": r["created_at"],
        "updated_by": r["updated_by"], "updated_at": r["updated_at"],
        **{k: r[k] for k in _META if k != "provenance_json"},
        "provenance": json.loads(r["provenance_json"]), "record_state": "ACTIVE",
        "governance_level": gov.level(r["governance_class"], r["category"]),
    }


def _insert_version(conn: sqlite3.Connection, row: sqlite3.Row, change: str, ctx: ActorContext) -> None:
    conn.execute(
        "INSERT INTO memory_versions (memory_id, version, title, content, category, tags, sensitivity, "
        "governance_class, confirmation_status, change_type, actor_id, actor_type, session_id, created_at, " + ",".join(_META) + ") "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (row["id"], row["version"], row["title"], row["content"], row["category"], row["tags"],
         row["sensitivity"], row["governance_class"], row["confirmation_status"], change,
         ctx.actor_id, ctx.actor_type, ctx.session_id, row["updated_at"], *(row[k] for k in _META)),
    )


def _visible_row(conn: sqlite3.Connection, memory_id: str, max_s: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM memories WHERE id = ? AND deleted_at IS NULL", (memory_id,)).fetchone()
    if row is None:
        raise NotFound()
    if row["sensitivity"] > max_s:
        # Above the caller's clearance: behave exactly as if it did not exist.
        raise Forbidden(reason="insufficient_clearance", masked=True)
    return row


def _check_ai_may_touch(ctx: ActorContext, row: sqlite3.Row) -> None:
    if ctx.actor_type == "AI" and row["governance_class"] == gov.CONSTITUTIONAL:
        raise GovernanceViolation(reason="ai_constitutional")


def metadata(ctx, *, source=None, provenance=None, confidence=None, valid_from=None, valid_until=None, memory_type=None):
    kind = memory_type or ("AI_INFERENCE" if ctx.actor_type == "AI" else "HUMAN_CLAIM")
    if kind not in ("HUMAN_CLAIM", "AI_INFERENCE", "VERIFIED_FACT") or (ctx.actor_type == "AI" and kind != "AI_INFERENCE"):
        raise ValidationFailed("invalid memory type for actor")
    if provenance is None: provenance = {}
    if not isinstance(provenance, dict): raise ValidationFailed("provenance must be an object")
    if kind == "VERIFIED_FACT":
        refs = provenance.get("evidence_refs")
        if not isinstance(refs, list) or not refs or not all(isinstance(x,str) and x.strip() for x in refs):
            raise ValidationFailed("verified fact requires evidence references")
    provenance = {**provenance, "recorded_by": ctx.actor_id, "actor_type": ctx.actor_type}
    try: encoded = json.dumps(provenance, ensure_ascii=False, allow_nan=False)
    except (ValueError, TypeError): raise ValidationFailed("invalid provenance")
    if len(encoded) > 16000: raise ValidationFailed("provenance too large")
    if confidence is not None and (isinstance(confidence,bool) or not isinstance(confidence,(int,float)) or not math.isfinite(confidence) or not 0 <= confidence <= 1): raise ValidationFailed("invalid confidence")
    def date(x):
        if x is None: return None
        try:
            d = datetime.fromisoformat(x)
            if d.tzinfo is None: raise ValueError()
            return d
        except (ValueError,TypeError): raise ValidationFailed("validity requires ISO timestamp with timezone")
    a,b=date(valid_from),date(valid_until)
    if a and b and a>b: raise ValidationFailed("invalid validity interval")
    if source is not None and (not isinstance(source,str) or not source.strip() or len(source)>1000): raise ValidationFailed("invalid source")
    return (kind, source or "actor:"+str(ctx.actor_id), encoded, confidence, valid_from, valid_until)


class MemoryService(BaseService):
    # ---- create -------------------------------------------------------------------------
    def create(self, ctx: ActorContext, *, title: Any, content: Any, category: Any,
               tags: Any = (), sensitivity: Any = v.DEFAULT_SENSITIVITY, **meta) -> dict[str, Any]:
        meta_values = metadata(ctx, **meta)
        title = v.clean_title(title)
        content = v.clean_content(content)
        category = v.clean_category(category)
        tag_list = v.clean_tags(tags)
        sensitivity = v.clean_sensitivity(sensitivity)
        with self._guard(ctx, "memory.create", "memory"):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "memory", "write")
                if sensitivity > max_s:
                    raise Forbidden(reason="sensitivity_above_clearance")
                cls = gov.server_min_class(category)
                if ctx.actor_type == "AI" and cls == gov.CONSTITUTIONAL:
                    raise GovernanceViolation(reason="ai_constitutional")
                status = HUMAN_CONFIRMED if ctx.actor_type == "HUMAN" else AI_PROPOSED
                mid, now = new_id(), utc_now()
                conn.execute(
                    "INSERT INTO memories (id, title, content, category, tags, sensitivity, governance_class, "
                    "confirmation_status, version, created_by, created_at, updated_by, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,1,?,?,?,?)",
                    (mid, title, content, category, _dump_tags(tag_list), sensitivity, cls, status,
                     ctx.actor_id, now, ctx.actor_id, now),
                )
                conn.execute("UPDATE memories SET " + ",".join(k+"=?" for k in _META) + " WHERE id=?", (*meta_values, mid))
                row = conn.execute("SELECT * FROM memories WHERE id = ?", (mid,)).fetchone()
                _insert_version(conn, row, "CREATE", ctx)
                audit.append(conn, ctx, "memory.create", "memory", mid,
                             detail={"version": 1, "status": status})
                return _to_dict(row)

    # ---- read ---------------------------------------------------------------------------
    def get(self, ctx: ActorContext, memory_id: str) -> dict[str, Any]:
        with self._guard(ctx, "memory.read", "memory", memory_id):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "memory", "read")
                return _to_dict(_visible_row(conn, memory_id, max_s))

    def list(self, ctx: ActorContext, *, category: Any = None, limit: Any = None,
             after_seq: int = 0) -> dict[str, Any]:
        limit = v.clean_limit(limit)
        cat = v.clean_category(category) if category is not None else None
        with self._guard(ctx, "memory.list", "memory"):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "memory", "read")
                sql = "SELECT * FROM memories WHERE deleted_at IS NULL AND sensitivity <= ? AND seq > ?"
                args: list[Any] = [max_s, int(after_seq)]
                if cat is not None:
                    sql += " AND category = ?"
                    args.append(cat)
                sql += " ORDER BY seq LIMIT ?"
                args.append(limit + 1)
                rows = conn.execute(sql, args).fetchall()
        more = len(rows) > limit
        rows = rows[:limit]
        return {"items": [_to_dict(r) for r in rows], "next_cursor": rows[-1]["seq"] if more else None}

    def versions(self, ctx: ActorContext, memory_id: str) -> list[dict[str, Any]]:
        with self._guard(ctx, "memory.versions", "memory", memory_id):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "memory", "read")
                cur = conn.execute("SELECT sensitivity, deleted_at FROM memories WHERE id = ?", (memory_id,)).fetchone()
                if cur is None or (cur["deleted_at"] is not None and ctx.actor_id != "owner"):
                    raise NotFound()
                if cur["sensitivity"] > max_s:
                    raise Forbidden(reason="insufficient_clearance", masked=True)
                rows = conn.execute(
                    "SELECT * FROM memory_versions WHERE memory_id = ? AND sensitivity <= ? ORDER BY version",
                    (memory_id, max_s),
                ).fetchall()
        out = []
        for r in rows:
            d = {k: r[k] for k in r.keys()}
            d["tags"] = json.loads(d["tags"])
            d["provenance"] = json.loads(d.pop("provenance_json"))
            out.append(d)
        return out

    # ---- update -------------------------------------------------------------------------
    def update(self, ctx: ActorContext, memory_id: str, *, expected_version: Any, **changes: Any) -> dict[str, Any]:
        expected_version = v.clean_version(expected_version)
        meta_changes = {k: changes.pop(k) for k in list(changes) if k in ("memory_type","source","provenance","confidence","valid_from","valid_until")}
        unknown = set(changes) - set(_UPDATABLE)
        if unknown:
            raise ValidationFailed("unknown or read-only field")
        cleaned: dict[str, Any] = {}
        cleaners = {"title": v.clean_title, "content": v.clean_content, "category": v.clean_category,
                    "tags": v.clean_tags, "sensitivity": v.clean_sensitivity}
        for k, val in changes.items():
            cleaned[k] = cleaners[k](val)
        if not cleaned and not meta_changes:
            raise ValidationFailed("no changes supplied")
        with self._guard(ctx, "memory.update", "memory", memory_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "memory", "write")
                row = _visible_row(conn, memory_id, max_s)
                if row["version"] != expected_version:
                    raise Conflict(current_version=row["version"])
                _check_ai_may_touch(ctx, row)

                new = {
                    "title": row["title"], "content": row["content"], "category": row["category"],
                    "tags": json.loads(row["tags"]), "sensitivity": row["sensitivity"],
                }
                new.update(cleaned)
                changed = [k for k in _UPDATABLE if new[k] != (json.loads(row["tags"]) if k == "tags" else row[k])]
                if not changed and not meta_changes:
                    raise ValidationFailed("no changes supplied")
                if new["sensitivity"] > max_s:
                    raise Forbidden(reason="sensitivity_above_clearance")
                if ctx.actor_type == "AI" and new["sensitivity"] < row["sensitivity"]:
                    raise Forbidden(reason="ai_cannot_lower_sensitivity")

                cls = gov.server_min_class(new["category"])
                if ctx.actor_type == "AI":  # an AI can never relax the class by recategorising
                    cls = gov.effective_class(new["category"], None, row["governance_class"])

                pending_import = conn.execute("SELECT 1 FROM imported_memories WHERE memory_id=?", (memory_id,)).fetchone() is not None
                if ctx.actor_type == "HUMAN":
                    status = AI_PROPOSED if pending_import else HUMAN_CONFIRMED
                elif row["confirmation_status"] == HUMAN_CONFIRMED:
                    status = AI_MODIFIED  # requirement 5: never stays human-confirmed after an AI edit
                else:
                    status = row["confirmation_status"]

                # Any edit invalidates old evidence; explicit fresh metadata is required.
                if pending_import and meta_changes.get("memory_type") == "VERIFIED_FACT":
                    raise ValidationFailed("confirm imported memory before verifying fact")
                meta_values = metadata(ctx, **meta_changes)
                now = utc_now()
                cur = conn.execute(
                    "UPDATE memories SET title=?, content=?, category=?, tags=?, sensitivity=?, "
                    "governance_class=?, confirmation_status=?, version=version+1, updated_by=?, updated_at=?, " + ",".join(k+"=?" for k in _META) + " "
                    "WHERE id=? AND version=? AND deleted_at IS NULL",
                    (new["title"], new["content"], new["category"], _dump_tags(new["tags"]),
                     new["sensitivity"], cls, status, ctx.actor_id, now, *meta_values, memory_id, expected_version),
                )
                if cur.rowcount != 1:
                    raise Conflict()
                row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
                _insert_version(conn, row, "UPDATE", ctx)
                audit.append(conn, ctx, "memory.update", "memory", memory_id,
                             detail={"version": row["version"], "fields": changed, "status": status})
                return _to_dict(row)

    # ---- confirm (human only) -----------------------------------------------------------
    def confirm(self, ctx: ActorContext, memory_id: str, *, expected_version: Any) -> dict[str, Any]:
        expected_version = v.clean_version(expected_version)
        with self._guard(ctx, "memory.confirm", "memory", memory_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "memory", "confirm")
                row = _visible_row(conn, memory_id, max_s)
                if row["version"] != expected_version:
                    raise Conflict(current_version=row["version"])
                if row["confirmation_status"] == HUMAN_CONFIRMED:
                    raise ValidationFailed("already confirmed")
                now = utc_now()
                conn.execute(
                    "UPDATE memories SET confirmation_status=?, version=version+1, updated_by=?, updated_at=? "
                    "WHERE id=? AND version=?",
                    (HUMAN_CONFIRMED, ctx.actor_id, now, memory_id, expected_version),
                )
                row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
                conn.execute("DELETE FROM imported_memories WHERE memory_id=?", (memory_id,))
                _insert_version(conn, row, "CONFIRM", ctx)
                audit.append(conn, ctx, "memory.confirm", "memory", memory_id,
                             detail={"version": row["version"], "status": HUMAN_CONFIRMED})
                return _to_dict(row)

    # ---- delete (soft) ------------------------------------------------------------------
    def delete(self, ctx: ActorContext, memory_id: str, *, expected_version: Any) -> dict[str, Any]:
        expected_version = v.clean_version(expected_version)
        with self._guard(ctx, "memory.delete", "memory", memory_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "memory", "delete")
                row = _visible_row(conn, memory_id, max_s)
                if row["version"] != expected_version:
                    raise Conflict(current_version=row["version"])
                _check_ai_may_touch(ctx, row)
                if ctx.actor_type == "AI" and row["confirmation_status"] == HUMAN_CONFIRMED:
                    raise GovernanceViolation(reason="ai_cannot_delete_confirmed")
                now = utc_now()
                conn.execute(
                    "UPDATE memories SET deleted_at=?, version=version+1, updated_by=?, updated_at=? "
                    "WHERE id=? AND version=? AND deleted_at IS NULL",
                    (now, ctx.actor_id, now, memory_id, expected_version),
                )
                row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
                _insert_version(conn, row, "DELETE", ctx)
                audit.append(conn, ctx, "memory.delete", "memory", memory_id,
                             detail={"version": row["version"]})
                return {"id": memory_id, "deleted": True, "version": row["version"]}

    # ---- search -------------------------------------------------------------------------
    def search(self, ctx: ActorContext, query: Any, *, limit: Any = 20, category: Any = None) -> list[dict[str, Any]]:
        match = v.fts_query(query)
        limit = v.clean_limit(limit, 20)
        cat = v.clean_category(category) if category is not None else None
        with self._guard(ctx, "memory.search", "memory"):  # the query text is never audited
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "memory", "read")
                # Requirement 20: the clearance filter is part of the SAME statement as LIMIT, so the
                # limit applies to rows the caller may see, never to rows that get filtered away.
                sql = (
                    "SELECT m.id, m.title, m.category, m.tags, m.sensitivity, m.confirmation_status, "
                    "m.version, snippet(memory_fts, -1, '[', ']', '...', 16) AS snippet, "
                    "bm25(memory_fts) AS rank "
                    "FROM memory_fts JOIN memories m ON m.seq = memory_fts.rowid "
                    "WHERE memory_fts MATCH ? AND m.deleted_at IS NULL AND m.sensitivity <= ?"
                )
                args: list[Any] = [match, max_s]
                if cat is not None:
                    sql += " AND m.category = ?"
                    args.append(cat)
                sql += " ORDER BY rank, m.id LIMIT ?"
                args.append(limit)
                rows = conn.execute(sql, args).fetchall()
        return [
            {"id": r["id"], "title": r["title"], "category": r["category"], "tags": json.loads(r["tags"]),
             "sensitivity": r["sensitivity"], "confirmation_status": r["confirmation_status"],
             "version": r["version"], "snippet": r["snippet"], "score": -r["rank"]}
            for r in rows
        ]
