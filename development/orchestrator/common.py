import hashlib, json, re, time


class OrchestratorError(Exception): pass
class PlanError(OrchestratorError): pass
class GovernanceViolation(OrchestratorError): pass
class BudgetExceeded(OrchestratorError): pass
class StateError(OrchestratorError): pass
class Locked(OrchestratorError): pass


def sha256_bytes(b: bytes) -> str: return hashlib.sha256(b).hexdigest()
def sha256_file(p) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""): h.update(c)
    return h.hexdigest()
def canon(o) -> str: return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
def now() -> str: return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

_SECRET = re.compile(r"(?i)(bearer\s+[a-z0-9._\-]{16,}|(?:api[_-]?key|token|secret|password)\s*[=:]\s*\S{8,}|-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,})")
def redact(text: str) -> str: return _SECRET.sub("[REDACTED]", text)
