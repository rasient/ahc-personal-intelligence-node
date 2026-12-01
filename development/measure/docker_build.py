#!/usr/bin/env python3
"""Builds the image (needs a running Docker daemon; protected file). Exit 0 only if the build succeeded."""
import pathlib, shutil, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
if not shutil.which("docker"): print("docker CLI missing"); sys.exit(1)
sys.exit(subprocess.run(["docker", "build", "-t", "ahc-node:orchestrator-test", str(ROOT)], timeout=850).returncode)
