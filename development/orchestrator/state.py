"""Durable, auditable task state: SQLite + hash-chained transition log + HMAC-authenticated evidence.

Honest limit: the HMAC key lives next to the database. This detects accidental corruption and edits that do not know the
key (e.g. an AI that writes files but is not given the key); it is NOT protection against an attacker with full access to
the state directory. Keep the state directory outside any AI-writable path (governance denies writes to it).
"""
import hmac, hashlib, json, os, secrets, sqlite3, threading
from .private import read_private
from .common import StateError, Locked, canon, now, sha256_bytes

STATES = ["PENDING", "READY", "RUNNING", "TESTING", "REVIEWING", "REPAIRING", "BLOCKED",
          "HUMAN_APPROVAL_REQUIRED", "COMPLETED", "FAILED"]
ALLOWED = {
    "PENDING": {"READY", "BLOCKED", "HUMAN_APPROVAL_REQUIRED"},
    "READY": {"RUNNING", "BLOCKED", "HUMAN_APPROVAL_REQUIRED"},
    "RUNNING": {"TESTING", "REPAIRING", "BLOCKED", "FAILED", "READY", "HUMAN_APPROVAL_REQUIRED"},
    "TESTING": {"REVIEWING", "REPAIRING", "COMPLETED", "BLOCKED", "FAILED", "READY"},
    "REVIEWING": {"COMPLETED", "REPAIRING", "BLOCKED", "FAILED", "READY"},
    "REPAIRING": {"TESTING", "BLOCKED", "FAILED", "READY", "HUMAN_APPROVAL_REQUIRED"},
    "BLOCKED": {"READY", "HUMAN_APPROVAL_REQUIRED", "PENDING"},
    "HUMAN_APPROVAL_REQUIRED": {"READY", "BLOCKED"},
    "FAILED": {"READY"},               # only through explicit `retry`
    "COMPLETED": {"PENDING"},          # only actor=plan_change (invalidation)
}
IN_FLIGHT = {"RUNNING", "TESTING", "REVIEWING", "REPAIRING"}
_TOKEN = object()  # evidence can only be created by orchestrator code that imports this module's Evidence API


class State:
    def __init__(self, directory):
        self.dir = os.fspath(directory); os.makedirs(self.dir, mode=0o700, exist_ok=True)
        self.lock = threading.RLock()
        kp = os.path.join(self.dir, "hmac.key")
        if not os.path.exists(kp):
            fd = os.open(kp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as f: f.write(secrets.token_bytes(32))
        self.key = read_private(kp, 32)
        if len(self.key) != 32: raise StateError("invalid evidence key")
        self.db = sqlite3.connect(os.path.join(self.dir, "state.db"), isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            reason TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS transitions(seq INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT, frm TEXT, "to" TEXT,
            reason TEXT, actor TEXT, ts TEXT, prev TEXT, hash TEXT);
        CREATE TABLE IF NOT EXISTS evidence(id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT, check_id TEXT, kind TEXT,
            passed INTEGER, data TEXT, ts TEXT, mac TEXT, after_seq INTEGER);
        CREATE TABLE IF NOT EXISTS counters(task TEXT, name TEXT, value REAL, PRIMARY KEY(task,name));
        """)

    # ---- plan binding
    def sync_plan(self, plan):
        """Register tasks. If the plan hash changed, completed tasks whose definition changed are invalidated."""
        with self.lock:
            old = self.meta("plan_hash")
            defs = json.loads(self.meta("task_defs") or "{}")
            for tid in plan.order:
                d = sha256_bytes(canon(plan.tasks[tid]).encode())
                row = self.db.execute("SELECT status FROM tasks WHERE id=?", (tid,)).fetchone()
                if row is None:
                    self.db.execute("INSERT INTO tasks(id,status,updated) VALUES(?,?,?)", (tid, "PENDING", now()))
                    self._log(tid, None, "PENDING", "registered", "plan")
                elif defs.get(tid) not in (None, d):
                    if row["status"] == "COMPLETED": self.transition(tid, "PENDING", "task definition changed", actor="plan_change")
                    elif row["status"] in IN_FLIGHT: self.transition(tid, "READY", "task definition changed", actor="plan_change")
                defs[tid] = d
            self.set_meta("task_defs", json.dumps(defs)); self.set_meta("plan_hash", plan.hash)
            return old

    def meta(self, k):
        r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone(); return r and r["v"]
    def set_meta(self, k, v): self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))

    # ---- queries
    def status(self, tid): return self.db.execute("SELECT status FROM tasks WHERE id=?", (tid,)).fetchone()["status"]
    def row(self, tid): return dict(self.db.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone())
    def all(self): return {r["id"]: dict(r) for r in self.db.execute("SELECT * FROM tasks")}
    def transitions(self, tid=None):
        q = "SELECT * FROM transitions" + (" WHERE task=?" if tid else "") + " ORDER BY seq"
        return [dict(r) for r in self.db.execute(q, (tid,) if tid else ())]

    # ---- transitions
    def _log(self, tid, frm, to, reason, actor):
        last = self.db.execute("SELECT hash FROM transitions ORDER BY seq DESC LIMIT 1").fetchone()
        prev = last["hash"] if last else "0" * 64
        ts = now()
        h = sha256_bytes(canon([tid, frm, to, reason, actor, ts, prev]).encode())
        self.db.execute('INSERT INTO transitions(task,frm,"to",reason,actor,ts,prev,hash) VALUES(?,?,?,?,?,?,?,?)',
                        (tid, frm, to, reason, actor, ts, prev, h))
        return self.db.execute("SELECT last_insert_rowid()").fetchone()[0]

    def transition(self, tid, to, reason, actor="orchestrator", expect=None, required_checks=None):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                cur = self.status(tid)
                if expect is not None and cur != expect: raise StateError(f"{tid}: expected {expect}, found {cur}")
                if to not in ALLOWED.get(cur, set()): raise StateError(f"{tid}: illegal transition {cur} -> {to}")
                if cur == "COMPLETED" and actor != "plan_change": raise StateError("COMPLETED is terminal")
                if cur == "FAILED" and actor not in ("retry", "plan_change"): raise StateError("FAILED needs explicit retry")
                if to == "COMPLETED": self._require_evidence(tid, required_checks)
                seq = self._log(tid, cur, to, reason, actor)
                attempts = "attempts=attempts+1," if to == "RUNNING" else ""
                self.db.execute(f"UPDATE tasks SET {attempts}status=?,reason=?,updated=? WHERE id=?", (to, reason, now(), tid))
                self.db.execute("COMMIT"); return seq
            except BaseException:
                self.db.execute("ROLLBACK"); raise

    def _require_evidence(self, tid, required):
        if not required: raise StateError(f"{tid}: COMPLETED needs at least one verified check")
        start = self.db.execute("SELECT MAX(seq) s FROM transitions WHERE task=? AND \"to\"='RUNNING'", (tid,)).fetchone()["s"]
        if start is None: raise StateError(f"{tid}: never ran")
        for cid in required:
            r = self.db.execute("SELECT * FROM evidence WHERE task=? AND check_id=? AND after_seq>=? ORDER BY id DESC LIMIT 1",
                                (tid, cid, start)).fetchone()
            if r is None or not r["passed"]: raise StateError(f"{tid}: no passing evidence for check {cid}")
            if not self._mac_ok(r): raise StateError(f"{tid}: evidence for {cid} failed authentication")

    # ---- evidence
    def _mac(self, tid, cid, kind, passed, data, ts):
        return hmac.new(self.key, canon([tid, cid, kind, passed, data, ts]).encode(), hashlib.sha256).hexdigest()
    def _mac_ok(self, r): return hmac.compare_digest(r["mac"], self._mac(r["task"], r["check_id"], r["kind"], r["passed"], r["data"], r["ts"]))

    def add_evidence(self, tid, check_id, kind, passed, data, _token=None):
        if _token is not _TOKEN: raise StateError("evidence may only be recorded by the orchestrator executor path")
        with self.lock:
            ts = now(); d = canon(data)
            seq = self.db.execute("SELECT COALESCE(MAX(seq),0) s FROM transitions").fetchone()["s"]
            self.db.execute("INSERT INTO evidence(task,check_id,kind,passed,data,ts,mac,after_seq) VALUES(?,?,?,?,?,?,?,?)",
                            (tid, check_id, kind, int(bool(passed)), d, ts, self._mac(tid, check_id, kind, int(bool(passed)), d, ts), seq))

    def evidence(self, tid):
        return [dict(r) | {"data": json.loads(r["data"])} for r in self.db.execute("SELECT * FROM evidence WHERE task=? ORDER BY id", (tid,))]

    # ---- counters (budgets)
    def counter(self, tid, name):
        r = self.db.execute("SELECT value FROM counters WHERE task=? AND name=?", (tid, name)).fetchone(); return r["value"] if r else 0
    def bump(self, tid, name, by=1):
        with self.lock:
            self.db.execute("INSERT INTO counters VALUES(?,?,?) ON CONFLICT(task,name) DO UPDATE SET value=value+?", (tid, name, by, by))
            return self.counter(tid, name)

    # ---- recovery / integrity
    def recover(self):
        """Tasks left in-flight by a dead run go back to READY (never silently to COMPLETED)."""
        out = []
        for tid, r in self.all().items():
            if r["status"] in IN_FLIGHT:
                self.transition(tid, "READY", f"interrupted in {r['status']}", actor="recovery"); out.append(tid)
        return out

    def verify(self):
        problems = []; prev = "0" * 64
        for r in self.transitions():
            h = sha256_bytes(canon([r["task"], r["frm"], r["to"], r["reason"], r["actor"], r["ts"], prev]).encode())
            if r["prev"] != prev or r["hash"] != h: problems.append(f"transition chain broken at seq {r['seq']}")
            prev = r["hash"]
        for r in self.db.execute("SELECT * FROM evidence"):
            if not self._mac_ok(r): problems.append(f"evidence {r['id']} ({r['task']}/{r['check_id']}) MAC mismatch")
        cur = {r["id"]: r["status"] for r in self.db.execute("SELECT id,status FROM tasks")}
        last = {}
        for r in self.transitions(): last[r["task"]] = r["to"]
        for t, s in cur.items():
            if last.get(t) != s: problems.append(f"task {t}: status {s} not backed by transition log ({last.get(t)})")
            if s == "COMPLETED":
                if not any(e["passed"] for e in self.evidence(t)): problems.append(f"task {t}: COMPLETED without evidence")
        return problems


class RunLock:
    """Single active orchestrator per state dir. Stale locks are only removed when the owning pid is gone."""
    def __init__(self, directory): self.path = os.path.join(os.fspath(directory), "run.lock"); self.held = False

    @staticmethod
    def pid_alive(pid):
        if pid <= 0: return False
        if os.name == "nt":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not h: return False
            ctypes.windll.kernel32.CloseHandle(h); return True
        try: os.kill(pid, 0)
        except ProcessLookupError: return False
        except PermissionError: return True
        return True

    def acquire(self):
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "w") as f: json.dump({"pid": os.getpid(), "started": now()}, f)
                self.held = True; return
            except FileExistsError:
                try: info = json.load(open(self.path))
                except Exception: info = {"pid": -1}
                if self.pid_alive(int(info.get("pid", -1))) and info.get("pid") != os.getpid():
                    raise Locked(f"another orchestrator run is active (pid {info['pid']})")
                os.unlink(self.path)  # owner is dead -> stale
        raise Locked("could not acquire run lock")

    def release(self):
        if self.held:
            try: os.unlink(self.path)
            except FileNotFoundError: pass
            self.held = False
    def __enter__(self): self.acquire(); return self
    def __exit__(self, *a): self.release()
