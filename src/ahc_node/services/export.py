"""Consistent, verifiable export (permission-filtered JSON). The whole snapshot is taken inside one
transaction. `data_sha256` lets a consumer verify integrity; `audit_anchor` ties the export to the
audit chain. Full-fidelity, restorable copies are the backup archives (see backup.py)."""
from __future__ import annotations

import json
from typing import Any

from .. import audit, migrator
from ..auth import ActorContext
from ..security import permissions as perm
from ..util import canonical_json, sha256_hex, utc_now
from .base import BaseService

EXPORT_FORMAT = "ahc-export"


def verify_export_document(doc: dict[str, Any]) -> bool:
    if doc.get("format") != EXPORT_FORMAT or "data" not in doc:
        return False
    return doc.get("data_sha256") == sha256_hex(canonical_json(doc["data"]))


class ExportService(BaseService):
    def export(self, ctx: ActorContext) -> dict[str, Any]:
        with self._guard(ctx, "export.create", "export"):
            with self.db.write() as conn:  # IMMEDIATE tx: stable snapshot + atomic audit entry
                max_s = perm.clearance(conn, ctx, "export", "read")
                # Export never widens access: it is bounded by the actor's own read grants too.
                mem_max = perm.clearance_or_none(conn, ctx, "memory", "read")
                dec_max = perm.clearance_or_none(conn, ctx, "decision", "read")
                mem_max = None if mem_max is None else min(mem_max, max_s)
                dec_max = None if dec_max is None else min(dec_max, max_s)

                memories, mem_versions, decisions, dec_versions = [], [], [], []
                if mem_max is not None:
                    for r in conn.execute("SELECT * FROM memories WHERE deleted_at IS NULL AND sensitivity <= ? ORDER BY seq", (mem_max,)):
                        d = {k: r[k] for k in r.keys() if k != "seq"}
                        d["tags"] = json.loads(d["tags"])
                        memories.append(d)
                    ids = {m["id"] for m in memories}
                    for r in conn.execute("SELECT * FROM memory_versions WHERE sensitivity <= ? ORDER BY memory_id, version", (mem_max,)):
                        if r["memory_id"] in ids:
                            d = {k: r[k] for k in r.keys()}
                            d["tags"] = json.loads(d["tags"])
                            mem_versions.append(d)
                if dec_max is not None:
                    for r in conn.execute("SELECT * FROM decisions WHERE sensitivity <= ? ORDER BY seq", (dec_max,)):
                        decisions.append({k: r[k] for k in r.keys() if k != "seq"})
                    ids = {d["id"] for d in decisions}
                    for r in conn.execute("SELECT * FROM decision_versions WHERE sensitivity <= ? ORDER BY decision_id, version", (dec_max,)):
                        if r["decision_id"] in ids:
                            dec_versions.append({k: r[k] for k in r.keys()})

                data = {"memories": memories, "memory_versions": mem_versions,
                        "decisions": decisions, "decision_versions": dec_versions}
                audit.append(conn, ctx, "export.create", "export", None, detail={
                    "memories": len(memories), "decisions": len(decisions),
                    "versions": len(mem_versions) + len(dec_versions)})
                seq, h = audit.head(conn)
                doc = {
                    "format": EXPORT_FORMAT, "format_version": 1, "schema_version": migrator.latest_version(),
                    "exported_at": utc_now(), "exported_by": {"id": ctx.actor_id, "type": ctx.actor_type},
                    "max_sensitivity": max_s, "audit_anchor": {"seq": seq, "hash": h},
                    "data": data, "data_sha256": sha256_hex(canonical_json(data)),
                }
            from ..security.anchor import checkpoint
            checkpoint(self.db, force=True)
            return doc
