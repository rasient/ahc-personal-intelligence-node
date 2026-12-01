import difflib, json, pathlib, shutil, subprocess, sys, tempfile, unittest
HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2]))
from development.orchestrator.engine import Engine          # noqa: E402
from development.orchestrator.providers import Scripted      # noqa: E402

FACTS = {"node": True, "git": True, "fastapi_real": False, "fastapi_mode": "shim", "sqlcipher": False, "docker_daemon": False,
         "windows_host": False, "macos_host": False, "linux_host": True, "browser_e2e": False, "human_attestation": False,
         "native_keystore": False, "ci_remote": False, "multi_platform": False, "package_network": False}
BUG = "def add(a, b):\n    return a - b\n"
FIX = "def add(a, b):\n    return a + b\n"
TESTS = "from calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n\ndef test_zero():\n    assert add(0, 0) == 0\n"


def B(**k): return {"timeout_s": 120, "max_ai_calls": 6, "max_repairs": 3, "max_tokens": 100000} | k
def chk(i="c1", paths=("tests/test_calc.py",), n=2, runner="pytest", **k): return {"id": i, "type": "tests", "runner": runner, "paths": list(paths), "min_tests": n, **k}
def mk(id, kind="engineering", dep=(), level="L1", acc=None, sec=(), env=(), budget=None, prio=10, role="software_engineering", **extra):
    t = {"id": id, "description": f"task {id}", "priority": prio, "depends": list(dep), "capabilities": [], "governance_level": level, "role": role,
         "budget": budget or B(), "acceptance": [chk()] if acc is None else acc, "tests": [], "security_checks": list(sec), "rollback": "discard branch",
         "kind": kind, "milestone": "t", "requires_env": list(env)}
    return t | extra


def mkdiff(path, old, new):
    d = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{path}", f"b/{path}"))
    return f"diff --git a/{path} b/{path}\n{d}"


def resp(diff, summary="fix", **extra): return json.dumps({"summary": summary, "diff": diff, **extra})


class WS(unittest.TestCase):
    """Throw-away git workspace with a tiny project; subclasses call self.engine(tasks, providers)."""
    code = BUG
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="ahcorch-")).resolve(); self.ws = self.tmp / "ws"; self.ws.mkdir()
        (self.ws / "calc.py").write_text(self.code); (self.ws / "conftest.py").write_text("")
        (self.ws / "tests").mkdir(); (self.ws / "tests" / "test_calc.py").write_text(TESTS); (self.ws / ".gitignore").write_text(".ahc-development/\n__pycache__/\n.pytest_cache/\n")
        (self.ws / "development").mkdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
    def engine(self, tasks, providers=(), init_git=True, parallel=1, facts=None, glimits=None):
        (self.ws / "development" / "plan.json").write_text(json.dumps(tasks))
        e = Engine(self.ws, providers=list(providers), max_parallel=parallel, env_facts=dict(FACTS, **(facts or {})), global_limits=glimits)
        if init_git: e.git.init()
        return e
    def status(self, e, tid): return e.state.status(tid)
    def reason(self, e, tid): return e.state.row(tid)["reason"]
    def git(self, *a, cwd=None):
        return subprocess.run(["git", *a], cwd=cwd or self.ws, capture_output=True, text=True, env={**__import__("os").environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}).stdout
