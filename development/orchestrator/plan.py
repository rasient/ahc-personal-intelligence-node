"""Machine-readable development plan: schema, validation, dependency resolution."""
import json, pathlib
from .common import PlanError, canon, sha256_bytes

LEVELS = {"L1", "L2", "L3"}
KINDS = {"test", "engineering", "gate"}
ROLES = {"lead_architect", "software_engineering", "implementation", "research", "backend", "governance",
         "adversarial_review", "audit", "test", "gate"}
CHECK_TYPES = {"tests", "command", "file_exists"}
RUNNERS = {"pytest", "unittest", "node"}
ENV_NAMES = {"fastapi_real", "sqlcipher", "docker_daemon", "node", "git", "windows_host", "macos_host", "linux_host",
             "ai_provider", "codex_cli", "claude_cli", "ollama", "native_keystore", "ci_remote", "multi_platform",
             "human_attestation", "browser_e2e", "package_network"}
REQUIRED = ["id", "description", "priority", "depends", "capabilities", "governance_level", "role", "budget",
            "acceptance", "tests", "security_checks", "rollback", "kind", "milestone"]
BUDGET_KEYS = ("timeout_s", "max_ai_calls", "max_repairs", "max_tokens")


def _check(c, where):
    if not isinstance(c, dict) or "id" not in c or c.get("type") not in CHECK_TYPES:
        raise PlanError(f"{where}: bad check {c!r}")
    if c["type"] == "tests":
        if c.get("runner") not in RUNNERS or not isinstance(c.get("paths"), list) or not c["paths"]:
            raise PlanError(f"{where}: tests check needs runner+paths")
        if not isinstance(c.get("min_tests"), int) or c["min_tests"] < 1:
            raise PlanError(f"{where}: tests check needs min_tests >= 1 (empty runs must not pass)")
    if c["type"] == "command" and (not isinstance(c.get("argv"), list) or not all(isinstance(a, str) for a in c["argv"])):
        raise PlanError(f"{where}: command check needs argv list (no shell strings)")
    if c["type"] == "file_exists" and not isinstance(c.get("path"), str):
        raise PlanError(f"{where}: file_exists needs path")
    for e in c.get("requires_env", []):
        if e not in ENV_NAMES: raise PlanError(f"{where}: unknown env requirement {e}")


def validate(tasks):
    if not isinstance(tasks, list) or not tasks: raise PlanError("plan must be a non-empty list of tasks")
    ids = {}
    for t in tasks:
        if not isinstance(t, dict): raise PlanError("task must be an object")
        miss = [k for k in REQUIRED if k not in t]
        if miss: raise PlanError(f"task {t.get('id')}: missing fields {miss}")
        tid = t["id"]
        if not isinstance(tid, str) or not tid.replace("-", "").replace(".", "").isalnum(): raise PlanError(f"bad id {tid!r}")
        if tid in ids: raise PlanError(f"duplicate id {tid}")
        ids[tid] = t
        if t["kind"] not in KINDS: raise PlanError(f"{tid}: bad kind")
        if t["governance_level"] not in LEVELS: raise PlanError(f"{tid}: bad governance_level")
        if t["role"] not in ROLES: raise PlanError(f"{tid}: bad role")
        if not isinstance(t["priority"], int): raise PlanError(f"{tid}: priority must be int")
        b = t["budget"]
        if not isinstance(b, dict) or any(not isinstance(b.get(k), int) or b[k] < 0 for k in BUDGET_KEYS):
            raise PlanError(f"{tid}: budget needs non-negative ints {BUDGET_KEYS}")
        if not isinstance(t["depends"], list): raise PlanError(f"{tid}: depends must be list")
        for key in ("acceptance", "security_checks"):
            if not isinstance(t[key], list): raise PlanError(f"{tid}: {key} must be list")
            for c in t[key]: _check(c, f"{tid}.{key}")
        cids = [c["id"] for c in t["acceptance"] + t["security_checks"]]
        if len(cids) != len(set(cids)): raise PlanError(f"{tid}: duplicate check ids")
        if t["kind"] == "test" and not t["acceptance"]: raise PlanError(f"{tid}: needs acceptance checks")
        if t["kind"] == "gate" and not t.get("gate"): raise PlanError(f"{tid}: gate task needs a `gate` milestone")
        if t["kind"] == "engineering" and not t["acceptance"] and not t.get("requires_env"):
            raise PlanError(f"{tid}: engineering task needs verifiable acceptance checks or requires_env")
        for e in t.get("requires_env", []):
            if e not in ENV_NAMES: raise PlanError(f"{tid}: unknown env {e}")
    for t in tasks:
        for d in t["depends"]:
            if d not in ids: raise PlanError(f"{t['id']}: unknown dependency {d}")
            if d == t["id"]: raise PlanError(f"{t['id']}: self dependency")
    order = topo_order(tasks)  # raises on cycle
    return order


def topo_order(tasks):
    indeg = {t["id"]: len(t["depends"]) for t in tasks}
    rev = {t["id"]: [] for t in tasks}
    for t in tasks:
        for d in t["depends"]: rev[d].append(t["id"])
    prio = {t["id"]: (t["priority"], t["id"]) for t in tasks}
    ready = sorted([i for i, n in indeg.items() if n == 0], key=prio.get)
    out = []
    while ready:
        i = ready.pop(0); out.append(i)
        for j in rev[i]:
            indeg[j] -= 1
            if indeg[j] == 0: ready.append(j); ready.sort(key=prio.get)
    if len(out) != len(tasks):
        raise PlanError("dependency cycle among: " + ", ".join(sorted(set(indeg) - set(out))))
    return out


class Plan:
    def __init__(self, tasks, raw: bytes):
        self.order = validate(tasks)
        self.tasks = {t["id"]: t for t in tasks}
        self.hash = sha256_bytes(canon(tasks).encode())

    @classmethod
    def load(cls, path):
        raw = pathlib.Path(path).read_bytes()
        try: data = json.loads(raw)
        except ValueError as e: raise PlanError(f"plan is not valid JSON: {e}")
        if isinstance(data, dict): data = data.get("tasks")
        return cls(data, raw)

    def dependents(self, tid): return [t for t in self.tasks.values() if tid in t["depends"]]
