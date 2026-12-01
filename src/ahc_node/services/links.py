"""Typed links between records (provenance, evidence, derivation) and basic contradiction detection.

Contradiction detection is a deterministic, local HEURISTIC (token overlap + negation/number
mismatch). It proposes candidate pairs for a human to look at; it never decides which record is
right and never edits anything."""
from __future__ import annotations

import re
from typing import Any

from .. import audit
from ..errors import Forbidden, NotFound, ValidationFailed
from ..security import governance as gov
from ..security import permissions as perm
from ..util import new_id, utc_now
from .base import BaseService

KINDS = ("memory", "task", "decision", "project", "conversation")
RELATIONS = ("source", "evidence", "relates", "derived_from", "contradicts", "supersedes")
_RESOURCE = {"memory": "memory", "conversation": "memory", "task": "task", "project": "task", "decision": "decision"}
_TABLE = {"memory": ("memories", " AND deleted_at IS NULL"), "task": ("tasks", ""), "project": ("projects", ""),
          "decision": ("decisions", "")}
_ID = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def entity_info(conn, kind: str, rid: str):
    """(sensitivity, title) of a record, or None if it does not exist / is deleted. Conversations are
    client-side identifiers without stored content: sensitivity 0, no title."""
    if kind == "conversation":
        return (0, "")
    table, extra = _TABLE[kind]
    row = conn.execute(f"SELECT sensitivity, title FROM {table} WHERE id=?{extra}", (rid,)).fetchone()
    return None if row is None else (row["sensitivity"], row["title"])


def _need(conn, ctx, kind: str, rid: str, action: str) -> str:
    max_s = perm.clearance(conn, ctx, _RESOURCE[kind], action)
    info = entity_info(conn, kind, rid)
    if info is None:
        raise NotFound()
    if info[0] > max_s:
        raise Forbidden(reason="insufficient_clearance", masked=True)
    return info[1]


def _check(kind, rid, field):
    if kind not in KINDS:
        raise ValidationFailed(f"unknown {field} kind")
    if not isinstance(rid, str) or not _ID.match(rid):
        raise ValidationFailed(f"invalid {field} id")


class LinkService(BaseService):
    def create(self, ctx, *, src_kind, src_id, dst_kind, dst_id, relation, note=None) -> dict[str, Any]:
        _check(src_kind, src_id, "source"); _check(dst_kind, dst_id, "target")
        if relation not in RELATIONS:
            raise ValidationFailed("unknown relation")
        if (src_kind, src_id) == (dst_kind, dst_id):
            raise ValidationFailed("a record cannot link to itself")
        if note is not None and (not isinstance(note, str) or len(note) > 500):
            raise ValidationFailed("note too long")
        with self._guard(ctx, "link.create", "link"):
            with self.db.write() as conn:
                _need(conn, ctx, src_kind, src_id, "write" if src_kind != "conversation" else "write")
                _need(conn, ctx, dst_kind, dst_id, "read")
                dup = conn.execute("SELECT id, revoked_at FROM links WHERE src_kind=? AND src_id=? AND dst_kind=? AND dst_id=? AND relation=?",
                                   (src_kind, src_id, dst_kind, dst_id, relation)).fetchone()
                now = utc_now()
                if dup:
                    if dup["revoked_at"] is not None and ctx.actor_type != "HUMAN":
                        raise Forbidden(reason="human_required")
                    if dup["revoked_at"] is None:
                        return {"id": dup["id"], "existing": True}
                    conn.execute("UPDATE links SET version=version+1, revoked_at=NULL, revoked_by=NULL, created_by=?, created_by_type=?, created_at=?, note=? WHERE id=?",
                                 (ctx.actor_id, ctx.actor_type, now, note, dup["id"]))
                    lid = dup["id"]
                else:
                    lid = new_id()
                    conn.execute("INSERT INTO links (id,src_kind,src_id,dst_kind,dst_id,relation,note,created_by,created_by_type,created_at) "
                                 "VALUES (?,?,?,?,?,?,?,?,?,?)",
                                 (lid, src_kind, src_id, dst_kind, dst_id, relation, note, ctx.actor_id, ctx.actor_type, now))
                audit.append(conn, ctx, "link.create", "link", lid,
                             detail={"src_kind": src_kind, "dst_kind": dst_kind, "relation": relation})
                return {"id": lid, "existing": False}

    def revoke(self, ctx, link_id):
        with self._guard(ctx, "link.revoke", "link", link_id):
            with self.db.write() as conn:
                row = conn.execute("SELECT * FROM links WHERE id=?", (link_id,)).fetchone()
                if row is None or row["revoked_at"] is not None:
                    raise NotFound()
                if ctx.actor_type != "HUMAN":
                    raise Forbidden(reason="human_required")
                _need(conn, ctx, row["src_kind"], row["src_id"], "write")
                conn.execute("UPDATE links SET version=version+1, revoked_at=?, revoked_by=? WHERE id=?", (utc_now(), ctx.actor_id, link_id))
                audit.append(conn, ctx, "link.revoke", "link", link_id,
                             detail={"src_kind": row["src_kind"], "dst_kind": row["dst_kind"], "relation": row["relation"]})
        return {"id": link_id, "revoked": True}

    def for_record(self, ctx, kind, rid) -> list[dict[str, Any]]:
        _check(kind, rid, "record")
        with self._guard(ctx, "link.list", "link"):
            with self.db.read() as conn:
                _need(conn, ctx, kind, rid, "read")
                rows = conn.execute("SELECT * FROM links WHERE revoked_at IS NULL AND ((src_kind=? AND src_id=?) OR (dst_kind=? AND dst_id=?)) "
                                    "ORDER BY created_at", (kind, rid, kind, rid)).fetchall()
                out = []
                for r in rows:
                    outgoing = (r["src_kind"], r["src_id"]) == (kind, rid)
                    ok, oid = (r["dst_kind"], r["dst_id"]) if outgoing else (r["src_kind"], r["src_id"])
                    try:
                        max_s = perm.clearance(conn, ctx, _RESOURCE[ok], "read")
                    except Forbidden:
                        continue
                    info = entity_info(conn, ok, oid)
                    if info is None or info[0] > max_s:
                        continue          # purged / above clearance: not shown, not even as a stub
                    out.append({"id": r["id"], "direction": "out" if outgoing else "in", "relation": r["relation"],
                                "kind": ok, "ref_id": oid, "title": info[1], "note": r["note"],
                                "created_by": r["created_by"], "created_by_type": r["created_by_type"],
                                "created_at": r["created_at"]})
                return out


# ---- contradiction candidates ------------------------------------------------------------
_NEG = {"not", "no", "never", "cannot", "cant", "dont", "doesnt", "isnt", "without", "nem", "nincs", "soha", "sosem", "nincsen", "sem"}
_STOP = {"the", "and", "for", "that", "this", "with", "are", "was", "has", "have", "from", "egy", "van", "hogy", "meg", "ezt", "azt", "volt", "lesz", "mint"}
_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", gov.fold(text)) if len(w) >= 3 and w not in _STOP and not w.isdigit()}


def compare(a: dict, b: dict) -> dict[str, Any] | None:
    ta, tb = _tokens(a["title"] + " " + a["content"]), _tokens(b["title"] + " " + b["content"])
    if not ta or not tb:
        return None
    sim = len(ta & tb) / len(ta | tb)
    reasons = []
    fa, fb = gov.fold(a["title"] + " " + a["content"]), gov.fold(b["title"] + " " + b["content"])
    na, nb = sum(w in _NEG for w in re.findall(r"\w+", fa)), sum(w in _NEG for w in re.findall(r"\w+", fb))
    if sim >= 0.45 and (na % 2) != (nb % 2):
        reasons.append("negation_mismatch")
    nums_a, nums_b = set(_NUM.findall(fa)), set(_NUM.findall(fb))
    if sim >= 0.45 and nums_a and nums_b and nums_a != nums_b:
        reasons.append("number_mismatch")
    if gov.fold(a["title"]).strip() == gov.fold(b["title"]).strip() and a["content"].strip() != b["content"].strip():
        reasons.append("same_title_different_content")
    return {"similarity": round(sim, 3), "reasons": reasons} if reasons else None


def find_contradictions(conn, max_s: int, *, memory_id: str | None = None, limit: int = 150) -> list[dict[str, Any]]:
    rows = [dict(r) for r in conn.execute(
        "SELECT id,title,content,confirmation_status,version FROM memories WHERE deleted_at IS NULL AND sensitivity<=? "
        "AND (valid_until IS NULL OR julianday(valid_until)>julianday(?)) ORDER BY seq DESC LIMIT ?",
        (max_s, utc_now(), limit))]
    known = {frozenset((r["src_id"], r["dst_id"])) for r in conn.execute(
        "SELECT src_id,dst_id FROM links WHERE relation IN ('contradicts','supersedes') AND revoked_at IS NULL AND src_kind='memory' AND dst_kind='memory'")}
    out = []
    pairs = [(a, b) for i, a in enumerate(rows) for b in rows[i + 1:]]
    for a, b in pairs:
        if memory_id and memory_id not in (a["id"], b["id"]):
            continue
        hit = compare(a, b)
        if hit:
            out.append({"a": {k: a[k] for k in ("id", "title", "confirmation_status")},
                        "b": {k: b[k] for k in ("id", "title", "confirmation_status")},
                        "acknowledged": frozenset((a["id"], b["id"])) in known, **hit})
    return sorted(out, key=lambda x: -x["similarity"])


class ContradictionService(BaseService):
    def scan(self, ctx, *, memory_id=None):
        if memory_id is not None and (not isinstance(memory_id, str) or not _ID.match(memory_id)):
            raise ValidationFailed("invalid memory id")
        with self._guard(ctx, "memory.contradictions", "memory"):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "memory", "read")
                return {"items": find_contradictions(conn, max_s, memory_id=memory_id),
                        "method": "heuristic: token overlap with negation / number / same-title mismatch; candidates only"}
