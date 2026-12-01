"""Read-only aggregate for the Personal Intelligence Dashboard. Every section is computed with the
caller's own clearance; a section the caller may not read is reported as {"available": false}."""
from __future__ import annotations

import os
from typing import Any

from .. import audit
from ..security import permissions as perm
from ..util import utc_now
from .base import BaseService
from .links import find_contradictions

SOON_DAYS = 14


def _iso_plus(days: int) -> str:
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _is_past(ts: str) -> bool:
    from datetime import datetime, timezone
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")) < datetime.now(timezone.utc)
    except ValueError:
        return False


class DashboardService(BaseService):
    def __init__(self, db, node=None):
        super().__init__(db)
        self.node = node

    def build(self, ctx) -> dict[str, Any]:
        out: dict[str, Any] = {"generated_at": utc_now(), "actor_type": ctx.actor_type}
        now, soon = utc_now(), _iso_plus(SOON_DAYS)
        with self._guard(ctx, "dashboard.read", "dashboard"):
            with self.db.read() as c:
                mem = perm.clearance_or_none(c, ctx, "memory", "read")
                tsk = perm.clearance_or_none(c, ctx, "task", "read")
                dec = perm.clearance_or_none(c, ctx, "decision", "read")
                aud = perm.clearance_or_none(c, ctx, "audit", "read")
                out["memory"] = {"available": False}
                if mem is not None:
                    q = lambda sql, *a: c.execute(sql, a).fetchall()
                    rows = q("SELECT id,title,category,confirmation_status,updated_at FROM memories WHERE deleted_at IS NULL AND sensitivity<=? "
                             "ORDER BY seq DESC LIMIT 5", mem)
                    cnt = {r["confirmation_status"]: r["n"] for r in q(
                        "SELECT confirmation_status, COUNT(*) n FROM memories WHERE deleted_at IS NULL AND sensitivity<=? GROUP BY confirmation_status", mem)}
                    out["memory"] = {"available": True, "counts": cnt, "recent": [dict(r) for r in rows]}
                out["tasks"] = {"available": False}; out["projects"] = {"available": False}
                out["deadlines"] = {"available": False}
                if tsk is not None:
                    act = c.execute("SELECT id,title,status,priority,due_at,project_id FROM tasks WHERE sensitivity<=? AND confirmation_status='HUMAN_CONFIRMED' "
                                    "AND status IN ('TODO','IN_PROGRESS','BLOCKED') ORDER BY priority, COALESCE(due_at,'9999'), seq LIMIT 10", (tsk,)).fetchall()
                    overdue = c.execute("SELECT COUNT(*) FROM tasks WHERE sensitivity<=? AND status IN ('TODO','IN_PROGRESS','BLOCKED') AND due_at IS NOT NULL "
                                        "AND julianday(due_at)<julianday(?)", (tsk, now)).fetchone()[0]
                    out["tasks"] = {"available": True, "active": [dict(r) for r in act], "overdue": overdue}
                    prj = c.execute("SELECT p.id,p.title,p.status,p.due_at,(SELECT COUNT(*) FROM tasks t WHERE t.project_id=p.id AND t.status NOT IN ('DONE','CANCELLED') "
                                    "AND t.sensitivity<=?) open_tasks FROM projects p WHERE p.sensitivity<=? AND p.status='ACTIVE' ORDER BY p.seq DESC LIMIT 8", (tsk, tsk)).fetchall()
                    out["projects"] = {"available": True, "active": [dict(r) for r in prj]}
                    dl = c.execute("SELECT * FROM (SELECT 'task' kind,id,title,due_at,status FROM tasks WHERE sensitivity<=? AND status IN ('TODO','IN_PROGRESS','BLOCKED') AND due_at IS NOT NULL "
                                   "AND julianday(due_at)<=julianday(?) UNION ALL SELECT 'project',id,title,due_at,status FROM projects WHERE sensitivity<=? "
                                   "AND status IN ('ACTIVE','ON_HOLD') AND due_at IS NOT NULL AND julianday(due_at)<=julianday(?)) ORDER BY julianday(due_at) LIMIT 15",
                                   (tsk, soon, tsk, soon)).fetchall()
                    out["deadlines"] = {"available": True, "items": [dict(r) | {"overdue": _is_past(r["due_at"])} for r in dl]}
                out["decisions"] = {"available": False}
                if dec is not None:
                    pend = c.execute("SELECT id,title,decision_class,category,created_by FROM decisions WHERE sensitivity<=? AND status='PROPOSED' ORDER BY seq DESC LIMIT 10", (dec,)).fetchall()
                    due = c.execute("SELECT d.id,d.title,f.review_due_at FROM decision_followups f JOIN decisions d ON d.id=f.decision_id WHERE d.sensitivity<=? "
                                    "AND d.status IN ('PROPOSED','APPROVED') AND julianday(f.review_due_at)<=julianday(?) ORDER BY julianday(f.review_due_at) LIMIT 10", (dec, soon)).fetchall()
                    out["decisions"] = {"available": True,
                                        "pending": [dict(r) | {"requires_human": r["decision_class"] != "AUTONOMOUS_ALLOWED"} for r in pend],
                                        "review_due": [dict(r) for r in due]}
                # suggestions + review queue
                sug = {"available": False}; rev = {"available": False}
                if tsk is not None or mem is not None:
                    s_tasks = c.execute("SELECT id,title,ai_source FROM tasks WHERE sensitivity<=? AND confirmation_status='AI_PROPOSED' AND status<>'CANCELLED' ORDER BY seq DESC LIMIT 10",
                                        (tsk if tsk is not None else -1,)).fetchall()
                    s_mem = c.execute("SELECT id,title FROM memories WHERE deleted_at IS NULL AND sensitivity<=? AND confirmation_status<>'HUMAN_CONFIRMED' ORDER BY seq DESC LIMIT 10",
                                      (mem if mem is not None else -1,)).fetchall()
                    s_rev = c.execute("SELECT r.id,r.decision_id,r.role,r.verdict,r.reviewer FROM decision_reviews r JOIN decisions d ON d.id=r.decision_id "
                                      "WHERE r.status='AI_PROPOSED' AND d.sensitivity<=? ORDER BY r.created_at DESC LIMIT 10", (dec if dec is not None else -1,)).fetchall()
                    runs = c.execute("SELECT id,purpose,target_kind,target_id,divergence,created_at FROM ai_runs ORDER BY created_at DESC LIMIT 5").fetchall() if ctx.actor_id == "owner" else []
                    sug = {"available": True, "tasks": [dict(r) for r in s_tasks], "memories": [dict(r) for r in s_mem],
                           "reviews": [dict(r) for r in s_rev], "recent_runs": [dict(r) for r in runs]}
                    contra = find_contradictions(c, mem, limit=120) if mem is not None else []
                    contra = [x for x in contra if not x["acknowledged"]][:5]
                    rev = {"available": True, "count": len(s_tasks) + len(s_mem) + len(s_rev) + len(contra), "contradictions": contra}
                out["ai_suggestions"] = sug; out["review"] = rev
                # owner-only sections
                out["devices"] = {"available": False}; out["ai_providers"] = {"available": False}
                if ctx.actor_id == "owner" and ctx.actor_type == "HUMAN":
                    peers = c.execute("SELECT COUNT(*) total, COALESCE(SUM(CASE WHEN revoked=0 THEN 1 ELSE 0 END),0) active FROM device_peers").fetchone()
                    inbox = c.execute("SELECT COUNT(*) FROM device_inbox WHERE local_id IS NULL AND discarded=0").fetchone()[0]
                    ident = c.execute("SELECT COUNT(*) FROM device_identity").fetchone()[0]
                    out["devices"] = {"available": True, "identity_created": bool(ident), "peers": peers["total"], "active_peers": peers["active"],
                                      "pending_inbox": inbox,
                                      "sync_scope": "memory records only (tasks, projects and decisions are not synced in 0.4.0)"}
                    from ..ai import PROVIDERS
                    from ..workflows import runs_budget, runs_today
                    out["ai_providers"] = {"available": True,
                                           "local": [{"name": n, "endpoint": u[0].split("/")[2]} for n, u in PROVIDERS.items() if u[1] is None],
                                           "external_enabled": os.environ.get("AHC_ENABLE_EXTERNAL_AI") == "1",
                                           "external_in_workflows": False, "runs_today": runs_today(c), "runs_budget": runs_budget(),
                                           "note": "Configuration and policy only; providers are not probed from the dashboard."}
                sec = {"available": False}
                if aud is not None:
                    r = audit.verify_chain(c)
                    pending_l3 = c.execute("SELECT COUNT(*) FROM decisions WHERE status='PROPOSED' AND decision_class<>'AUTONOMOUS_ALLOWED'").fetchone()[0] if dec is not None else None
                    sec = {"available": True, "audit_ok": r.ok, "audit_entries": r.checked, "audit_head_seq": r.head_seq,
                           "ai_actors": c.execute("SELECT COUNT(*) FROM actors WHERE actor_type='AI' AND status='ACTIVE'").fetchone()[0],
                           "pending_human_decisions": pending_l3, "remote_access": "disabled",
                           "external_ai_enabled": os.environ.get("AHC_ENABLE_EXTERNAL_AI") == "1"}
                out["security"] = sec
        return out
