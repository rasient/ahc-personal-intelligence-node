"""Start the REAL ahc_node.api.app.create_app for browser tests (0.4.0).
With real FastAPI installed it is the genuine stack; if fastapi is missing, tests/compat/fastapi (test-only shim) is used.
usage: python -I run_server.py DATA_DIR PORT TOKEN_FILE"""
import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
SHIM = importlib.util.find_spec("fastapi") is None
if SHIM:
    sys.path.insert(0, str(ROOT / "tests" / "compat"))
import uvicorn  # noqa: E402

from ahc_node import bootstrap  # noqa: E402
from ahc_node.api.app import create_app  # noqa: E402
from ahc_node.config import Settings  # noqa: E402
from ahc_node.node import Node  # noqa: E402

if os.environ.get("AHC_TEST_FAKE_AI") == "1":
    # TEST-ONLY: deterministic stand-in for a local model so browser tests never need Ollama (no socket is opened).
    from ahc_node import ai as _ai

    def _fake(provider, model, messages):
        sysmsg = messages[0]["content"]
        if sysmsg.startswith("Solve"):
            return "VERDICT: AGREE\nSolver: looks fine."
        if sysmsg.startswith("Independently critique"):
            return "VERDICT: CONCERNS\nReviewer: the cost is not covered."
        if sysmsg.startswith("Synthesize"):
            return "VERDICT: CONCERNS\nSynthesis: open point on cost."
        if sysmsg.startswith("List at most 5"):
            return "- Fake next step one\n- Fake next step two"
        return "Fake local answer."

    _ai.generate = _fake

data_dir, port, token_file = sys.argv[1], int(sys.argv[2]), sys.argv[3]
settings = Settings(data_dir=Path(data_dir), port=port, allowed_hosts=("localhost", "127.0.0.1"))
node = Node(settings)
node.initialize()
token = bootstrap.ensure_owner(node.db)
Path(token_file).write_text(token)
print("fastapi shim" if SHIM else "real fastapi", flush=True)
uvicorn.run(create_app(settings, node), host="127.0.0.1", port=port, log_level="warning")
