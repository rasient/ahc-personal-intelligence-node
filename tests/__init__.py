# 0.4.0: the same test-only FastAPI shim as in conftest.py, so `python -m unittest discover` works without pytest too.
# Used ONLY when the real fastapi package is not installed; with real fastapi nothing here changes.
import importlib.util
import sys
from pathlib import Path

if importlib.util.find_spec("fastapi") is None and importlib.util.find_spec("starlette") is not None:
    sys.path.insert(0, str(Path(__file__).parent / "compat"))
