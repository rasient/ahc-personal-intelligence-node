from __future__ import annotations

from typing import Any

from .. import audit, validation as v
from ..auth import ActorContext
from ..security import permissions as perm
from .base import BaseService


class AuditService(BaseService):
    def list(self, ctx: ActorContext, *, after_seq: int = 0, limit: Any = None) -> dict[str, Any]:
        limit = v.clean_limit(limit, 100)
        with self._guard(ctx, "audit.list", "audit"):
            with self.db.read() as conn:
                perm.clearance(conn, ctx, "audit", "read")
                items = audit.list_entries(conn, int(after_seq), limit)
        return {"items": items, "next_cursor": items[-1]["seq"] if len(items) == limit else None}

    def verify(self, ctx: ActorContext) -> dict[str, Any]:
        with self._guard(ctx, "audit.verify", "audit"):
            with self.db.read() as conn:
                perm.clearance(conn, ctx, "audit", "read")
                r = audit.verify_chain(conn)
        return {"ok": r.ok, "checked": r.checked, "head": {"seq": r.head_seq, "hash": r.head_hash},
                "error_seq": r.error_seq, "error": r.error,
                "note": "Hash chain is tamper-evident, not tamper-proof. Store the head hash off-node."}
