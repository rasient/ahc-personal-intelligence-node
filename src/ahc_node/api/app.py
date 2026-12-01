# NOTE: no `from __future__ import annotations`: FastAPI inspects the handler annotations at runtime.
import logging
import re
import sqlite3
import threading
import time
import uuid
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, Path as PathParam, Query, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from .. import __version__, audit
from ..auth import ActorContext, anonymous_context, authenticate
from ..config import Settings, load_settings
from ..errors import AHCError, AuthenticationFailed, Conflict, Forbidden, InvalidTransition
from ..node import Node
from ..security.transport import valid_host, Bucket
from ..security.anchor import checkpoint
from ..errors import ConfigError
from ..config import is_loopback
from starlette.concurrency import run_in_threadpool
from . import schemas as s
from ..ui import mount_ui

log = logging.getLogger("ahc.api")

SESSION_RE = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")
IdPath = Annotated[str, PathParam(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]
WordPath = Annotated[str, PathParam(pattern=r"^[a-z_]{1,32}$")]


def create_app(settings: Settings | None = None, node: Node | None = None) -> FastAPI:
    settings = settings or load_settings()
    if not is_loopback(settings.host):
        raise ConfigError("Remote API access is disabled in this release (loopback only).")
    node = node or Node(settings)
    node.initialize()  # applies pending migrations; does NOT create the owner (see `ahc-node init`)

    checkpoint(node.db)
    # 0.4.0: interactive docs / schema endpoints are not exposed (smaller unauthenticated surface).
    app = FastAPI(title="AHC Personal Intelligence Node", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    allowed_hosts = {h.lower() for h in settings.allowed_hosts}
    bucket = Bucket()
    denial_bucket = Bucket()

    # ---- transport hardening -------------------------------------------------------------
    @app.middleware("http")
    async def transport_guard(request: Request, call_next):
        values = [v for k,v in request.scope["headers"] if k.lower() == b"host"]
        if not valid_host(values, allowed_hosts, settings.port):
            if denial_bucket.take("host", 5):
                await run_in_threadpool(audit.record_denial, node.db, anonymous_context(uuid.uuid4().hex), "transport.host", None, None, "invalid_host")
            return JSONResponse({"error": "invalid_host"}, status_code=400)
        key = (request.client.host if request.client else "unknown", request.method in ("GET", "HEAD"))
        # 0.1.3: static UI shell files (/ui/...) carry no data; they must not eat the API rate budget.
        is_static_ui = request.method in ("GET", "HEAD") and (request.url.path == "/ui" or request.url.path.startswith("/ui/"))
        if not is_static_ui and not bucket.take(key, 120 if key[1] else 60):
            if denial_bucket.take("rate", 5):
                await run_in_threadpool(audit.record_denial, node.db, anonymous_context(uuid.uuid4().hex), "transport.rate", None, None, "rate_limit")
            return JSONResponse({"error": "rate_limit"}, status_code=429, headers={"Retry-After": "1"})
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    from ..security.body_limit import BodyLimit
    app.add_middleware(BodyLimit)

    mount_ui(app)  # 0.1.3: same-origin web UI; adds no data endpoint

    # ---- errors ---------------------------------------------------------------------------
    @app.exception_handler(AHCError)
    async def ahc_error(request: Request, exc: AHCError):
        body = {"error": exc.code, "message": exc.message if exc.expose_message else exc.public_message}
        if isinstance(exc, (Forbidden, InvalidTransition)):
            body["reason"] = exc.reason  # a short code, never user content
        if isinstance(exc, (Conflict, InvalidTransition)):
            body.update({k: v for k, v in exc.extra.items() if isinstance(v, (int, str))})
        headers = {"WWW-Authenticate": "Bearer"} if exc.http_status == 401 else None
        return JSONResponse(body, status_code=exc.http_status, headers=headers)

    @app.exception_handler(sqlite3.OperationalError)
    async def db_busy(request: Request, exc: sqlite3.OperationalError):
        log.warning("database error: %s", exc.__class__.__name__)
        return JSONResponse({"error": "database_busy", "message": "Try again."}, status_code=503)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        log.error("unhandled error: %s", type(exc).__name__)  # local log only; the client gets nothing specific
        return JSONResponse({"error": "internal_error", "message": "Internal error."}, status_code=500)

    # ---- authentication ------------------------------------------------------------------
    last_auth_audit = [0.0]
    auth_lock = threading.Lock()

    def get_session(request: Request) -> str:
        raw = request.headers.get("x-ahc-session", "")
        return raw if SESSION_RE.match(raw) else uuid.uuid4().hex

    def get_ctx(authorization: str | None = Header(default=None),
                session_id: str = Depends(get_session)) -> ActorContext:
        token = None
        if authorization:
            scheme, _, value = authorization.partition(" ")
            if scheme.lower() == "bearer":
                token = value.strip()
        try:
            return authenticate(node.db, token, session_id)
        except AuthenticationFailed:
            with auth_lock:  # rate-limited so unauthenticated noise cannot grow the audit log unboundedly
                now = time.monotonic()
                should_audit = now - last_auth_audit[0] >= 1.0
                if should_audit:
                    last_auth_audit[0] = now
            if should_audit:
                audit.record_denial(node.db, anonymous_context(session_id), "auth.failed", None, None,
                                    "invalid_credentials", outcome="AUTH_FAILED")
            raise

    Ctx = Annotated[ActorContext, Depends(get_ctx)]

    # ---- public -----------------------------------------------------------------------------
    @app.get("/v1/health")
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/v1/capabilities")
    def platform_capabilities(ctx: Ctx):
        if ctx.actor_id != "owner" or ctx.actor_type != "HUMAN":
            raise Forbidden("owner_required")
        from ..platform_adapter import capabilities
        return capabilities()

    @app.get("/v1/whoami")
    def whoami(ctx: Ctx):
        return node.admin.whoami(ctx)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        return JSONResponse({"error":"validation_error"}, status_code=422)

    class PurgeBody(BaseModel):
        model_config = ConfigDict(extra="forbid")
        expected_version: int
        confirmation: str

    @app.post("/v1/import/memories")
    def import_memories(body: dict, ctx: Ctx):
        return node.lifecycle.import_memories(ctx, body)

    @app.post("/v1/memories/{memory_id}/purge")
    def purge_memory(memory_id: IdPath, body: PurgeBody, ctx: Ctx):
        return node.lifecycle.purge(ctx, memory_id, **body.model_dump())

    # ---- memory ---------------------------------------------------------------------------
    @app.post("/v1/memories", status_code=201)
    def create_memory(body: s.MemoryCreate, ctx: Ctx):
        return node.memory.create(ctx, **body.model_dump())

    @app.get("/v1/memories")
    def list_memories(ctx: Ctx, limit: int = Query(50, ge=1, le=100), cursor: int = Query(0, ge=0),
                      category: str | None = Query(None, max_length=64)):
        return node.memory.list(ctx, category=category, limit=limit, after_seq=cursor)

    @app.get("/v1/memories/{memory_id}")
    def get_memory(memory_id: IdPath, ctx: Ctx):
        return node.memory.get(ctx, memory_id)

    @app.patch("/v1/memories/{memory_id}")
    def update_memory(memory_id: IdPath, body: s.MemoryUpdate, ctx: Ctx):
        fields = body.model_dump(exclude_unset=True)
        expected = fields.pop("expected_version")
        return node.memory.update(ctx, memory_id, expected_version=expected, **fields)

    @app.post("/v1/memories/{memory_id}/confirm")
    def confirm_memory(memory_id: IdPath, body: s.VersionOnly, ctx: Ctx):
        return node.memory.confirm(ctx, memory_id, expected_version=body.expected_version)

    @app.delete("/v1/memories/{memory_id}")
    def delete_memory(memory_id: IdPath, ctx: Ctx, expected_version: int = Query(ge=1)):
        return node.memory.delete(ctx, memory_id, expected_version=expected_version)

    @app.get("/v1/memories/{memory_id}/versions")
    def memory_versions(memory_id: IdPath, ctx: Ctx):
        return node.memory.versions(ctx, memory_id)

    # ---- search (POST variant keeps query text out of URLs, logs and proxies) -----------------
    @app.get("/v1/search")
    def search_get(ctx: Ctx, q: str = Query(min_length=1, max_length=200), limit: int = Query(20, ge=1, le=100),
                   category: str | None = Query(None, max_length=64)):
        return node.memory.search(ctx, q, limit=limit, category=category)

    @app.post("/v1/search")
    def search_post(body: s.SearchBody, ctx: Ctx):
        return node.memory.search(ctx, body.q, limit=body.limit, category=body.category)

    # ---- decisions -------------------------------------------------------------------------
    @app.post("/v1/decisions", status_code=201)
    def create_decision(body: s.DecisionCreate, ctx: Ctx):
        return node.decisions.create(ctx, **body.model_dump())

    @app.get("/v1/decisions")
    def list_decisions(ctx: Ctx, status: s.DecisionStatus | None = Query(None),
                       limit: int = Query(50, ge=1, le=100), cursor: int = Query(0, ge=0)):
        return node.decisions.list(ctx, status=status, limit=limit, after_seq=cursor)

    @app.get("/v1/decisions/{decision_id}")
    def get_decision(decision_id: IdPath, ctx: Ctx):
        return node.decisions.get(ctx, decision_id)

    @app.patch("/v1/decisions/{decision_id}")
    def update_decision(decision_id: IdPath, body: s.DecisionUpdate, ctx: Ctx):
        fields = body.model_dump(exclude_unset=True)
        expected = fields.pop("expected_version")
        return node.decisions.update(ctx, decision_id, expected_version=expected, **fields)

    @app.post("/v1/decisions/{decision_id}/transition")
    def transition_decision(decision_id: IdPath, body: s.DecisionTransition, ctx: Ctx):
        return node.decisions.transition(ctx, decision_id, expected_version=body.expected_version,
                                         to_status=body.to_status, note=body.note)

    @app.get("/v1/decisions/{decision_id}/versions")
    def decision_versions(decision_id: IdPath, ctx: Ctx):
        return node.decisions.versions(ctx, decision_id)

    # ---- 0.4.0 personal intelligence ---------------------------------------------------------
    @app.get("/v1/dashboard")
    def dashboard(ctx: Ctx):
        return node.dashboard.build(ctx)

    @app.post("/v1/projects", status_code=201)
    def create_project(body: s.ProjectCreate, ctx: Ctx):
        return node.tasks.create_project(ctx, **body.model_dump())

    @app.get("/v1/projects")
    def list_projects(ctx: Ctx, status: s.ProjectStatus | None = Query(None), limit: int = Query(50, ge=1, le=100)):
        return node.tasks.list_projects(ctx, status=status, limit=limit)

    @app.get("/v1/projects/{project_id}")
    def get_project(project_id: IdPath, ctx: Ctx):
        return node.tasks.get_project(ctx, project_id)

    @app.patch("/v1/projects/{project_id}")
    def update_project(project_id: IdPath, body: s.ProjectUpdate, ctx: Ctx):
        f = body.model_dump(exclude_unset=True)
        return node.tasks.update_project(ctx, project_id, expected_version=f.pop("expected_version"), **f)

    @app.post("/v1/tasks", status_code=201)
    def create_task(body: s.TaskCreate, ctx: Ctx):
        return node.tasks.create(ctx, **body.model_dump())

    @app.get("/v1/tasks")
    def list_tasks(ctx: Ctx, status: s.TaskStatus | None = Query(None), project_id: str | None = Query(None, max_length=64),
                   confirmation: Literal["HUMAN_CONFIRMED", "AI_PROPOSED"] | None = Query(None),
                   open_only: bool = Query(False), limit: int = Query(50, ge=1, le=100)):
        return node.tasks.list(ctx, status=status, project_id=project_id, confirmation=confirmation, open_only=open_only, limit=limit)

    @app.get("/v1/tasks/{task_id}")
    def get_task(task_id: IdPath, ctx: Ctx):
        return node.tasks.get(ctx, task_id)

    @app.patch("/v1/tasks/{task_id}")
    def update_task(task_id: IdPath, body: s.TaskUpdate, ctx: Ctx):
        f = body.model_dump(exclude_unset=True)
        return node.tasks.update(ctx, task_id, expected_version=f.pop("expected_version"), **f)

    @app.post("/v1/tasks/{task_id}/transition")
    def transition_task(task_id: IdPath, body: s.TaskTransition, ctx: Ctx):
        return node.tasks.transition(ctx, task_id, expected_version=body.expected_version, to_status=body.to_status, note=body.note)

    @app.post("/v1/tasks/{task_id}/confirm")
    def confirm_task(task_id: IdPath, body: s.TaskConfirm, ctx: Ctx):
        return node.tasks.confirm(ctx, task_id, expected_version=body.expected_version, accept=body.accept, note=body.note)

    @app.post("/v1/tasks/{task_id}/dependencies")
    def add_task_dependency(task_id: IdPath, body: s.DependencyBody, ctx: Ctx):
        return node.tasks.add_dependency(ctx, task_id, depends_on=body.depends_on)

    @app.delete("/v1/tasks/{task_id}/dependencies/{other_id}")
    def remove_task_dependency(task_id: IdPath, other_id: IdPath, ctx: Ctx):
        return node.tasks.remove_dependency(ctx, task_id, depends_on=other_id)

    @app.get("/v1/tasks/{task_id}/history")
    def task_history(task_id: IdPath, ctx: Ctx):
        return node.tasks.history(ctx, task_id)

    @app.post("/v1/links", status_code=201)
    def create_link(body: s.LinkCreate, ctx: Ctx):
        return node.links.create(ctx, **body.model_dump())

    @app.get("/v1/links/{kind}/{record_id}")
    def record_links(kind: WordPath, record_id: IdPath, ctx: Ctx):
        return node.links.for_record(ctx, kind, record_id)

    @app.delete("/v1/links/{link_id}")
    def revoke_link(link_id: IdPath, ctx: Ctx):
        return node.links.revoke(ctx, link_id)

    @app.get("/v1/contradictions")
    def contradictions(ctx: Ctx, memory_id: str | None = Query(None, max_length=64)):
        return node.contradictions.scan(ctx, memory_id=memory_id)

    @app.get("/v1/decisions/{decision_id}/intelligence")
    def decision_intelligence(decision_id: IdPath, ctx: Ctx):
        return node.decision_intel.intelligence(ctx, decision_id)

    @app.post("/v1/decisions/{decision_id}/options", status_code=201)
    def add_decision_option(decision_id: IdPath, body: s.OptionCreate, ctx: Ctx):
        return node.decision_intel.add_option(ctx, decision_id, **body.model_dump())

    @app.post("/v1/decisions/{decision_id}/reviews", status_code=201)
    def add_decision_review(decision_id: IdPath, body: s.ReviewCreate, ctx: Ctx):
        return node.decision_intel.add_review(ctx, decision_id, **body.model_dump())

    @app.post("/v1/decisions/{decision_id}/reviews/{review_id}/acknowledge")
    def ack_decision_review(decision_id: IdPath, review_id: IdPath, ctx: Ctx):
        return node.decision_intel.acknowledge_review(ctx, decision_id, review_id)

    @app.put("/v1/decisions/{decision_id}/followup")
    def decision_followup(decision_id: IdPath, body: s.FollowupBody, ctx: Ctx):
        return node.decision_intel.set_followup(ctx, decision_id, review_due_at=body.review_due_at)

    from .. import workflows

    @app.post("/v1/workflows/derive", status_code=201)
    def wf_derive(body: s.DeriveBody, ctx: Ctx):
        return workflows.derive(node, ctx, **body.model_dump())

    @app.post("/v1/workflows/decisions/{decision_id}/delegate-review")
    def wf_delegate_review(decision_id: IdPath, body: s.DelegateReview, ctx: Ctx):
        return workflows.delegate_decision_review(node, ctx, decision_id, {k: a.model_dump() for k, a in body.agents.items()})

    @app.post("/v1/workflows/suggest-tasks", status_code=201)
    def wf_suggest_tasks(body: s.SuggestTasks, ctx: Ctx):
        return workflows.suggest_tasks(node, ctx, **body.model_dump())

    # ---- audit / export / backup -------------------------------------------------------------
    @app.get("/v1/audit")
    def audit_list(ctx: Ctx, after_seq: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)):
        return node.audit.list(ctx, after_seq=after_seq, limit=limit)

    @app.get("/v1/audit/verify")
    def audit_verify(ctx: Ctx):
        return node.audit.verify(ctx)

    @app.get("/v1/export")
    def export(ctx: Ctx):
        doc = node.export.export(ctx)
        return doc

    @app.post("/v1/admin/backup", status_code=201)
    def backup(ctx: Ctx):
        return node.backups.create(ctx)

    # ---- admin: actors and grants (HUMAN + admin:manage only) -----------------------------------
    @app.post("/v1/admin/actors", status_code=201)
    def create_actor(body: s.ActorCreate, ctx: Ctx):
        return node.admin.create_actor(ctx, name=body.name, actor_type=body.actor_type)

    @app.get("/v1/admin/actors")
    def list_actors(ctx: Ctx):
        return node.admin.list_actors(ctx)

    @app.put("/v1/admin/actors/{actor_id}/grants")
    def set_grant(actor_id: IdPath, body: s.GrantSet, ctx: Ctx):
        return node.admin.set_grant(ctx, actor_id, body.resource, body.action, body.max_sensitivity)

    @app.delete("/v1/admin/actors/{actor_id}/grants/{resource}/{action}")
    def revoke_grant(actor_id: IdPath, resource: WordPath, action: WordPath, ctx: Ctx):
        return node.admin.revoke_grant(ctx, actor_id, resource, action)

    @app.post("/v1/admin/actors/{actor_id}/disable")
    def disable_actor(actor_id: IdPath, ctx: Ctx):
        return node.admin.disable_actor(ctx, actor_id)

    @app.post("/v1/admin/actors/{actor_id}/rotate-token")
    def rotate_token(actor_id: IdPath, ctx: Ctx):
        return node.admin.rotate_token(ctx, actor_id)

    @app.post("/v1/admin/actors/{actor_id}/revoke-tokens")
    def revoke_tokens(actor_id: IdPath, ctx: Ctx):
        return node.admin.revoke_tokens(ctx, actor_id)

    from ..ai import chat

    class ChatBody(BaseModel):
        model_config = ConfigDict(extra="forbid")
        provider: str = Field(max_length=32)
        model: str = Field(max_length=120)
        prompt: str = Field(min_length=1, max_length=8000)
        use_memory: StrictBool = False
        allow_external: StrictBool = False
        history: list[dict[str, str]] = Field(default_factory=list, max_length=12)
        semantic_search: StrictBool = False

    @app.post("/v1/ai/chat")
    def ai_chat(body: ChatBody, ctx: Ctx):
        return chat(node, ctx, **body.model_dump())

    from ..conversation import proposal

    class ProposalBody(BaseModel):
        model_config = ConfigDict(extra="forbid")
        kind: str = Field(max_length=10)
        title: str = Field(min_length=1,max_length=200)
        content: str = Field(min_length=1,max_length=32000)

    @app.post("/v1/ai/proposals", status_code=201)
    def ai_proposal(body: ProposalBody, ctx: Ctx):
        return proposal(node,ctx,**body.model_dump())

    from ..orchestration import orchestrate

    class AgentSpec(BaseModel):
        model_config = ConfigDict(extra="forbid")
        provider: str = Field(max_length=32)
        model: str = Field(max_length=120)

    class OrchestrationBody(BaseModel):
        model_config = ConfigDict(extra="forbid")
        task: str = Field(min_length=1, max_length=8000)
        agents: dict[str, AgentSpec] = Field(min_length=3, max_length=3)

    @app.post("/v1/ai/orchestrate")
    def ai_orchestrate(body: OrchestrationBody, ctx: Ctx):
        return orchestrate(node, ctx, **body.model_dump())

    from ..distributed import Distributed
    sync = Distributed(node.db)

    @app.post("/v1/devices/network-send")
    def device_network_send(body: dict, ctx: Ctx):
        from ..connected import send
        return send(node.db, ctx, body)

    @app.get("/v1/devices/peers")
    def device_peers(ctx: Ctx):
        return sync.peers(ctx)

    @app.post("/v1/devices/retire-vault")
    def device_retire_vault(body: dict, ctx: Ctx):
        return sync.retire_vault(ctx, body.get("confirmation"))

    @app.post("/v1/devices/rotate-vault")
    def device_rotate_vault(body: dict, ctx: Ctx):
        return sync.rotate_vault(ctx, body.get("confirmation"))

    @app.post("/v1/devices/rotate")
    def device_rotate(body: dict, ctx: Ctx):
        return sync.rotate(ctx, body.get("confirmation"))

    @app.post("/v1/devices/purge")
    def device_purge(body: dict, ctx: Ctx):
        return sync.purge(ctx, body.get("message"), body.get("confirmation"))

    @app.post("/v1/devices/identity")
    def device_identity(ctx: Ctx):
        return sync.identify(ctx)

    @app.post("/v1/devices/pair")
    def device_pair(body: dict, ctx: Ctx):
        return sync.pair(ctx, body.get("card"), body.get("confirmation"))

    @app.post("/v1/devices/revoke")
    def device_revoke(body: dict, ctx: Ctx):
        return sync.revoke(ctx, body.get("peer"))

    @app.post("/v1/devices/send")
    def device_send(body: dict, ctx: Ctx):
        return sync.send(ctx, body.get("peer"), body.get("memory"), body.get("confirmation"))

    @app.post("/v1/devices/bundle-send")
    def bundle_send(body: dict, ctx: Ctx):
        return sync.bundle_send(ctx, body.get("peer"), body.get("selection"), body.get("confirmation"))

    @app.post("/v1/devices/receive")
    def device_receive(body: dict, ctx: Ctx):
        return sync.receive(ctx, body)

    @app.get("/v1/devices/inbox")
    def device_inbox(ctx: Ctx):
        return sync.inbox(ctx)

    @app.post("/v1/devices/resolve")
    def device_resolve(body: dict, ctx: Ctx):
        return sync.resolve(ctx, body.get("message"), body.get("action"), body.get("confirmation"))

    return app
