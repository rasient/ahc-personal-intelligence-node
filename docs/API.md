# REST API (v1)

Hitelesítés: `Authorization: Bearer <token>`. Opcionális: `X-AHC-Session: <8-64 karakter [A-Za-z0-9_-]>`
(az audit `session_id` mezőjébe kerül; ha hiányzik, a szerver generál egyet).
Minden válasz `Cache-Control: no-store`. Hibák: `{"error": <kód>, "message": ...}`; 409 esetén `current_version`.

| Metódus + út | Leírás |
|---|---|
| `GET /v1/health` | nyilvános |
| `GET /v1/whoami` | saját szereplő és grantok |
| `POST /v1/memories` · `GET /v1/memories` · `GET/PATCH/DELETE /v1/memories/{id}` | CRUD (`expected_version` kötelező módosításnál/törlésnél) |
| `POST /v1/memories/{id}/confirm` | emberi megerősítés (csak HUMAN) |
| `GET /v1/memories/{id}/versions` | valódi verziótörténet |
| `GET /v1/search?q=` · `POST /v1/search` | FTS5 keresés (a POST nem teszi URL-be a lekérdezést) |
| `POST/GET /v1/decisions` · `GET/PATCH /v1/decisions/{id}` | döntések |
| `POST /v1/decisions/{id}/transition` | állapotátmenet (`PROPOSED→APPROVED/REJECTED/WITHDRAWN`, `APPROVED→REVOKED`) |
| `GET /v1/decisions/{id}/versions` | döntéstörténet |
| `GET /v1/audit` · `GET /v1/audit/verify` | audit napló, lánc-ellenőrzés |
| `GET /v1/export` | konzisztens, SHA-256-tal ellenőrizhető export (jogosultság szerint szűrt) |
| `POST /v1/admin/backup` | biztonsági mentés (csak HUMAN + `backup:create`) |
| `POST/GET /v1/admin/actors` | szereplők (csak HUMAN + `admin:manage`) |
| `PUT /v1/admin/actors/{id}/grants`, `DELETE .../grants/{resource}/{action}` | jogosultságok |
| `POST /v1/admin/actors/{id}/disable`, `.../rotate-token` | letiltás, tokencsere |

A kliens nem küldhet szerver által vezérelt mezőt (`confirmation_status`, `governance_class`, …): a sémák
`extra="forbid"` beállításúak → 422. A döntés `requested_class` mezője csak javaslat: a szerver emelheti, nem csökkentheti.
Restore **nem** része az API-nak (offline CLI-művelet).

## 0.4.0 – Personal Intelligence endpoints (all require `Authorization: Bearer …`; schemas are `extra="forbid"`)

The OpenAPI document and the interactive docs are **not served** (`/docs`, `/redoc`, `/openapi.json` → 404). This file is the contract.
Permission model: new resource `task` (`read`, `write`, `confirm`); `task:confirm` can never be held by an AI actor.

| Endpoint | Purpose / rules |
|---|---|
| `GET /v1/dashboard` | aggregate of 9 sections; every section is computed with the caller's own clearance, unreadable sections return `{"available": false}`; `devices`, `ai_providers` are owner-only |
| `POST/GET /v1/projects`, `GET/PATCH /v1/projects/{id}` | projects (status ACTIVE/ON_HOLD/DONE/ARCHIVED, optimistic locking via `expected_version`) |
| `POST/GET /v1/tasks` (`?status&project_id&confirmation&open_only`), `GET/PATCH /v1/tasks/{id}` | tasks: priority 1–4, `due_at` ISO-8601 **with timezone**, sensitivity 0–3. Creation by an AI actor is always `AI_PROPOSED`/`AI_SUGGESTED` |
| `POST /v1/tasks/{id}/transition` | TODO↔IN_PROGRESS/BLOCKED/DONE/CANCELLED; refused (409) with `reason: dependencies_open` or `unconfirmed` |
| `POST /v1/tasks/{id}/confirm` | human only; `accept:true` → HUMAN_CONFIRMED, `accept:false` → CANCELLED |
| `POST /v1/tasks/{id}/dependencies`, `DELETE /v1/tasks/{id}/dependencies/{other}` | cycle → 409 `reason: cycle`; removal is human-only |
| `GET /v1/tasks/{id}/history` | append-only execution history (actor, actor type, session, snapshot) |
| `POST /v1/links`, `GET /v1/links/{kind}/{id}`, `DELETE /v1/links/{link_id}` | typed links (`source`, `evidence`, `relates`, `derived_from`, `contradicts`, `supersedes`) between `memory`, `task`, `decision`, `project`, `conversation`; revoke is human-only |
| `GET /v1/contradictions[?memory_id=]` | heuristic contradiction candidates (no semantic claim) |
| `GET /v1/decisions/{id}/intelligence` | decision + alternatives + evidence + reviews + follow-up + readiness warnings + `divergent_opinions` |
| `POST /v1/decisions/{id}/options`, `POST /v1/decisions/{id}/reviews`, `POST .../reviews/{rid}/acknowledge`, `PUT /v1/decisions/{id}/followup` | alternatives (only while PROPOSED), reviews (`HUMAN`, `AI` by an AI actor, `RETROSPECTIVE` on APPROVED), human acknowledgement, re-review date |
| `POST /v1/workflows/derive` | `memory→task`, `memory→decision`, `decision→task`; memory source must be HUMAN_CONFIRMED (409 `source_unconfirmed`) |
| `POST /v1/workflows/decisions/{id}/delegate-review` | owner only; three local roles; results stored as `AI_PROPOSED`; 429 `budget_exceeded` when `AHC_AI_RUNS_PER_DAY` is used up |
| `POST /v1/workflows/suggest-tasks` | owner only; one local model; creates ≤5 `AI_PROPOSED` tasks linked `derived_from` the source |

Error codes added: `budget_exceeded` (429). Reasons added: `unconfirmed`, `dependencies_open`, `cycle`, `source_unconfirmed`, `project_closed`, `not_proposed`.
