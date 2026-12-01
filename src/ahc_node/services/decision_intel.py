"""Decision intelligence on top of the Decision Registry: alternatives, evidence links, independent
reviews (human or AI), scheduled retrospective reviews and a readiness summary.

Nothing here approves a decision. Approval stays in DecisionService.transition under the existing
governance rules; this layer only supplies the material and makes gaps visible."""
from __future__ import annotations

from typing import Any

from .. import audit, validation as v
from ..errors import Forbidden, InvalidTransition, NotFound, ValidationFailed
from ..security import governance as gov
from ..security import permissions as perm
from ..util import new_id, utc_now
from .base import BaseService
from .decisions import _visible_row, _to_dict, PROPOSED, APPROVED
from .links import LinkService
from .tasks import clean_due

VERDICTS = ("AGREE", "CONCERNS", "DISAGREE", "UNSPECIFIED")
MAX_OPTIONS = 10


class DecisionIntelService(BaseService):
    def add_option(self, ctx, decision_id, *, title, pros="", cons=""):
        title = v.clean_title(title)
        pros, cons = v.clean_content(pros, "pros", 5000), v.clean_content(cons, "cons", 5000)
        with self._guard(ctx, "decision.option", "decision", decision_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "decision", "write")
                row = _visible_row(conn, decision_id, max_s)
                if row["status"] != PROPOSED:
                    raise InvalidTransition("Alternatives can only be added while the decision is PROPOSED.", reason="not_editable")
                if ctx.actor_type != "HUMAN" and row["created_by"] != ctx.actor_id:
                    raise Forbidden(reason="not_creator")
                if conn.execute("SELECT COUNT(*) FROM decision_options WHERE decision_id=?", (decision_id,)).fetchone()[0] >= MAX_OPTIONS:
                    raise ValidationFailed("too many alternatives")
                oid = new_id()
                conn.execute("INSERT INTO decision_options (id,decision_id,title,pros,cons,created_by,created_at) VALUES (?,?,?,?,?,?,?)",
                             (oid, decision_id, title, pros, cons, ctx.actor_id, utc_now()))
                audit.append(conn, ctx, "decision.option.add", "decision", decision_id, detail={"count": 1})
                return {"id": oid, "decision_id": decision_id, "title": title, "pros": pros, "cons": cons}

    def add_review(self, ctx, decision_id, *, verdict, content, kind=None):
        if verdict not in VERDICTS:
            raise ValidationFailed("unknown verdict")
        content = v.clean_content(content, "content", 20_000, allow_empty=False)
        kind = kind or ("AI" if ctx.actor_type == "AI" else "HUMAN")
        if kind not in ("HUMAN", "AI", "RETROSPECTIVE") or (ctx.actor_type == "AI" and kind != "AI"):
            raise ValidationFailed("invalid review kind for actor")
        if kind == "AI" and ctx.actor_type != "AI":
            raise ValidationFailed("AI reviews are recorded through delegation or an AI actor")
        with self._guard(ctx, "decision.review", "decision", decision_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "decision", "write")
                row = _visible_row(conn, decision_id, max_s)
                if kind == "RETROSPECTIVE" and row["status"] != APPROVED:
                    raise InvalidTransition("Retrospective reviews apply to APPROVED decisions.", reason="not_approved")
                rid = new_id()
                status = "AI_PROPOSED" if ctx.actor_type == "AI" else "HUMAN_AUTHORED"
                conn.execute("INSERT INTO decision_reviews (id,decision_id,kind,reviewer,role,verdict,content,status,created_by,created_at) "
                             "VALUES (?,?,?,?,NULL,?,?,?,?,?)",
                             (rid, decision_id, kind, ctx.actor_id, verdict, content, status, ctx.actor_id, utc_now()))
                audit.append(conn, ctx, "decision.review", "decision", decision_id, detail={"kind": kind, "verdict": verdict})
                return {"id": rid, "kind": kind, "verdict": verdict, "status": status}

    def acknowledge_review(self, ctx, decision_id, review_id):
        with self._guard(ctx, "decision.review.ack", "decision", decision_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "decision", "approve")
                _visible_row(conn, decision_id, max_s)
                if ctx.actor_type != "HUMAN":
                    raise Forbidden(reason="human_required")
                cur = conn.execute("UPDATE decision_reviews SET status='HUMAN_ACKNOWLEDGED' WHERE id=? AND decision_id=? AND status='AI_PROPOSED'",
                                   (review_id, decision_id))
                if cur.rowcount != 1:
                    raise NotFound()
                audit.append(conn, ctx, "decision.review.ack", "decision", decision_id, detail={"count": 1})
        return {"id": review_id, "status": "HUMAN_ACKNOWLEDGED"}

    def set_followup(self, ctx, decision_id, *, review_due_at):
        due = clean_due(review_due_at)
        if due is None:
            raise ValidationFailed("review_due_at required")
        with self._guard(ctx, "decision.followup", "decision", decision_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "decision", "write")
                row = _visible_row(conn, decision_id, max_s)
                if ctx.actor_type != "HUMAN":
                    raise Forbidden(reason="human_required")
                if row["status"] not in (PROPOSED, APPROVED):
                    raise InvalidTransition("Closed decisions cannot be scheduled for review.", reason="closed")
                conn.execute("INSERT INTO decision_followups (decision_id,review_due_at,set_by,set_at) VALUES (?,?,?,?) "
                             "ON CONFLICT(decision_id) DO UPDATE SET review_due_at=excluded.review_due_at,set_by=excluded.set_by,set_at=excluded.set_at",
                             (decision_id, due, ctx.actor_id, utc_now()))
                audit.append(conn, ctx, "decision.followup", "decision", decision_id, detail={"count": 1})
        return {"decision_id": decision_id, "review_due_at": due}

    def intelligence(self, ctx, decision_id) -> dict[str, Any]:
        links = LinkService(self.db).for_record(ctx, "decision", decision_id)
        with self._guard(ctx, "decision.intelligence", "decision", decision_id):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "decision", "read")
                row = _visible_row(conn, decision_id, max_s)
                d = _to_dict(row)
                options = [dict(r) for r in conn.execute(
                    "SELECT id,title,pros,cons,created_by,created_at FROM decision_options WHERE decision_id=? ORDER BY created_at", (decision_id,))]
                reviews = [dict(r) for r in conn.execute(
                    "SELECT id,kind,reviewer,role,verdict,content,status,run_id,created_by,created_at FROM decision_reviews "
                    "WHERE decision_id=? ORDER BY created_at", (decision_id,))]
                fu = conn.execute("SELECT review_due_at FROM decision_followups WHERE decision_id=?", (decision_id,)).fetchone()
        evidence = [l for l in links if l["relation"] in ("evidence", "source") and l["direction"] == "out"]
        independent = [r for r in reviews if r["kind"] in ("AI", "HUMAN") and r["created_by"] != d["created_by"] or r["kind"] == "AI"]
        concerns = [r for r in reviews if r["verdict"] in ("CONCERNS", "DISAGREE") and r["kind"] != "RETROSPECTIVE"]
        unack = [r for r in reviews if r["status"] == "AI_PROPOSED"]
        warnings = []
        if len(options) < 2: warnings.append("fewer_than_two_alternatives")
        if not evidence: warnings.append("no_evidence_linked")
        if not independent: warnings.append("no_independent_review")
        if concerns: warnings.append("open_concerns_or_disagreement")
        if unack: warnings.append("ai_reviews_not_acknowledged")
        verdicts = {r["verdict"] for r in reviews if r["kind"] != "RETROSPECTIVE" and r["verdict"] != "UNSPECIFIED"}
        return {"decision": d, "alternatives": options, "evidence": evidence, "links": links, "reviews": reviews,
                "review_due_at": fu["review_due_at"] if fu else None,
                "divergent_opinions": len(verdicts) > 1,
                "readiness": {"requires_human_approval": d["decision_class"] != gov.AUTONOMOUS_ALLOWED,
                              "governance_level": d["governance_level"], "warnings": warnings}}
