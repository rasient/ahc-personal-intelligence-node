import time
from .common import BudgetExceeded


class Budget:
    """Per-task and global limits. Exceeding a limit raises BudgetExceeded; callers stop the task (never retry silently)."""
    def __init__(self, state, task_id, limits, global_limits=None):
        self.s, self.t, self.l, self.g = state, task_id, limits, global_limits or {}
        self.t0 = time.monotonic()

    def _cap(self, name, limit, by):
        if limit is not None and limit >= 0 and self.s.counter(self.t, name) + by > limit:
            raise BudgetExceeded(f"{self.t}: {name} budget exceeded ({limit})")
        g = self.g.get(name)
        if g is not None and self.s.counter("_global", name) + by > g: raise BudgetExceeded(f"global {name} budget exceeded ({g})")

    def charge(self, name, by=1):
        self._cap(name, {"ai_calls": self.l.get("max_ai_calls"), "repairs": self.l.get("max_repairs"), "tokens": self.l.get("max_tokens")}.get(name), by)
        self.s.bump(self.t, name, by); self.s.bump("_global", name, by)

    def check_time(self):
        if self.l.get("timeout_s") and time.monotonic() - self.t0 > self.l["timeout_s"]:
            raise BudgetExceeded(f"{self.t}: wall-time budget exceeded ({self.l['timeout_s']}s)")

    @staticmethod
    def estimate_tokens(text): return max(1, len(text) // 4)
