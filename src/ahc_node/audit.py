"""Audit engine: append-only hash chain.

* Written inside the SAME transaction as the data change (see Database.write): either both
  persist or neither does.
* The hash covers every event field, including actor_type and session_id (requirement 2).
* The chain is tamper-EVIDENT against naive edits and accidental corruption. It is NOT
  tamper-proof: whoever can write the SQLite file can recompute the whole chain. Publish the head
  hash (`ahc-node verify-audit`, GET /v1/audit/verify) somewhere the node cannot write to,
  to detect truncation or full rewrites. See docs/THREAT_MODEL.md.
* `detail` goes through an allow-list: only whitelisted keys with short, identifier-like values
  are stored, so rejected operations can never leak titles, content or queries (requirement 19).
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .util import sha256_hex, utc_now

if TYPE_CHECKING:  # pragma: no cover
    from .auth import ActorContext
    from .db import Database

log = logging.getLogger("ahc.audit")

GENESIS_HASH = "0" * 64
HASH_VERSION = 1

ALLOWED_DETAIL_KEYS = frozenset({
    "reason", "version", "fields", "status", "from", "to", "decision_class", "reclassified",
    "target_actor", "resource", "action", "max_sensitivity", "actor_type", "memories",
    "previous_head_seq", "previous_head_hash", "decisions", "versions", "backup_file", "head_seq", "ok", "schema_version",
    "kind", "relation", "priority", "verdict", "count", "origin", "role", "run_id", "src_kind", "dst_kind",
})
_SAFE_VALUE = re.compile(r"^[A-Za-z0-9_.:\-]{0,64}$")
_SAFE_ID = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def _safe_scalar(v: Any) -> bool:
    if v is None or isinstance(v, bool):
        return True
    if isinstance(v, int):
        return True
    return isinstance(v, str) and bool(_SAFE_VALUE.match(v))


def clean_detail(detail: dict[str, Any] | None) -> str:
    out: dict[str, Any] = {}
    for k, v in (detail or {}).items():
        if k not in ALLOWED_DETAIL_KEYS:
            continue
        if isinstance(v, (list, tuple)):
            items = [x for x in v if isinstance(x, str) and _SAFE_VALUE.match(x)][:20]
            out[k] = items
        elif _safe_scalar(v):
            out[k] = v
    return json.dumps(out, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def safe_resource_id(rid: Any) -> str | None:
    return rid if isinstance(rid, str) and _SAFE_ID.match(rid) else None


def compute_hash(hash_version, seq, ts, actor_id, actor_type, session_id, action,
                 resource_type, resource_id, outcome, detail_json, prev_hash) -> str:
    payload = json.dumps(
        [hash_version, seq, ts, actor_id, actor_type, session_id, action,
         resource_type, resource_id, outcome, detail_json, prev_hash],
        ensure_ascii=True, separators=(",", ":"),
    )
    return sha256_hex(payload)


def append(conn: sqlite3.Connection, ctx: "ActorContext", action: str,
           resource_type: str | None = None, resource_id: str | None = None, *,
           outcome: str = "SUCCESS", detail: dict[str, Any] | None = None) -> int:
    """Append one entry. Must be called inside an open write transaction (BEGIN IMMEDIATE)."""
    if not conn.in_transaction:
        raise RuntimeError("audit.append must run inside the data-change transaction")
    last = conn.execute("SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
    seq = 1 if last is None else last["seq"] + 1
    prev_hash = GENESIS_HASH if last is None else last["hash"]
    ts = utc_now()
    detail_json = clean_detail(detail)
    rid = safe_resource_id(resource_id)
    h = compute_hash(HASH_VERSION, seq, ts, ctx.actor_id, ctx.actor_type, ctx.session_id, action,
                     resource_type, rid, outcome, detail_json, prev_hash)
    conn.execute(
        "INSERT INTO audit_log (seq, ts, actor_id, actor_type, session_id, action, resource_type, "
        "resource_id, outcome, detail, hash_version, prev_hash, hash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (seq, ts, ctx.actor_id, ctx.actor_type, ctx.session_id, action, resource_type, rid,
         outcome, detail_json, HASH_VERSION, prev_hash, h),
    )
    return seq


def record_denial(db: "Database", ctx: "ActorContext", action: str, resource_type: str | None,
                  resource_id: Any, reason: str, *, outcome: str = "DENIED") -> None:
    """Audit a rejected operation in its own transaction (the original one was rolled back).

    Only a reason CODE is stored: no content, titles, queries or request bodies.
    """
    try:
        with db.write() as conn:
            append(conn, ctx, action, resource_type, resource_id, outcome=outcome, detail={"reason": reason})
    except Exception:  # never mask the original error with an audit failure
        log.exception("could not write denial audit entry")


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    checked: int
    head_seq: int
    head_hash: str
    error_seq: int | None = None
    error: str | None = None


def verify_chain(conn: sqlite3.Connection) -> VerifyResult:
    prev_hash, expected_seq, checked = GENESIS_HASH, 1, 0
    for r in conn.execute("SELECT * FROM audit_log ORDER BY seq"):
        problem = None
        if r["hash_version"] != HASH_VERSION:
            problem = "unsupported hash version"
        elif r["seq"] != expected_seq:
            problem = "sequence gap or reorder"
        elif r["prev_hash"] != prev_hash:
            problem = "broken chain link"
        elif compute_hash(r["hash_version"], r["seq"], r["ts"], r["actor_id"], r["actor_type"],
                          r["session_id"], r["action"], r["resource_type"], r["resource_id"],
                          r["outcome"], r["detail"], r["prev_hash"]) != r["hash"]:
            problem = "entry hash mismatch"
        if problem:
            return VerifyResult(False, checked, expected_seq - 1, prev_hash, r["seq"], problem)
        prev_hash, expected_seq, checked = r["hash"], expected_seq + 1, checked + 1
    return VerifyResult(True, checked, expected_seq - 1, prev_hash)


def head(conn: sqlite3.Connection) -> tuple[int, str]:
    row = conn.execute("SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
    return (0, GENESIS_HASH) if row is None else (row["seq"], row["hash"])


def list_entries(conn: sqlite3.Connection, after_seq: int, limit: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT seq, ts, actor_id, actor_type, session_id, action, resource_type, resource_id, "
        "outcome, detail, prev_hash, hash FROM audit_log WHERE seq > ? ORDER BY seq LIMIT ?",
        (after_seq, limit),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["detail"] = json.loads(d["detail"])
        out.append(d)
    return out
