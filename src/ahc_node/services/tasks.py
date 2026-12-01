"""Projects and tasks: persistent, versioned, dependency-aware, with an append-only execution
history. AI actors may only *propose* tasks (AI_PROPOSED); only a human confirms them, and an
unconfirmed task cannot be started or completed. Tasks are bookkeeping: nothing here executes
anything on its own."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from .. import audit, validation as v
from ..auth import ActorContext
from ..errors import Conflict, Forbidden, InvalidTransition, NotFound, ValidationFailed
from ..security import permissions as perm
from ..util import new_id, utc_now
from .base import BaseService

TODO, IN_PROGRESS, BLOCKED, DONE, CANCELLED = "TODO", "IN_PROGRESS", "BLOCKED", "DONE", "CANCELLED"
STATUSES = (TODO, IN_PROGRESS, BLOCKED, DONE, CANCELLED)
TRANSITIONS: dict[str, frozenset[str]] = {
    TODO: frozenset({IN_PROGRESS, BLOCKED, DONE, CANCELLED}),
    IN_PROGRESS: frozenset({TODO, BLOCKED, DONE, CANCELLED}),
    BLOCKED: frozenset({TODO, IN_PROGRESS, CANCELLED}),
    DONE: frozenset({TODO}),
    CANCELLED: frozenset({TODO}),
}
NEEDS_DEPS_DONE = frozenset({IN_PROGRESS, DONE})
PROJECT_STATUSES = ("ACTIVE", "ON_HOLD", "DONE", "ARCHIVED")
_TASK_EDIT = ("title", "description", "priority", "due_at", "sensitivity", "project_id")
_PROJECT_EDIT = ("title", "description", "status", "due_at", "sensitivity")
MAX_DEPS = 50


def clean_due(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationFailed("due_at must be an ISO timestamp with timezone")
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValidationFailed("due_at must be an ISO timestamp with timezone") from None
    if d.tzinfo is None:
        raise ValidationFailed("due_at must be an ISO timestamp with timezone")
    return value


def clean_priority(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4:
        raise ValidationFailed("priority must be an integer 1 (urgent) .. 4 (low)")
    return value


def _desc(value: Any) -> str:
    return v.clean_content(value if value is not None else "", "description", 20_000)


def task_dict(r) -> dict[str, Any]:
    return {k: r[k] for k in (
        "id", "project_id", "title", "description", "status", "priority", "due_at", "sensitivity",
        "confirmation_status", "origin", "ai_source", "version", "created_by", "created_at",
        "updated_by", "updated_at", "completed_at")}


def project_dict(r) -> dict[str, Any]:
    return {k: r[k] for k in (
        "id", "title", "description", "status", "sensitivity", "due_at", "version", "created_by",
        "created_at", "updated_by", "updated_at")}


def _snapshot(r) -> str:
    return json.dumps({k: r[k] for k in ("title", "description", "priority", "due_at", "project_id", "sensitivity")},
                      ensure_ascii=False, separators=(",", ":"))


def _event(conn, row, event: str, ctx: ActorContext, frm=None, to=None, note=None) -> None:
    conn.execute(
        "INSERT INTO task_events (task_id, version, event, from_status, to_status, note, snapshot, actor_id, "
        "actor_type, session_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (row["id"], row["version"], event, frm, to, note, _snapshot(row), ctx.actor_id, ctx.actor_type,
         ctx.session_id, utc_now()))


def _task(conn, task_id: str, max_s: int):
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise NotFound()
    if row["sensitivity"] > max_s:
        raise Forbidden(reason="insufficient_clearance", masked=True)
    return row


def _project(conn, project_id: str, max_s: int):
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise NotFound()
    if row["sensitivity"] > max_s:
        raise Forbidden(reason="insufficient_clearance", masked=True)
    return row


def _check_project_ref(conn, project_id, max_s, task_sensitivity) -> None:
    if project_id is None:
        return
    if not isinstance(project_id, str):
        raise ValidationFailed("project_id must be a string")
    p = _project(conn, project_id, max_s)
    if p["status"] in ("DONE", "ARCHIVED"):
        raise InvalidTransition("Project is closed.", reason="project_closed")


def _reaches(conn, start: str, target: str) -> bool:
    """True if `target` is reachable from `start` through depends_on edges (cycle check)."""
    seen, stack = set(), [start]
    while stack:
        cur = stack.pop()
        if cur == target:
            return True
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(r[0] for r in conn.execute("SELECT depends_on FROM task_deps WHERE task_id = ?", (cur,)))
    return False


class TaskService(BaseService):
    # ---- projects ------------------------------------------------------------------------
    def create_project(self, ctx, *, title, description="", due_at=None, sensitivity=v.DEFAULT_SENSITIVITY):
        title, desc, due, sens = v.clean_title(title), _desc(description), clean_due(due_at), v.clean_sensitivity(sensitivity)
        with self._guard(ctx, "project.create", "project"):
            with self.db.write() as conn:
                if sens > perm.clearance(conn, ctx, "task", "write"):
                    raise Forbidden(reason="sensitivity_above_clearance")
                pid, now = new_id(), utc_now()
                conn.execute("INSERT INTO projects (id,title,description,status,sensitivity,due_at,version,created_by,"
                             "created_at,updated_by,updated_at) VALUES (?,?,?,'ACTIVE',?,?,1,?,?,?,?)",
                             (pid, title, desc, sens, due, ctx.actor_id, now, ctx.actor_id, now))
                audit.append(conn, ctx, "project.create", "project", pid, detail={"version": 1, "status": "ACTIVE"})
                return project_dict(conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())

    def get_project(self, ctx, project_id):
        with self._guard(ctx, "project.read", "project", project_id):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "task", "read")
                p = project_dict(_project(conn, project_id, max_s))
                counts = {s: 0 for s in STATUSES}
                for r in conn.execute("SELECT status, COUNT(*) n FROM tasks WHERE project_id=? AND sensitivity<=? GROUP BY status",
                                      (project_id, max_s)):
                    counts[r["status"]] = r["n"]
                p["task_counts"] = counts
                return p

    def list_projects(self, ctx, *, status=None, limit=None):
        limit = v.clean_limit(limit)
        if status is not None and status not in PROJECT_STATUSES:
            raise ValidationFailed("unknown status")
        with self._guard(ctx, "project.list", "project"):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "task", "read")
                sql, args = "SELECT * FROM projects WHERE sensitivity<=?", [max_s]
                if status:
                    sql += " AND status=?"; args.append(status)
                rows = conn.execute(sql + " ORDER BY seq DESC LIMIT ?", args + [limit]).fetchall()
                out = []
                for r in rows:
                    d = project_dict(r)
                    d["open_tasks"] = conn.execute(
                        "SELECT COUNT(*) FROM tasks WHERE project_id=? AND sensitivity<=? AND status NOT IN ('DONE','CANCELLED')",
                        (r["id"], max_s)).fetchone()[0]
                    out.append(d)
                return {"items": out}

    def update_project(self, ctx, project_id, *, expected_version, **changes):
        ev = v.clean_version(expected_version)
        if set(changes) - set(_PROJECT_EDIT):
            raise ValidationFailed("unknown or read-only field")
        cl = {"title": v.clean_title, "description": _desc, "due_at": clean_due, "sensitivity": v.clean_sensitivity}
        cleaned = {k: (cl[k](x) if k in cl else x) for k, x in changes.items()}
        if "status" in cleaned and cleaned["status"] not in PROJECT_STATUSES:
            raise ValidationFailed("unknown status")
        if not cleaned:
            raise ValidationFailed("no changes supplied")
        with self._guard(ctx, "project.update", "project", project_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "task", "write")
                row = _project(conn, project_id, max_s)
                if row["version"] != ev:
                    raise Conflict(current_version=row["version"])
                new = {k: row[k] for k in _PROJECT_EDIT}
                new.update(cleaned)
                if new["sensitivity"] > max_s:
                    raise Forbidden(reason="sensitivity_above_clearance")
                if ctx.actor_type == "AI" and new["sensitivity"] < row["sensitivity"]:
                    raise Forbidden(reason="ai_cannot_lower_sensitivity")
                cur = conn.execute("UPDATE projects SET title=?,description=?,status=?,due_at=?,sensitivity=?,version=version+1,"
                                   "updated_by=?,updated_at=? WHERE id=? AND version=?",
                                   (new["title"], new["description"], new["status"], new["due_at"], new["sensitivity"],
                                    ctx.actor_id, utc_now(), project_id, ev))
                if cur.rowcount != 1:
                    raise Conflict()
                row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
                audit.append(conn, ctx, "project.update", "project", project_id,
                             detail={"version": row["version"], "fields": sorted(cleaned), "status": row["status"]})
                return project_dict(row)

    # ---- tasks ---------------------------------------------------------------------------
    def create(self, ctx, *, title, description="", priority=3, due_at=None, project_id=None,
               sensitivity=v.DEFAULT_SENSITIVITY, origin="HUMAN", ai_source=None):
        title, desc, prio = v.clean_title(title), _desc(description), clean_priority(priority)
        due, sens = clean_due(due_at), v.clean_sensitivity(sensitivity)
        if origin not in ("HUMAN", "AI_SUGGESTED"):
            raise ValidationFailed("invalid origin")
        if ai_source is not None and (not isinstance(ai_source, str) or len(ai_source) > 160):
            raise ValidationFailed("invalid ai_source")
        # Server-controlled: an AI actor, or any AI-suggested origin, is always a proposal.
        proposed = ctx.actor_type == "AI" or origin == "AI_SUGGESTED"
        if ctx.actor_type == "AI":
            origin = "AI_SUGGESTED"
        with self._guard(ctx, "task.create", "task"):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "task", "write")
                if sens > max_s:
                    raise Forbidden(reason="sensitivity_above_clearance")
                _check_project_ref(conn, project_id, max_s, sens)
                tid, now = new_id(), utc_now()
                conf = "AI_PROPOSED" if proposed else "HUMAN_CONFIRMED"
                conn.execute(
                    "INSERT INTO tasks (id,project_id,title,description,status,priority,due_at,sensitivity,confirmation_status,"
                    "origin,ai_source,version,created_by,created_at,updated_by,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?)",
                    (tid, project_id, title, desc, TODO, prio, due, sens, conf, origin, ai_source,
                     ctx.actor_id, now, ctx.actor_id, now))
                row = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
                _event(conn, row, "CREATE", ctx, to=TODO)
                audit.append(conn, ctx, "task.create", "task", tid,
                             detail={"version": 1, "status": conf, "origin": origin, "priority": prio})
                return task_dict(row)

    def get(self, ctx, task_id):
        with self._guard(ctx, "task.read", "task", task_id):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "task", "read")
                d = task_dict(_task(conn, task_id, max_s))
                d["depends_on"] = [r[0] for r in conn.execute(
                    "SELECT d.depends_on FROM task_deps d JOIN tasks t ON t.id=d.depends_on WHERE d.task_id=? AND t.sensitivity<=?",
                    (task_id, max_s))]
                d["blocked_by"] = [r[0] for r in conn.execute(
                    "SELECT d.depends_on FROM task_deps d JOIN tasks t ON t.id=d.depends_on WHERE d.task_id=? AND t.status<>'DONE' AND t.sensitivity<=?",
                    (task_id, max_s))]
                return d

    def list(self, ctx, *, status=None, project_id=None, confirmation=None, limit=None, open_only=False):
        limit = v.clean_limit(limit)
        if status is not None and status not in STATUSES:
            raise ValidationFailed("unknown status")
        if confirmation is not None and confirmation not in ("HUMAN_CONFIRMED", "AI_PROPOSED"):
            raise ValidationFailed("unknown confirmation status")
        with self._guard(ctx, "task.list", "task"):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "task", "read")
                sql, args = "SELECT * FROM tasks WHERE sensitivity<=?", [max_s]
                for col, val in (("status", status), ("project_id", project_id), ("confirmation_status", confirmation)):
                    if val is not None:
                        sql += f" AND {col}=?"; args.append(val)
                if open_only:
                    sql += " AND status NOT IN ('DONE','CANCELLED')"
                rows = conn.execute(sql + " ORDER BY priority, COALESCE(due_at,'9999'), seq LIMIT ?", args + [limit]).fetchall()
                return {"items": [task_dict(r) for r in rows]}

    def update(self, ctx, task_id, *, expected_version, **changes):
        ev = v.clean_version(expected_version)
        if set(changes) - set(_TASK_EDIT):
            raise ValidationFailed("unknown or read-only field")
        cl = {"title": v.clean_title, "description": _desc, "priority": clean_priority, "due_at": clean_due,
              "sensitivity": v.clean_sensitivity}
        cleaned = {k: (cl[k](x) if k in cl else x) for k, x in changes.items()}
        if not cleaned:
            raise ValidationFailed("no changes supplied")
        with self._guard(ctx, "task.update", "task", task_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "task", "write")
                row = _task(conn, task_id, max_s)
                if row["version"] != ev:
                    raise Conflict(current_version=row["version"])
                if ctx.actor_type == "AI" and row["confirmation_status"] == "HUMAN_CONFIRMED":
                    raise Forbidden(reason="ai_cannot_modify_confirmed")
                new = {k: row[k] for k in _TASK_EDIT}
                new.update(cleaned)
                if new["sensitivity"] > max_s:
                    raise Forbidden(reason="sensitivity_above_clearance")
                if ctx.actor_type == "AI" and new["sensitivity"] < row["sensitivity"]:
                    raise Forbidden(reason="ai_cannot_lower_sensitivity")
                if "project_id" in cleaned:
                    _check_project_ref(conn, new["project_id"], max_s, new["sensitivity"])
                cur = conn.execute(
                    "UPDATE tasks SET title=?,description=?,priority=?,due_at=?,sensitivity=?,project_id=?,version=version+1,"
                    "updated_by=?,updated_at=? WHERE id=? AND version=?",
                    (new["title"], new["description"], new["priority"], new["due_at"], new["sensitivity"], new["project_id"],
                     ctx.actor_id, utc_now(), task_id, ev))
                if cur.rowcount != 1:
                    raise Conflict()
                row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
                _event(conn, row, "UPDATE", ctx)
                audit.append(conn, ctx, "task.update", "task", task_id,
                             detail={"version": row["version"], "fields": sorted(cleaned)})
                return task_dict(row)

    def transition(self, ctx, task_id, *, expected_version, to_status, note=None):
        ev = v.clean_version(expected_version)
        if to_status not in STATUSES:
            raise ValidationFailed("unknown status")
        note = v.clean_content(note, "note", v.MAX_NOTE) if note is not None else None
        with self._guard(ctx, "task.transition", "task", task_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "task", "write")
                row = _task(conn, task_id, max_s)
                if row["version"] != ev:
                    raise Conflict(current_version=row["version"])
                cur_status = row["status"]
                if to_status not in TRANSITIONS[cur_status]:
                    raise InvalidTransition(reason="illegal_transition", current_status=cur_status)
                if row["confirmation_status"] != "HUMAN_CONFIRMED" and to_status not in (CANCELLED, TODO):
                    raise InvalidTransition("Unconfirmed AI-suggested tasks must be confirmed by a human first.",
                                            reason="unconfirmed")
                if ctx.actor_type == "AI" and row["confirmation_status"] == "HUMAN_CONFIRMED" and to_status in (DONE, CANCELLED):
                    raise Forbidden(reason="human_required")
                if to_status in NEEDS_DEPS_DONE:
                    open_deps = conn.execute(
                        "SELECT COUNT(*) FROM task_deps d JOIN tasks t ON t.id=d.depends_on WHERE d.task_id=? AND t.status<>'DONE'",
                        (task_id,)).fetchone()[0]
                    if open_deps:
                        raise InvalidTransition("Open dependencies.", reason="dependencies_open", open=open_deps)
                now = utc_now()
                done_at = now if to_status == DONE else None
                cur = conn.execute("UPDATE tasks SET status=?,version=version+1,updated_by=?,updated_at=?,completed_at=? "
                                   "WHERE id=? AND version=? AND status=?",
                                   (to_status, ctx.actor_id, now, done_at, task_id, ev, cur_status))
                if cur.rowcount != 1:
                    raise Conflict()
                row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
                _event(conn, row, "STATUS", ctx, cur_status, to_status, note)
                audit.append(conn, ctx, "task.transition", "task", task_id,
                             detail={"version": row["version"], "from": cur_status, "to": to_status})
                return task_dict(row)

    def confirm(self, ctx, task_id, *, expected_version, accept=True, note=None):
        """Human decision on an AI-suggested task: accept -> HUMAN_CONFIRMED; reject -> CANCELLED."""
        ev = v.clean_version(expected_version)
        note = v.clean_content(note, "note", v.MAX_NOTE) if note is not None else None
        with self._guard(ctx, "task.confirm", "task", task_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "task", "confirm")
                row = _task(conn, task_id, max_s)
                if row["version"] != ev:
                    raise Conflict(current_version=row["version"])
                if row["confirmation_status"] != "AI_PROPOSED":
                    raise InvalidTransition("Task is not awaiting confirmation.", reason="not_proposed")
                now = utc_now()
                if accept:
                    conn.execute("UPDATE tasks SET confirmation_status='HUMAN_CONFIRMED',version=version+1,updated_by=?,updated_at=? WHERE id=? AND version=?",
                                 (ctx.actor_id, now, task_id, ev))
                else:
                    conn.execute("UPDATE tasks SET status='CANCELLED',version=version+1,updated_by=?,updated_at=? WHERE id=? AND version=?",
                                 (ctx.actor_id, now, task_id, ev))
                row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
                _event(conn, row, "CONFIRM" if accept else "REJECT", ctx, None, row["status"], note)
                audit.append(conn, ctx, "task.confirm" if accept else "task.reject", "task", task_id,
                             detail={"version": row["version"], "status": row["confirmation_status"]})
                return task_dict(row)

    def add_dependency(self, ctx, task_id, *, depends_on):
        if not isinstance(depends_on, str) or depends_on == task_id:
            raise ValidationFailed("invalid dependency")
        with self._guard(ctx, "task.dependency", "task", task_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "task", "write")
                row = _task(conn, task_id, max_s)
                _task(conn, depends_on, max_s)
                if ctx.actor_type == "AI" and row["confirmation_status"] == "HUMAN_CONFIRMED":
                    raise Forbidden(reason="ai_cannot_modify_confirmed")
                if conn.execute("SELECT COUNT(*) FROM task_deps WHERE task_id=?", (task_id,)).fetchone()[0] >= MAX_DEPS:
                    raise ValidationFailed("too many dependencies")
                if _reaches(conn, depends_on, task_id):
                    raise InvalidTransition("Dependency cycle.", reason="cycle")
                changed = conn.execute("INSERT OR IGNORE INTO task_deps (task_id,depends_on,created_by,created_at) VALUES (?,?,?,?)",
                             (task_id, depends_on, ctx.actor_id, utc_now()))
                if changed.rowcount:
                    conn.execute("UPDATE tasks SET version=version+1,updated_by=?,updated_at=? WHERE id=?",(ctx.actor_id,utc_now(),task_id))
                    row = _task(conn, task_id, max_s)
                    _event(conn, row, "DEPENDENCY", ctx, note="add")
                audit.append(conn, ctx, "task.dependency.add", "task", task_id, detail={"count": 1})
        return self.get(ctx, task_id)

    def remove_dependency(self, ctx, task_id, *, depends_on):
        with self._guard(ctx, "task.dependency", "task", task_id):
            with self.db.write() as conn:
                max_s = perm.clearance(conn, ctx, "task", "write")
                row = _task(conn, task_id, max_s)
                if ctx.actor_type == "AI":
                    raise Forbidden(reason="human_required")
                changed = conn.execute("DELETE FROM task_deps WHERE task_id=? AND depends_on=?", (task_id, depends_on))
                if changed.rowcount:
                    conn.execute("UPDATE tasks SET version=version+1,updated_by=?,updated_at=? WHERE id=?",(ctx.actor_id,utc_now(),task_id))
                    row = _task(conn, task_id, max_s)
                    _event(conn, row, "DEPENDENCY", ctx, note="remove")
                audit.append(conn, ctx, "task.dependency.remove", "task", task_id, detail={"count": 1})
        return self.get(ctx, task_id)

    def history(self, ctx, task_id):
        with self._guard(ctx, "task.history", "task", task_id):
            with self.db.read() as conn:
                max_s = perm.clearance(conn, ctx, "task", "read")
                _task(conn, task_id, max_s)
                rows = conn.execute("SELECT * FROM task_events WHERE task_id=? ORDER BY seq", (task_id,)).fetchall()
                return [{**{k: r[k] for k in ("version", "event", "from_status", "to_status", "note", "actor_id",
                                              "actor_type", "session_id", "created_at")},
                         "snapshot": json.loads(r["snapshot"])} for r in rows]
