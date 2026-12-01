"""Execution Engine + Test Runner. The only place that starts subprocesses and the only producer of evidence."""
import os, pathlib, re, signal, subprocess, sys, time, xml.etree.ElementTree as ET
from .common import GovernanceViolation, redact, sha256_file
from .state import _TOKEN

_SENSITIVE = re.compile(r"(?i)(token|secret|key|password|credential|passwd|auth|cookie|session)")
_KEEP = {"PATH", "SYSTEMROOT", "SYSTEMDRIVE", "PATHEXT", "COMSPEC", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "NODE_PATH",
         "HOME", "USERPROFILE", "PLAYWRIGHT_BROWSERS_PATH", "APPDATA", "LOCALAPPDATA", "PROGRAMFILES", "PROCESSOR_ARCHITECTURE"}


def scrub_env(extra=None):
    env = {k: v for k, v in os.environ.items() if k in _KEEP and not _SENSITIVE.search(k)}
    env.update({"PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "CI": "1"})
    env.update(extra or {}); return env


def _limits(cpu_s, mem_mb):
    def f():
        import resource
        if cpu_s: resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 5))
        resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 29, 1 << 29))
        if mem_mb: resource.setrlimit(resource.RLIMIT_AS, (mem_mb << 20, mem_mb << 20))
    return f


class Executor:
    def __init__(self, governance, workspace, logdir):
        self.gov = governance; self.ws = pathlib.Path(workspace).resolve(); self.logdir = pathlib.Path(logdir); self.logdir.mkdir(parents=True, exist_ok=True)
        self.counter = 0

    def run(self, argv, timeout=120, cwd=None, mem_mb=None, env_extra=None, label="cmd"):
        cwd = pathlib.Path(cwd or self.ws).resolve()
        self.gov.check_command(argv, cwd)
        try: cwd.relative_to(self.ws)
        except ValueError:
            # worktrees live next to the state dir; allow only directories registered by the git manager
            if not cwd.is_relative_to(self.gov.state_dir / "worktrees"): raise GovernanceViolation(f"cwd outside workspace: {cwd}")
        self.counter += 1
        log = self.logdir / f"{int(time.time()*1000)}-{self.counter}-{re.sub(r'[^A-Za-z0-9_.-]', '_', label)[:40]}.log"
        kw = {}
        if os.name == "posix": kw = dict(start_new_session=True, preexec_fn=_limits(int(timeout * 2), mem_mb))
        else: kw = dict(creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        t0 = time.monotonic(); timed_out = False
        with open(log, "wb") as f:
            try:
                p = subprocess.Popen(argv, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     env=scrub_env(env_extra), shell=False, **kw)
            except FileNotFoundError:
                return {"argv": argv, "exit": 127, "timed_out": False, "duration_s": 0.0, "log": log.name, "log_sha256": sha256_file(log), "error": "executable not found"}
            try: p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                try:
                    if os.name == "posix": os.killpg(p.pid, signal.SIGKILL)
                    else: p.kill()
                except ProcessLookupError: pass
                p.wait()
        return {"argv": argv, "exit": p.returncode, "timed_out": timed_out, "duration_s": round(time.monotonic() - t0, 2),
                "log": log.name, "log_sha256": sha256_file(log), "log_path": str(log)}

    @staticmethod
    def tail(res, n=6000):
        try: return redact(pathlib.Path(res["log_path"]).read_bytes()[-n:].decode("utf-8", "replace"))
        except Exception: return ""

    # ---------------------------------------------------------------- checks
    def run_check(self, check, env, cwd=None, timeout=120):
        """Evaluate one machine check. Returns (passed, data). `data` is what becomes evidence."""
        ty = check["type"]; cwd = pathlib.Path(cwd or self.ws)
        if ty == "file_exists":
            p = self.gov.check_path(check["path"], base=cwd)
            ok = (cwd / p).exists(); return ok, {"path": p, "exists": ok}
        if ty == "command":
            r = self.run(check["argv"], timeout=check.get("timeout_s", timeout), cwd=cwd, label=check["id"])
            return r["exit"] == 0 and not r["timed_out"], {**self._slim(r), "mode": "exit_only"}
        runner = check["runner"]
        if runner == "pytest":
            xml = self.logdir / f"junit-{check['id']}-{self.counter+1}.xml"
            argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}", *check["paths"]]
            r = self.run(argv, timeout=check.get("timeout_s", timeout), cwd=cwd, label=check["id"])
            counts = self._junit(xml)
        elif runner == "unittest":
            argv = [sys.executable, "-m", "unittest", *check["paths"]] if not check.get("discover") else \
                [sys.executable, "-m", "unittest", "discover", "-s", check["paths"][0], "-t", check.get("top", "."), "-q"]
            r = self.run(argv, timeout=check.get("timeout_s", timeout), cwd=cwd, label=check["id"], env_extra={"PYTHONPATH": "src"})
            m = re.search(r"Ran (\d+) tests?", self.tail(r, 4000)); counts = {"tests": int(m.group(1)) if m else 0, "failures": 0, "errors": 0, "skipped": 0}
            if not re.search(r"\nOK\b", "\n" + self.tail(r, 4000)): counts["failures"] = max(1, r["exit"])
        else:  # node
            node = "node"
            argv = [node, "--test", *check["paths"]]
            r = self.run(argv, timeout=check.get("timeout_s", timeout), cwd=cwd, label=check["id"])
            t = self.tail(r, 20000)
            g = lambda k: int(m.group(1)) if (m := re.search(rf"^# {k} (\d+)", t, re.M)) else 0
            counts = {"tests": g("tests"), "failures": g("fail"), "errors": 0, "skipped": g("skipped")}
        ok = (r["exit"] == 0 and not r["timed_out"] and counts["tests"] >= check["min_tests"]
              and counts["failures"] == 0 and counts["errors"] == 0 and counts["skipped"] <= check.get("max_skipped", 0))
        return ok, {**self._slim(r), "mode": runner, "counts": counts, "min_tests": check["min_tests"], "fastapi_mode": env.get("fastapi_mode")}

    @staticmethod
    def _slim(r): return {k: r[k] for k in ("argv", "exit", "timed_out", "duration_s", "log", "log_sha256") if k in r}

    @staticmethod
    def _junit(path):
        c = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
        try:
            root = ET.parse(path).getroot()
            for s in ([root] if root.tag == "testsuite" else root.iter("testsuite")):
                for k in c: c[k] += int(s.get(k, 0))
        except Exception: pass
        return c

    def failures(self, xml_log_dir=None):
        """Failing test ids from the latest junit files (for the repair loop)."""
        out = []
        for x in sorted(self.logdir.glob("junit-*.xml"), key=lambda p: p.stat().st_mtime)[-3:]:
            try:
                for tc in ET.parse(x).getroot().iter("testcase"):
                    for k in ("failure", "error"):
                        e = tc.find(k)
                        if e is not None: out.append({"id": f"{tc.get('classname')}::{tc.get('name')}", "kind": k, "message": (e.get("message") or "")[:300]})
            except Exception: pass
        return out


def make_evidence(state, task, check_id, kind, passed, data):
    state.add_evidence(task, check_id, kind, passed, data, _token=_TOKEN)
