"""Local-only Git operations through the governed executor. No remotes, no push, no force, no history rewriting."""
import os, pathlib, re, shutil
from .common import GovernanceViolation, OrchestratorError

IDENT = {"GIT_AUTHOR_NAME": "AHC Orchestrator", "GIT_AUTHOR_EMAIL": "orchestrator@localhost",
         "GIT_COMMITTER_NAME": "AHC Orchestrator", "GIT_COMMITTER_EMAIL": "orchestrator@localhost",
         "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
_BRANCH = re.compile(r"^ahc/[A-Za-z0-9._-]{1,60}$")


class GitConflict(OrchestratorError): pass


class GitManager:
    def __init__(self, executor, workspace, worktree_root):
        self.x, self.ws, self.wt_root = executor, pathlib.Path(workspace).resolve(), pathlib.Path(worktree_root).resolve()

    def git(self, *args, cwd=None, ok=(0,), timeout=60):
        r = self.x.run(["git", *args], cwd=cwd or self.ws, timeout=timeout, env_extra=IDENT, label="git-" + args[0])
        if r["exit"] not in ok: raise OrchestratorError(f"git {args[0]} failed ({r['exit']}): {self.x.tail(r, 600)}")
        return self.x.tail(r, 20000)

    def is_repo(self, cwd=None):
        r = self.x.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=cwd or self.ws, env_extra=IDENT, label="git-probe")
        return r["exit"] == 0 and (cwd or self.ws) is not None and (pathlib.Path(cwd or self.ws) / ".git").exists()

    def has_commits(self):
        return self.x.run(["git", "rev-parse", "--verify", "HEAD"], cwd=self.ws, env_extra=IDENT, label="git-head")["exit"] == 0

    def init(self):
        """Create the repo and a baseline commit of the current tree (respecting .gitignore). Never touches an existing repo's history."""
        if not self.is_repo():
            self.git("init", "-q"); 
        if not self.has_commits():
            self.git("add", "-A"); self.git("commit", "-q", "-m", "AHC baseline snapshot (orchestrator init)")
        return self.head()

    def head(self): return self.git("rev-parse", "HEAD").strip()
    def branch(self): return self.git("symbolic-ref", "--short", "HEAD").strip()
    def dirty(self): return [l for l in self.git("status", "--porcelain").splitlines() if l.strip()]

    def new_worktree(self, task_id):
        if self.dirty(): pass  # user changes stay untouched in the main tree; the worktree starts from HEAD
        name = f"ahc/{task_id}"
        if not _BRANCH.match(name): raise GovernanceViolation("bad branch name")
        path = self.wt_root / task_id
        if path.exists(): raise OrchestratorError(f"worktree already exists: {path}")
        self.wt_root.mkdir(parents=True, exist_ok=True)
        self.git("worktree", "add", "-q", "-b", name, str(path), "HEAD")
        return path, name

    def diff(self, cwd): return self.git("diff", "--stat", "HEAD", cwd=cwd)

    def commit_all(self, cwd, message, task_id):
        self.git("add", "-A", cwd=cwd)
        if not self.git("status", "--porcelain", cwd=cwd).strip(): return None
        self.git("commit", "-q", "-m", f"{message}\n\nAHC-Task: {task_id}", cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd).strip()

    def checkpoint(self, task_id, label="done"):
        tag = f"ahc-checkpoint-{task_id}-{label}"
        self.git("tag", tag, "HEAD"); return tag

    def merge_ff(self, branch):
        """Fast-forward the base branch to the task branch only when the main tree is clean and history is linear."""
        if not _BRANCH.match(branch): raise GovernanceViolation("only ahc/* branches may be merged")
        if self.dirty(): raise GitConflict("main working tree has uncommitted (user) changes; leaving branch unmerged")
        base = self.git("merge-base", "HEAD", branch).strip()
        if base != self.head(): raise GitConflict("base branch moved; fast-forward impossible (conflict risk)")
        self.git("merge", "--ff-only", "-q", branch); return self.head()

    def discard_worktree(self, task_id):
        """Drop a failed attempt: only the orchestrator's own worktree + ahc/* branch."""
        path = self.wt_root / task_id
        if path.exists(): self.git("worktree", "remove", "--force", str(path), ok=(0, 128))
        self.x.run(["git", "branch", "-D", f"ahc/{task_id}"], cwd=self.ws, env_extra=IDENT, label="git-branch-D")
        if path.exists(): shutil.rmtree(path, ignore_errors=True)

    def local_tag(self, version):
        if not re.match(r"^\d+\.\d+\.\d+(-[a-z0-9.]+)?$", version): raise GovernanceViolation("bad version")
        self.git("tag", f"ahc-v{version}-local"); return f"ahc-v{version}-local"
