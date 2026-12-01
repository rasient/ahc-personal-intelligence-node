"""Use the TEST-ONLY FastAPI shim (tests/compat/fastapi) only when the real FastAPI is not importable."""
import importlib.util
import sys
from pathlib import Path

if importlib.util.find_spec("fastapi") is None:
    sys.path.insert(0, str(Path(__file__).parent / "compat"))
    import fastapi  # noqa: F401  (the shim)
