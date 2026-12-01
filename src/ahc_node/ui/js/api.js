import { randomId } from "./util.js";

export class ApiError extends Error {
  constructor(status, body) {
    super(body?.message || body?.error || "request failed");
    this.status = status; this.code = body?.error || "error"; this.reason = body?.reason || null; this.body = body || {};
  }
}

// Thin same-origin client for the EXISTING /v1 API. Authorization is enforced by the backend only.
export class Api {
  constructor() { this.token = null; this.session = randomId(16); this.onUnauthorized = null; }
  setToken(t) { this.token = t; }
  async request(method, path, body, tokenOverride) {
    if (!path.startsWith("/v1/")) throw new Error("only /v1 paths allowed");
    const headers = { Accept: "application/json", "X-AHC-Session": this.session };
    const tok = tokenOverride ?? this.token;
    if (tok) headers.Authorization = "Bearer " + tok;
    const init = { method, headers, cache: "no-store", credentials: "omit", redirect: "error", referrerPolicy: "no-referrer" };
    if (body !== undefined) { headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
    let res;
    try { res = await fetch(path, init); } catch { throw new ApiError(0, { error: "network" }); }
    let data = null;
    const text = await res.text();
    if (text) { try { data = JSON.parse(text); } catch { data = null; } }
    if (!res.ok) {
      const err = new ApiError(res.status, data || {});
      if (res.status === 401 && tokenOverride === undefined && this.token && this.token === tok && this.onUnauthorized) this.onUnauthorized(err);
      throw err;
    }
    return data;
  }
  get(p) { return this.request("GET", p); }
  post(p, b) { return this.request("POST", p, b ?? {}); }
  patch(p, b) { return this.request("PATCH", p, b); }
  put(p, b) { return this.request("PUT", p, b); }
  del(p) { return this.request("DELETE", p); }

  health() { return this.get("/v1/health"); }
  whoami() { return this.get("/v1/whoami"); }
  probe(token) { return this.request("GET", "/v1/whoami", undefined, token); } // login attempt: a 401 here must not trigger the logout handler
  listMemories(cursor = 0, limit = 50, category) { return this.get(`/v1/memories?limit=${limit}&cursor=${cursor}` + (category ? `&category=${encodeURIComponent(category)}` : "")); }
  getMemory(id) { return this.get(`/v1/memories/${encodeURIComponent(id)}`); }
  createMemory(b) { return this.post("/v1/memories", b); }
  updateMemory(id, b) { return this.patch(`/v1/memories/${encodeURIComponent(id)}`, b); }
  confirmMemory(id, v) { return this.post(`/v1/memories/${encodeURIComponent(id)}/confirm`, { expected_version: v }); }
  deleteMemory(id, v) { return this.del(`/v1/memories/${encodeURIComponent(id)}?expected_version=${v}`); }
  memoryVersions(id) { return this.get(`/v1/memories/${encodeURIComponent(id)}/versions`); }
  purgeMemory(id, v, confirmation) { return this.post(`/v1/memories/${encodeURIComponent(id)}/purge`, { expected_version: v, confirmation }); }
  search(q, limit = 20, category) { return this.post("/v1/search", Object.assign({ q, limit }, category ? { category } : {})); } // POST: query text stays out of URLs
  listDecisions(cursor = 0, status, limit = 50) { return this.get(`/v1/decisions?limit=${limit}&cursor=${cursor}` + (status ? `&status=${status}` : "")); }
  getDecision(id) { return this.get(`/v1/decisions/${encodeURIComponent(id)}`); }
  createDecision(b) { return this.post("/v1/decisions", b); }
  updateDecision(id, b) { return this.patch(`/v1/decisions/${encodeURIComponent(id)}`, b); }
  transitionDecision(id, b) { return this.post(`/v1/decisions/${encodeURIComponent(id)}/transition`, b); }
  decisionVersions(id) { return this.get(`/v1/decisions/${encodeURIComponent(id)}/versions`); }
  audit(after = 0, limit = 100) { return this.get(`/v1/audit?after_seq=${after}&limit=${limit}`); }
  auditVerify() { return this.get("/v1/audit/verify"); }
  exportAll() { return this.get("/v1/export"); }
  importMemories(doc) { return this.post("/v1/import/memories", doc); }
  backup() { return this.post("/v1/admin/backup"); }
  listActors() { return this.get("/v1/admin/actors"); }
  createActor(name, actor_type) { return this.post("/v1/admin/actors", { name, actor_type }); }
  setGrant(id, resource, action, max_sensitivity) { return this.put(`/v1/admin/actors/${encodeURIComponent(id)}/grants`, { resource, action, max_sensitivity }); }
  revokeGrant(id, resource, action) { return this.del(`/v1/admin/actors/${encodeURIComponent(id)}/grants/${resource}/${action}`); }
  disableActor(id) { return this.post(`/v1/admin/actors/${encodeURIComponent(id)}/disable`); }
  rotateToken(id) { return this.post(`/v1/admin/actors/${encodeURIComponent(id)}/rotate-token`); }
  revokeTokens(id) { return this.post(`/v1/admin/actors/${encodeURIComponent(id)}/revoke-tokens`); }

  // ---- 0.4.0 personal intelligence ----
  dashboard() { return this.get("/v1/dashboard"); }
  listProjects(status) { return this.get("/v1/projects?limit=100" + (status ? `&status=${status}` : "")); }
  getProject(id) { return this.get(`/v1/projects/${encodeURIComponent(id)}`); }
  createProject(b) { return this.post("/v1/projects", b); }
  updateProject(id, b) { return this.patch(`/v1/projects/${encodeURIComponent(id)}`, b); }
  listTasks(q = {}) { const p = new URLSearchParams({ limit: "100" }); for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v)); return this.get("/v1/tasks?" + p); }
  getTask(id) { return this.get(`/v1/tasks/${encodeURIComponent(id)}`); }
  createTask(b) { return this.post("/v1/tasks", b); }
  updateTask(id, b) { return this.patch(`/v1/tasks/${encodeURIComponent(id)}`, b); }
  transitionTask(id, b) { return this.post(`/v1/tasks/${encodeURIComponent(id)}/transition`, b); }
  confirmTask(id, b) { return this.post(`/v1/tasks/${encodeURIComponent(id)}/confirm`, b); }
  addDependency(id, depends_on) { return this.post(`/v1/tasks/${encodeURIComponent(id)}/dependencies`, { depends_on }); }
  removeDependency(id, other) { return this.del(`/v1/tasks/${encodeURIComponent(id)}/dependencies/${encodeURIComponent(other)}`); }
  taskHistory(id) { return this.get(`/v1/tasks/${encodeURIComponent(id)}/history`); }
  links(kind, id) { return this.get(`/v1/links/${kind}/${encodeURIComponent(id)}`); }
  createLink(b) { return this.post("/v1/links", b); }
  revokeLink(id) { return this.del(`/v1/links/${encodeURIComponent(id)}`); }
  contradictions(memoryId) { return this.get("/v1/contradictions" + (memoryId ? `?memory_id=${encodeURIComponent(memoryId)}` : "")); }
  intelligence(id) { return this.get(`/v1/decisions/${encodeURIComponent(id)}/intelligence`); }
  addOption(id, b) { return this.post(`/v1/decisions/${encodeURIComponent(id)}/options`, b); }
  addReview(id, b) { return this.post(`/v1/decisions/${encodeURIComponent(id)}/reviews`, b); }
  ackReview(id, rid) { return this.post(`/v1/decisions/${encodeURIComponent(id)}/reviews/${encodeURIComponent(rid)}/acknowledge`); }
  setFollowup(id, review_due_at) { return this.put(`/v1/decisions/${encodeURIComponent(id)}/followup`, { review_due_at }); }
  derive(b) { return this.post("/v1/workflows/derive", b); }
  delegateReview(id, agents) { return this.post(`/v1/workflows/decisions/${encodeURIComponent(id)}/delegate-review`, { agents }); }
  suggestTasks(b) { return this.post("/v1/workflows/suggest-tasks", b); }
}
export const api = new Api();
