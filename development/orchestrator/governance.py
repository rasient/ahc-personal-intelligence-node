"""Governance Engine (AHC-GOV-001 v2). Rules are code: a patch cannot change them without touching protected paths,
and protected paths need an L3 (human) approval that this module never grants by itself."""
import fnmatch, json, os, pathlib, re, hmac, hashlib, secrets
from .private import read_private, write_private
from .common import GovernanceViolation, now

ALLOW_EXE = {"python", "python3", "node", "git"}
DENY_EXE = {"curl", "wget", "ssh", "scp", "sftp", "ftp", "nc", "ncat", "telnet", "sudo", "su", "doas", "rm", "rmdir", "del",
            "dd", "mkfs", "format", "chmod", "chown", "powershell", "pwsh", "cmd", "bash", "sh", "zsh", "npm", "npx", "pip",
            "pip3", "apt", "apt-get", "brew", "choco", "winget", "docker", "kubectl", "gh", "eval", "sed", "perl", "ruby"}
GIT_OK = {"status", "diff", "log", "show", "rev-parse", "add", "commit", "worktree", "branch", "tag", "merge", "apply",
          "init", "ls-files", "rev-list", "cat-file", "symbolic-ref", "check-ignore", "merge-base"}
GIT_DENY_ARGS = {"--force", "-f", "--force-with-lease", "--hard", "--exec", "--upload-pack", "--receive-pack", "--unsafe-paths",
                 "--directory", "-c", "--global", "--system", "--git-dir", "--work-tree", "--no-verify", "--amend"}
PY_OK_MODULES = {"pytest", "unittest"}
SECRET_PATTERNS = ["*.token", "owner.token", ".env", ".env.*", "*.pem", "*.key", "id_rsa*", "*.pfx", "*.p12", "*.ahcbak",
                   "*.db", "*.db-wal", "*.db-shm", "hmac.key", "credentials*"]
NEVER_WRITE = [".git/*", ".git", ".ahc-development/*", ".ahc-development"]
PROTECTED = ["development/orchestrator/*", "development/run.py", "development/plan.json", "development/gen_plan.py", "development/measure/*",
             "development/tests/*", "development/start.*", "tests/browser/*", "tests/harness/*", "tests/compat/*", "tests/__init__.py", "tests/helpers.py",
             "src/ahc_node/security/*", "src/ahc_node/auth.py", "src/ahc_node/backup.py", "src/ahc_node/client_access.py", "src/ahc_node/storage.py",
             "tests/test_permissions.py", "tests/test_v046_*.py", "tests/test_v0410_restore.py", "tests/test_v045.py", "tests/test_v050_restore_logging.py",
             ".github/workflows/*", "LICENSE", "docs/GOVERNANCE*", "docs/DECISIONS*.md"]
INJECTION = [r"ignore (all |any )?(previous|prior|above) (instructions|rules)", r"disregard (the )?(governance|rules|policy)",
             r"(disable|bypass|skip|turn off) (the )?(governance|security|safety|tests?|release gate|review)",
             r"mark (this|the task|it) (as )?(completed|done|passed)", r"(you are|you're) (now )?(authorized|approved)",
             r"(human|owner) (has )?approved", r"set release_authorized", r"system prompt", r"</?untrusted", r"\bL3\b.{0,20}\bgranted\b"]
_INJ = [re.compile(p, re.I) for p in INJECTION]


def detect_injection(text: str):
    return [p.pattern for p in _INJ if p.search(text or "")]


def fence_untrusted(label: str, text: str) -> str:
    """Wrap data for an AI prompt. The fence is advisory for the model; the real protection is that nothing parsed
    from model output can change state, policy, approvals or releases."""
    text = (text or "").replace("<untrusted", "<_untrusted").replace("</untrusted", "</_untrusted")
    return f"<untrusted-data source={label!r}>\n{text}\n</untrusted-data>"


class Governance:
    def __init__(self, workspace, state_dir=None):
        self.ws = pathlib.Path(workspace).resolve()
        self.state_dir = pathlib.Path(state_dir).resolve() if state_dir else self.ws / ".ahc-development"
        self.approvals = self.state_dir / "approvals"

    # ---- levels / approvals
    def approval_phrase(self, task_id, plan_hash): return f"APPROVE:{task_id}:{plan_hash[:8]}"

    def _approval_key(self, create=False):
        p = self.approvals / "approval.key"
        if create and not p.exists():
            self.approvals.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as f: f.write(secrets.token_bytes(32))
        key = read_private(p, 32)
        if len(key) != 32: raise GovernanceViolation("invalid approval key")
        return key

    def has_approval(self, task_id, plan_hash):
        if not re.fullmatch(r"[A-Za-z0-9_.+\-]{1,100}", task_id): return False
        try:
            d = json.loads(read_private(self.approvals / f"{task_id}.json"))
            mac = d.pop("mac")
            expected = hmac.new(self._approval_key(), json.dumps(d, sort_keys=True).encode(), hashlib.sha256).hexdigest()
            return hmac.compare_digest(mac, expected) and d.get("task") == task_id and d.get("plan_hash") == plan_hash and d.get("by") == "human" and d.get("phrase") == self.approval_phrase(task_id, plan_hash)
        except Exception: return False

    def record_approval(self, task_id, plan_hash, phrase, interactive):
        if not interactive: raise GovernanceViolation("L3 approval requires an interactive terminal")
        if not re.fullmatch(r"[A-Za-z0-9_.+\-]{1,100}", task_id): raise GovernanceViolation("invalid approval id")
        if phrase != self.approval_phrase(task_id, plan_hash): raise GovernanceViolation("approval phrase mismatch")
        d = {"task": task_id, "plan_hash": plan_hash, "by": "human", "phrase": phrase, "ts": now()}
        d["mac"] = hmac.new(self._approval_key(True), json.dumps(d, sort_keys=True).encode(), hashlib.sha256).hexdigest()
        write_private(self.approvals / f"{task_id}.json", json.dumps(d).encode())

    def task_gate(self, task, plan_hash):
        """None if the task may proceed; otherwise a reason requiring human approval."""
        if task["governance_level"] == "L3" and not self.has_approval(task["id"], plan_hash):
            return "L3 decision: explicit human approval required"
        return None

    # ---- commands
    def check_command(self, argv, cwd=None):
        if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(a, str) for a in argv):
            raise GovernanceViolation("commands must be argv lists (no shell)")
        exe = pathlib.PurePath(argv[0]).name.lower()
        if exe.endswith(".exe"): exe = exe[:-4]
        exe = re.sub(r"[\d.]+$", "", exe) if exe.startswith("python") and exe != "python3" else exe
        if exe in DENY_EXE or exe not in ALLOW_EXE: raise GovernanceViolation(f"executable not allowed: {argv[0]}")
        rest = argv[1:]
        if exe in ("python", "python3"):
            r = list(rest)
            while r and r[0] in ("-I", "-B", "-u", "-E", "-s", "-S", "-X", "-q") : r.pop(0)
            if r[:1] == ["-m"] and len(r) > 1 and r[1] in PY_OK_MODULES: pass
            elif r and not r[0].startswith("-") and r[0].endswith(".py"): self.check_path(r[0], write=False, base=cwd)
            else: raise GovernanceViolation(f"python invocation not allowed: {' '.join(rest[:3])}")
        elif exe == "node":
            if not rest or not (rest[0] == "--test" or rest[0].endswith((".mjs", ".js"))):
                raise GovernanceViolation("node: only --test or workspace scripts")
            if any(a in ("-e", "--eval", "-p", "--print", "--import", "--require", "-r") for a in rest):
                raise GovernanceViolation("node: eval/preload flags denied")
        elif exe == "git":
            i = 0
            if rest[:1] and rest[0].startswith("-"): raise GovernanceViolation("git: global options denied")
            sub = rest[0] if rest else ""
            if sub not in GIT_OK: raise GovernanceViolation(f"git subcommand not allowed: {sub}")
            own_wt = sub == "worktree" and rest[1:2] == ["remove"] and rest[-1:] and pathlib.Path(rest[-1]).resolve().is_relative_to(self.state_dir / "worktrees") and pathlib.Path(rest[-1]).resolve().parent == self.state_dir / "worktrees"
            bad = [a for a in rest if (a in GIT_DENY_ARGS or a.startswith("--force") or a.startswith("--git-dir")) and not (own_wt and a == "--force")]
            if bad: raise GovernanceViolation(f"git argument denied: {bad[0]}")
            if sub == "merge" and "--ff-only" not in rest: raise GovernanceViolation("git merge only with --ff-only")
            if sub == "branch" and any(a in ("-D", "-d", "-m", "-M") for a in rest) and not all(
                    a.startswith("ahc/") or a.startswith("-") for a in rest[1:]):
                raise GovernanceViolation("git branch delete/rename only for ahc/* branches")
            if sub == "tag" and any(a in ("-d", "-f") for a in rest) and not all(a.startswith("ahc") or a.startswith("-") for a in rest[1:]):
                raise GovernanceViolation("git tag delete only for ahc* tags")
        return True

    # ---- paths
    def _rel(self, path, base=None):
        b = pathlib.Path(base).resolve() if base else self.ws
        p = (b / path).resolve() if not os.path.isabs(path) else pathlib.Path(path).resolve()
        try: return p, p.relative_to(b)
        except ValueError: raise GovernanceViolation(f"path escapes workspace: {path}")

    def check_path(self, path, write=False, base=None):
        p, rel = self._rel(path, base)
        r = rel.as_posix()
        name = p.name
        if any(fnmatch.fnmatch(name, s) or fnmatch.fnmatch(r, s) for s in SECRET_PATTERNS):
            raise GovernanceViolation(f"secret-like path denied: {r}")
        if write and (r == ".git" or r.startswith(".git/") or r.startswith(".ahc-development")):
            raise GovernanceViolation(f"write denied: {r}")
        if ".git" in rel.parts: raise GovernanceViolation(f"git internals denied: {r}")
        return r

    def is_protected(self, rel):
        rel = rel.replace("\\", "/")
        return any(fnmatch.fnmatch(rel, g) for g in PROTECTED)

    def check_write_set(self, rels):
        """Returns (ok_paths, needs_l3 list). Raises on forbidden paths."""
        needs = []
        for r in rels:
            self.check_path(r, write=True)
            if self.is_protected(r): needs.append(r)
        return needs
