#!/usr/bin/env python3
"""Cross-platform runner for the real-browser e2e suites (replaces the *.sh wrappers for orchestration).
usage: python tests/browser/run_suite.py {ui|ui040|client|sync} [OUT_DIR]
Needs node, Playwright (resolvable via `npm root -g`) and Chromium. Exit 0 only if the suite reports all checks passed."""
import json, os, pathlib, re, shutil, subprocess, sys, tempfile, time

ROOT = pathlib.Path(__file__).resolve().parents[2]; HERE = pathlib.Path(__file__).resolve().parent
SUITES = {  # name: (harness script, node script, port)
    "ui": ("run_server.py", "e2e.mjs", 18765), "ui040": ("run_server.py", "e2e040.mjs", 18766),
    "client": ("run_client_server.py", "e2e_client.mjs", 18767), "sync": ("run_sync_server.py", "e2e_sync.mjs", 18769)}


def main():
    name = sys.argv[1]; out = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp(prefix="ahc-e2e-"))
    out.mkdir(parents=True, exist_ok=True); harness, script, port = SUITES[name]
    env = dict(os.environ); env["NODE_PATH"] = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()
    d = pathlib.Path(tempfile.mkdtemp(prefix="ahc-e2e-data-"))
    srv_env = dict(env, AHC_TEST_FAKE_AI="1")
    args = {"ui": [str(d / "data"), str(port), str(d / "token")], "ui040": [str(d / "data"), str(port), str(d / "token")],
            "client": [str(d / "data"), str(port), str(d / "state.json")], "sync": [str(d), str(port)]}[name]
    log = open(out / "server.log", "wb")
    srv = subprocess.Popen([sys.executable, "-I", str(ROOT / "tests" / "harness" / harness), *args], stdout=log, stderr=subprocess.STDOUT, env=srv_env)
    try:
        ready = d / ("token" if name in ("ui", "ui040") else "state.json")
        for _ in range(100):
            if ready.exists() and ready.stat().st_size: break
            time.sleep(0.25)
        time.sleep(0.8)
        base = f"{'https' if name == 'client' else 'http'}://127.0.0.1:{port}"
        node_args = {"ui": [base, str(d / "token"), str(out)], "ui040": [base, str(d / "token"), str(out)],
                     "client": [base, str(d / "state.json"), str(d / "data"), str(ROOT)], "sync": [base, str(d), str(ROOT), str(out)]}[name]
        p = subprocess.run(["node", str(HERE / script), *node_args], env=env, capture_output=True, text=True, timeout=900)
        text = p.stdout + p.stderr; (out / f"e2e_{name}.log").write_text(text)
        print(text[-1500:])
        m = re.search(r"(\d+)/(\d+) checks passed", text)
        return 0 if p.returncode == 0 and m and m.group(1) == m.group(2) and int(m.group(2)) > 0 else 1
    finally:
        srv.terminate(); 
        try: srv.wait(10)
        except Exception: srv.kill()
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__": sys.exit(main())
