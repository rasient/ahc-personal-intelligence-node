# NOTE: no `from __future__ import annotations` here: Pydantic/FastAPI resolve these annotations at runtime.
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .. import validation as v


class Strict(BaseModel):
    # extra="forbid": a client (human or AI) cannot smuggle in server-controlled fields such as
    # confirmation_status, governance_class, decision_class (requirements 4 and 5).
    model_config = ConfigDict(extra="forbid")


class MemoryCreate(Strict):
    memory_type: Literal["HUMAN_CLAIM", "AI_INFERENCE", "VERIFIED_FACT"] | None = None
    source: str | None = None
    provenance: dict | None = None
    confidence: float | None = None
    valid_from: str | None = None
    valid_until: str | None = None

    title: str = Field(min_length=1, max_length=v.MAX_TITLE)
    content: str = Field(max_length=v.MAX_CONTENT)
    category: str = Field(min_length=1, max_length=v.MAX_CATEGORY)
    tags: list[str] = Field(default_factory=list, max_length=v.MAX_TAGS)
    sensitivity: int = Field(default=v.DEFAULT_SENSITIVITY, ge=0, le=3)


class MemoryUpdate(Strict):
    memory_type: Literal["HUMAN_CLAIM", "AI_INFERENCE", "VERIFIED_FACT"] | None = None
    source: str | None = None
    provenance: dict | None = None
    confidence: float | None = None
    valid_from: str | None = None
    valid_until: str | None = None

    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, max_length=v.MAX_TITLE)
    content: str | None = Field(default=None, max_length=v.MAX_CONTENT)
    category: str | None = Field(default=None, max_length=v.MAX_CATEGORY)
    tags: list[str] | None = Field(default=None, max_length=v.MAX_TAGS)
    sensitivity: int | None = Field(default=None, ge=0, le=3)


class VersionOnly(Strict):
    expected_version: int = Field(ge=1)


class SearchBody(Strict):
    q: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=20, ge=1, le=v.MAX_LIMIT)
    category: str | None = Field(default=None, max_length=v.MAX_CATEGORY)


DecisionClass = Literal["AUTONOMOUS_ALLOWED", "HUMAN_REQUIRED", "CONSTITUTIONAL"]
DecisionStatus = Literal["PROPOSED", "APPROVED", "REJECTED", "WITHDRAWN", "REVOKED"]


class DecisionCreate(Strict):
    title: str = Field(min_length=1, max_length=v.MAX_TITLE)
    rationale: str = Field(min_length=1, max_length=v.MAX_CONTENT)
    category: str = Field(min_length=1, max_length=v.MAX_CATEGORY)
    sensitivity: int = Field(default=v.DEFAULT_SENSITIVITY, ge=0, le=3)
    requested_class: DecisionClass | None = None  # advisory only; the server may raise, never lower


class DecisionUpdate(Strict):
    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, max_length=v.MAX_TITLE)
    rationale: str | None = Field(default=None, max_length=v.MAX_CONTENT)
    category: str | None = Field(default=None, max_length=v.MAX_CATEGORY)
    sensitivity: int | None = Field(default=None, ge=0, le=3)
    requested_class: DecisionClass | None = None


class DecisionTransition(Strict):
    expected_version: int = Field(ge=1)
    to_status: DecisionStatus
    note: str | None = Field(default=None, max_length=v.MAX_NOTE)


class ActorCreate(Strict):
    name: str = Field(min_length=1, max_length=v.MAX_NAME)
    actor_type: Literal["HUMAN", "AI"]


class GrantSet(Strict):
    resource: str = Field(min_length=1, max_length=32)
    action: str = Field(min_length=1, max_length=32)
    max_sensitivity: int = Field(ge=0, le=3)


# ---- 0.4.0 Personal Intelligence -------------------------------------------------------------
TaskStatus = Literal["TODO", "IN_PROGRESS", "BLOCKED", "DONE", "CANCELLED"]
ProjectStatus = Literal["ACTIVE", "ON_HOLD", "DONE", "ARCHIVED"]
LinkKind = Literal["memory", "task", "decision", "project", "conversation"]
LinkRelation = Literal["source", "evidence", "relates", "derived_from", "contradicts", "supersedes"]


class ProjectCreate(Strict):
    title: str = Field(min_length=1, max_length=v.MAX_TITLE)
    description: str = Field(default="", max_length=20000)
    due_at: str | None = Field(default=None, max_length=40)
    sensitivity: int = Field(default=v.DEFAULT_SENSITIVITY, ge=0, le=3)


class ProjectUpdate(Strict):
    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=v.MAX_TITLE)
    description: str | None = Field(default=None, max_length=20000)
    status: ProjectStatus | None = None
    due_at: str | None = Field(default=None, max_length=40)
    sensitivity: int | None = Field(default=None, ge=0, le=3)


class TaskCreate(Strict):
    title: str = Field(min_length=1, max_length=v.MAX_TITLE)
    description: str = Field(default="", max_length=20000)
    priority: int = Field(default=3, ge=1, le=4)
    due_at: str | None = Field(default=None, max_length=40)
    project_id: str | None = Field(default=None, max_length=64)
    sensitivity: int = Field(default=v.DEFAULT_SENSITIVITY, ge=0, le=3)


class TaskUpdate(Strict):
    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=v.MAX_TITLE)
    description: str | None = Field(default=None, max_length=20000)
    priority: int | None = Field(default=None, ge=1, le=4)
    due_at: str | None = Field(default=None, max_length=40)
    project_id: str | None = Field(default=None, max_length=64)
    sensitivity: int | None = Field(default=None, ge=0, le=3)


class TaskTransition(Strict):
    expected_version: int = Field(ge=1)
    to_status: TaskStatus
    note: str | None = Field(default=None, max_length=v.MAX_NOTE)


class TaskConfirm(Strict):
    expected_version: int = Field(ge=1)
    accept: bool = True
    note: str | None = Field(default=None, max_length=v.MAX_NOTE)


class DependencyBody(Strict):
    depends_on: str = Field(min_length=1, max_length=64)


class LinkCreate(Strict):
    src_kind: LinkKind
    src_id: str = Field(min_length=1, max_length=64)
    dst_kind: LinkKind
    dst_id: str = Field(min_length=1, max_length=64)
    relation: LinkRelation
    note: str | None = Field(default=None, max_length=500)


class OptionCreate(Strict):
    title: str = Field(min_length=1, max_length=v.MAX_TITLE)
    pros: str = Field(default="", max_length=5000)
    cons: str = Field(default="", max_length=5000)


class ReviewCreate(Strict):
    verdict: Literal["AGREE", "CONCERNS", "DISAGREE", "UNSPECIFIED"]
    content: str = Field(min_length=1, max_length=20000)
    kind: Literal["HUMAN", "AI", "RETROSPECTIVE"] | None = None


class FollowupBody(Strict):
    review_due_at: str = Field(min_length=1, max_length=40)


class DeriveBody(Strict):
    src_kind: Literal["memory", "decision"]
    src_id: str = Field(min_length=1, max_length=64)
    dst_kind: Literal["task", "decision"]
    title: str | None = Field(default=None, min_length=1, max_length=v.MAX_TITLE)
    priority: int = Field(default=3, ge=1, le=4)
    due_at: str | None = Field(default=None, max_length=40)
    project_id: str | None = Field(default=None, max_length=64)


class LocalAgent(Strict):
    provider: str = Field(max_length=32)
    model: str = Field(max_length=120)


class DelegateReview(Strict):
    agents: dict[str, LocalAgent] = Field(min_length=3, max_length=3)


class SuggestTasks(Strict):
    source_kind: Literal["memory", "decision"]
    source_id: str = Field(min_length=1, max_length=64)
    provider: str = Field(max_length=32)
    model: str = Field(max_length=120)
    project_id: str | None = Field(default=None, max_length=64)
