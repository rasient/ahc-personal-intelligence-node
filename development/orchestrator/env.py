"""Environment probe: facts only, never installs, never contacts external hosts."""
import importlib, importlib.util, platform, shutil, socket, subprocess, sys


def _loopback_open(port, timeout=0.3):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout): return True
    except OSError: return False


def probe(skip_slow=False):
    f = {"python": platform.python_version(), "os": platform.system(), "arch": platform.machine()}
    f["linux_host"] = f["os"] == "Linux"; f["windows_host"] = f["os"] == "Windows"; f["macos_host"] = f["os"] == "Darwin"
    f["node"] = bool(shutil.which("node")); f["git"] = bool(shutil.which("git"))
    f["fastapi_real"] = False; f["fastapi_mode"] = "shim-or-missing"
    if importlib.util.find_spec("fastapi") is not None:
        try:
            import fastapi
            real = "compat" not in (getattr(fastapi, "__file__", "") or "")
            f["fastapi_real"] = real; f["fastapi_mode"] = "real" if real else "shim"; f["fastapi_version"] = getattr(fastapi, "__version__", "?")
        except Exception: pass
    f["sqlcipher"] = False
    for mod in ("sqlcipher3", "pysqlcipher3"):
        if importlib.util.find_spec(mod):
            try:
                m = importlib.import_module(mod + ".dbapi2"); c = m.connect(":memory:"); v = c.execute("PRAGMA cipher_version").fetchone()
                f["sqlcipher"] = bool(v and v[0]); f["sqlcipher_version"] = v[0] if v else None
            except Exception: pass
    f["docker_daemon"] = False
    if shutil.which("docker") and not skip_slow:
        try: f["docker_daemon"] = subprocess.run(["docker", "info"], capture_output=True, timeout=8).returncode == 0
        except Exception: pass
    f["codex_cli"] = bool(shutil.which("codex")); f["claude_cli"] = bool(shutil.which("claude"))
    f["ollama"] = bool(shutil.which("ollama")) or _loopback_open(11434)
    f["native_keystore"] = False      # no AHC keystore adapter is integrated yet; only a missing adapter is a blocker, not the OS
    f["ci_remote"] = False            # remote CI results can only be attested by a human (not producible locally)
    f["multi_platform"] = False       # needs evidence from >= 3 distinct OS hosts
    f["human_attestation"] = False
    f["package_network"] = False      # installs need an explicit L3 `network` approval; never probed
    f["browser_e2e"] = False
    if f["node"] and shutil.which("npm"):
        try:
            root = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True, timeout=15).stdout.strip()
            f["browser_e2e"] = bool(root) and subprocess.run(["node", "-e", "require.resolve('playwright')"], capture_output=True,
                                                             timeout=15, env={**__import__('os').environ, "NODE_PATH": root}).returncode == 0
        except Exception: pass
    f["ai_provider"] = False          # filled in by providers.available()
    return f
