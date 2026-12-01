#!/usr/bin/env python3
"""Measured coverage gate (protected file). Line coverage via sys.monitoring (Python >= 3.12). Branch coverage is NOT measured
by this script, so the gate exits 1 until a real branch-coverage tool is wired in: an unmeasured value never passes."""
import os, pathlib, sys, trace
ROOT = pathlib.Path(__file__).resolve().parents[2]
LINE_MIN = float(os.environ.get("AHC_LINE_MIN", "90"))
if sys.version_info < (3, 12): print("sys.monitoring unavailable (< 3.12): coverage NOT measured"); sys.exit(1)
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
import pytest
src = str(ROOT / "src" / "ahc_node") + os.sep; mon = sys.monitoring; T = mon.COVERAGE_ID; mon.use_tool_id(T, "ahc-cov"); hits = {}
def line(code, ln):
    if code.co_filename.startswith(src): hits.setdefault(code.co_filename, set()).add(ln)
    return mon.DISABLE
mon.register_callback(T, mon.events.LINE, line); mon.set_events(T, mon.events.LINE)
rc = pytest.main(["-q", "-p", "no:cacheprovider", str(ROOT / "tests")]); mon.set_events(T, 0)
tot = hit = 0
for r, _, fs in os.walk(src):
    for fn in fs:
        if fn.endswith(".py"):
            f = os.path.join(r, fn); ls = set(trace._find_executable_linenos(f)); tot += len(ls); hit += len(ls & hits.get(f, set()))
pct = 100 * hit / tot; print(f"line coverage {pct:.1f}% (min {LINE_MIN}); branch coverage: NOT MEASURED; pytest rc={rc}")
print("FAIL: branch coverage criterion (>= 80%) cannot be evaluated by this script"); sys.exit(1)   # unmeasured never passes
