"""AI Provider Adapters. Providers only return text. Maturity levels (never inflated):
planned < implemented (code exists, not exercised) < mock_tested (exercised against a local fake) < validated (real model run).
No adapter in this release is `validated`. Anything that would send source code outside this machine needs L3 approval."""
import urllib.parse
import json, os, pathlib, re, shutil, socket, urllib.request, urllib.error, ipaddress
from .common import OrchestratorError, redact


def is_loopback(host):
    if host in ("localhost",): return True
    try: return ipaddress.ip_address(host).is_loopback
    except ValueError: return False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise OrchestratorError("provider redirect denied")


class Provider:
    name = "base"; level = "planned"; cost = "unknown"; network = "none"; family = "none"
    def capability(self, ctx):  # -> dict
        return {"name": self.name, "level": self.level, "available": False, "permitted": False, "cost": self.cost,
                "network": self.network, "family": self.family, "reason": "not implemented"}
    def complete(self, prompt: str, ctx) -> str | None: raise NotImplementedError


class ManualHandoff(Provider):
    """Fallback: writes a structured request file; a human or another AI answers with a JSON file. Always available, free."""
    name, level, cost, network, family = "manual", "mock_tested", "free", "none", "human"
    def __init__(self, directory): self.dir = pathlib.Path(directory)
    def capability(self, ctx): return {"name": self.name, "level": self.level, "available": True, "permitted": True, "cost": "free",
                                       "network": "none", "family": "human", "reason": "asynchronous: needs a response file"}
    def request_path(self, tid, n): return self.dir / f"{tid}-{n}.request.md"
    def response_path(self, tid, n): return self.dir / f"{tid}-{n}.response.json"
    def complete(self, prompt, ctx, tid="task", n=1):
        self.dir.mkdir(parents=True, exist_ok=True)
        self.request_path(tid, n).write_text(prompt, encoding="utf-8")
        rp = self.response_path(tid, n)
        return rp.read_text(encoding="utf-8") if rp.exists() else None


class Scripted(Provider):
    """TEST-ONLY provider returning queued responses."""
    name, level, cost, family = "scripted", "mock_tested", "free", "mock"
    def __init__(self, responses, family="mock", name="scripted"): self.q = list(responses); self.calls = []; self.family = family; self.name = name
    def capability(self, ctx): return {"name": self.name, "level": self.level, "available": True, "permitted": True, "cost": "free", "network": "none", "family": self.family, "reason": "test double"}
    def complete(self, prompt, ctx): self.calls.append(prompt); return self.q.pop(0) if self.q else None


class OpenAICompatible(Provider):
    """Chat-completions style API. Loopback hosts (Ollama/llama.cpp/vLLM) are free-local; any other host is external:
    cost unknown + code leaves the machine -> permitted only with an L3 approval record named `external_ai` and the
    explicit config flag. The API key is read from an env var name and never logged."""
    name, level, family = "openai_compatible", "mock_tested", "openai"
    def __init__(self, base_url, model, key_env=None, name=None, external_ok=False, timeout=60):
        self.url, self.model, self.key_env, self.external_ok, self.timeout = base_url.rstrip("/"), model, key_env, external_ok, timeout
        if name: self.name = name
        u = urllib.parse.urlsplit(self.url)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.query or u.fragment:
            raise OrchestratorError("invalid provider URL")
        self.host = u.hostname
        self.port = u.port or (443 if u.scheme == "https" else 80)
        self.local = is_loopback(self.host); self.network = "loopback" if self.local else "external"
        if self.local and self.host == "localhost":
            self.host = "127.0.0.1"
            self.url = urllib.parse.urlunsplit((u.scheme, f"127.0.0.1:{self.port}", u.path, "", ""))
        if not self.local and u.scheme != "https": raise OrchestratorError("external provider requires HTTPS")
        self.cost = "free-local" if self.local else "unknown-paid"
    def capability(self, ctx):
        if not self.local:
            ok = self.external_ok and ctx.get("external_ai_approved")
            return {"name": self.name, "level": self.level, "available": bool(ok), "permitted": bool(ok), "cost": self.cost, "network": self.network,
                    "family": self.family, "reason": "external endpoint needs L3 approval `external_ai` + external_ok config" if not ok else "approved"}
        try: socket.create_connection((self.host, self.port), 0.3).close(); up = True
        except OSError: up = False
        return {"name": self.name, "level": self.level, "available": up, "permitted": True, "cost": self.cost, "network": self.network,
                "family": self.family, "reason": "ok" if up else "local server not reachable"}
    def complete(self, prompt, ctx):
        if not self.capability(ctx)["permitted"]: raise OrchestratorError("provider not permitted")
        body = json.dumps({"model": self.model, "messages": [{"role": "user", "content": prompt}], "temperature": 0}).encode()
        h = {"Content-Type": "application/json"}
        if self.key_env and os.environ.get(self.key_env): h["Authorization"] = "Bearer " + os.environ[self.key_env]
        req = urllib.request.Request(self.url + "/chat/completions", body, h)
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
            with opener.open(req, timeout=self.timeout) as r:
                raw = r.read(2_000_001)
                if len(raw) > 2_000_000: raise OrchestratorError("provider response too large")
                data = json.loads(raw)
            return data["choices"][0]["message"]["content"]
        except (urllib.error.URLError, KeyError, ValueError, OSError) as e:
            raise OrchestratorError("provider call failed: " + redact(str(e))[:200])


def ollama(model, host="127.0.0.1:11434"):
    p = OpenAICompatible(f"http://{host}/v1", model, name="ollama"); p.family = "local-llm"; p.level = "implemented"; return p
def llamacpp(model="local", host="127.0.0.1:8080"):
    p = OpenAICompatible(f"http://{host}/v1", model, name="llama_cpp"); p.family = "local-llm"; p.level = "implemented"; return p


class CliAgent(Provider):
    """Codex CLI / Claude Code. Both send source to a remote service and may bill an account -> L3 (`external_ai`).
    Detection only is exercised; `complete` is implemented but NEVER invoked by default and was not run in this release."""
    level = "implemented"; cost = "subscription-or-paid"; network = "external"
    def __init__(self, name, binary, argv_template, family):
        self.name, self.binary, self.argv, self.family = name, binary, argv_template, family
    def capability(self, ctx):
        found = shutil.which(self.binary); ok = bool(found) and bool(ctx.get("external_ai_approved"))
        return {"name": self.name, "level": self.level, "available": bool(found), "permitted": ok, "cost": self.cost, "network": self.network,
                "family": self.family, "reason": "binary missing" if not found else ("ok" if ok else "needs L3 approval `external_ai` (sends code to a provider, may cost money)")}
    def complete(self, prompt, ctx):
        cap = self.capability(ctx)
        if not cap["permitted"]: raise OrchestratorError(f"{self.name}: {cap['reason']}")
        executor = ctx["executor"]   # imported lazily to keep this module free of subprocess
        raise OrchestratorError(f"{self.name}: invocation intentionally disabled in this release (unvalidated)")


def codex_cli(): return CliAgent("codex_cli", "codex", ["codex", "exec"], "openai")
def claude_code(): return CliAgent("claude_code", "claude", ["claude", "-p"], "anthropic")


STATUS_TABLE = [  # honest maturity table, also rendered in docs
    ("manual handoff", "mock_tested"), ("openai-compatible (loopback)", "mock_tested"), ("ollama", "implemented"),
    ("llama.cpp server", "implemented"), ("codex CLI", "implemented (detect-only)"), ("claude code", "implemented (detect-only)"),
    ("gemini / deepseek / grok / meta (api)", "planned"),
]


def select(providers, ctx, want_family_not=None, free_first=True):
    """Pick a usable provider: permitted + available, free-local first, optionally a different family (independent review)."""
    caps = [(p, p.capability(ctx)) for p in providers]
    usable = [(p, c) for p, c in caps if c["available"] and c["permitted"] and (want_family_not is None or c["family"] != want_family_not)]
    rank = {"free": 0, "free-local": 0, "subscription-or-paid": 2, "unknown-paid": 3, "unknown": 3}
    usable.sort(key=lambda pc: rank.get(pc[1]["cost"], 3))
    return (usable[0][0] if usable else None), [c for _, c in caps]
