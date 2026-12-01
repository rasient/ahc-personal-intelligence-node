# AHC Personal Intelligence Node 0.4.0 – Architecture

0.4.0 integrates the existing components (memory, Decision Registry, local AI gateway, orchestration, device sync, audit) into one
personal-intelligence workflow. **No existing component was rewritten**; migrations 0001–0008 are byte-identical to 0.3.4.

## Layers

```
 Browser UI (vanilla ES modules, PWA, HU/EN, light/dark)      <- no business logic, no innerHTML, token in memory only
        │  same-origin /v1 JSON (loopback only)
 REST API  api/app.py + api/schemas.py (FastAPI, Pydantic extra=forbid)   <- transport, auth, schemas, rate limit, body limit
        │
 Node (composition root, node.py)                             <- transport-independent: a CLI/native client can call it directly
   ├─ MemoryService, DecisionService, AdminService, AuditService, ExportService, BackupService      (0.1–0.3, unchanged)
   ├─ TaskService        services/tasks.py          projects, tasks, dependencies, execution history          (NEW)
   ├─ LinkService        services/links.py          typed links / provenance + contradiction heuristics       (NEW)
   ├─ DecisionIntelService services/decision_intel.py alternatives, evidence, reviews, follow-ups, readiness (NEW)
   ├─ DashboardService   services/dashboard.py      read-only aggregate, per-section least privilege           (NEW)
   └─ workflows.py       derive records, delegate to LOCAL models, AI task suggestions                          (NEW)
        │
 SQLite (WAL, FTS5, hash-chained audit, anchor file)  migrations 0001–0009
```

All business rules live below the API (services/workflows). The UI and the REST layer are interchangeable front ends.

## Data model added by migration 0009 (additive)

| Table | Purpose | Integrity |
|---|---|---|
| `projects` | project container (status, due date, sensitivity, version) | CHECK constraints, optimistic locking |
| `tasks` | task (status, priority 1–4, due, sensitivity, `confirmation_status`, `origin`, `ai_source`, version) | CHECKs; **no DELETE** (trigger) – cancel instead |
| `task_deps` | dependency edges | PK, no self edge, cycle check in service |
| `task_events` | append-only execution history incl. actor, actor type, session, snapshot | UPDATE/DELETE triggers abort |
| `links` | typed links between memory/task/decision/project/conversation (`source`,`evidence`,`relates`,`derived_from`,`contradicts`,`supersedes`) | UNIQUE(src,dst,relation); endpoints are plain ids (no FK) so a purged memory never breaks links; revoke = `revoked_at` |
| `decision_options` | alternatives with pros/cons | only while the decision is PROPOSED |
| `decision_reviews` | human / AI / retrospective reviews, verdict, status, `run_id` | no DELETE; AI reviews are `AI_PROPOSED` until a human acknowledges |
| `decision_followups` | scheduled re-review date | one per decision |
| `ai_runs` | every local model run, all roles verbatim, `divergence`, `external_calls = 0` (CHECK) | UPDATE/DELETE triggers abort |

The migration also grants the existing `owner` the new `task:{read,write,confirm}` permissions (fresh nodes get them from bootstrap).
Existing memories, decisions, grants, audit chain and device data are untouched (tested: upgrade from a real schema-8 database).

## Permission model additions

* New resource `task` with actions `read`, `write`, `confirm`. Projects use the `task` resource.
* `("task","confirm")` is in `AI_FORBIDDEN`: an AI actor can never hold it (grant attempts return 403 and are audited).
* Default deny, per-record sensitivity clearance and masked 404 apply exactly as for memories/decisions.
* Links need `write` on the source record's resource and `read` on the target; a link end above the caller's clearance is never listed.

## Governance (AHC-GOV-001 v2) mapping

| Action | Level | Enforcement |
|---|---|---|
| Create / edit / progress own tasks, projects, links, alternatives, reviews | L1 | permissions + audit |
| AI-created / AI-suggested task | proposal only | `confirmation_status=AI_PROPOSED`; cannot be started or completed; `task:confirm` is human-only |
| Decision approval | L1/L2/L3 by existing decision class | unchanged `DecisionService.transition`; 0.4.0 only adds material (alternatives, evidence, reviews) and a **non-blocking readiness summary** |
| Derive decision/task from a memory | L1 | the source memory must be `HUMAN_CONFIRMED`; AI-proposed memories cannot seed records |
| Local multi-AI review / task suggestions | L1 (advisory) | owner-only, local adapters only, daily budget, results stored as `AI_PROPOSED`, nothing auto-applied |
| External AI, external data transfer, remote access, publication | L3 | **not reachable from any 0.4.0 workflow** |

## Unified workflow (what is automated, what is not)

`conversation → memory proposal → review → decision → alternatives/evidence/reviews → human approval → task → execution → audit`

1. Chat (existing) → "Save memory proposal" creates an `AI_PROPOSED`, sensitivity-3 memory and a `source` link to the (client-side) conversation id.
2. Review queue lists proposals (memories, tasks, AI reviews) and contradiction candidates; the human confirms.
3. `POST /v1/workflows/derive` (memory→decision, memory→task, decision→task) creates the record and its `derived_from` / `evidence` links. The two steps are separate transactions: a failure between them leaves an unlinked record (documented limitation).
4. Decision page: alternatives, evidence picker (local FTS search → one-click link), human review, optional local multi-AI review, follow-up date, human approval via the existing governance rules.
5. Task page: dependencies, status machine, history, links.
6. Everything writes audit entries (allow-listed detail keys only, never titles or content).
7. **Sync:** the existing device sync transports *memory records only*. Tasks, projects and decisions are **not** synchronised in 0.4.0 (stated on the dashboard and in KNOWN_LIMITATIONS).

## Multi-AI integration

* Roles `solver`, `reviewer`, `synthesizer` (existing `orchestration.py`, local adapters `ollama`/`llamacpp` only, solver ≠ reviewer).
* `delegate-review` builds the task text from the decision (+ alternatives + evidence titles), runs the three roles, parses an optional `VERDICT:` line per role,
  stores **each role's answer separately** (`decision_reviews`, `ai_runs`), flags `divergence` when verdicts differ or the reviewer raises concerns. Nothing is merged or approved.
* `AHC_AI_RUNS_PER_DAY` (default 25, max 500) bounds local compute; `BudgetExceeded` → HTTP 429.
* Model output is treated as untrusted text: bullets are parsed with a strict regex, capped at 5 tasks, stored as proposals. A prompt injection inside a record can at most produce
  more proposals; it cannot approve, delete or modify anything (tested).

## Contradiction detection (basic, heuristic)

Token overlap (Jaccard ≥ 0.45) combined with negation parity (EN + HU markers), differing numbers, or same title with different content, over the 150 most recent visible memories.
It lists *candidates*; a human may mark a pair (`contradicts` link). It does not use embeddings and does not understand meaning.

## Universal Human Interface

PWA at `/ui/`: Dashboard (9 sections), Tasks, Projects, Memories, Review, Decisions (+ intelligence panel), Chat/Multi-AI, Devices, Audit, Admin, Data, Settings.
HU/EN (all new strings are in `i18n/{hu,en}.js`; parity tested), light/dark/auto, responsive (bottom nav ≤ 48 rem), keyboard focus styles, labelled controls,
`aria-live` regions, reduced-motion and forced-colors rules. The UI contains no business rules; it only presents server verdicts.

## Architectural decisions

See `docs/DECISIONS.md` (D-040-1 … D-040-12) for the L1/L2 decisions taken autonomously in this release.
