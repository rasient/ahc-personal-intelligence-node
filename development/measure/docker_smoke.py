#!/usr/bin/env python3
"""Container smoke test (needs Docker daemon): capabilities + init run as non-root with no network. Exit 0 only if all pass."""
import subprocess, sys
def run(*a):
    r = subprocess.run(["docker", "run", "--rm", "--network", "none", "ahc-node:orchestrator-test", *a], capture_output=True, text=True, timeout=120); print(a, r.returncode); return r
ok = run("capabilities").returncode == 0 and run("init").returncode == 0
who = subprocess.run(["docker", "run", "--rm", "--entrypoint", "id", "ahc-node:orchestrator-test", "-u"], capture_output=True, text=True, timeout=60)
print("uid", who.stdout.strip()); sys.exit(0 if ok and who.stdout.strip() not in ("", "0") else 1)
