"""Static web UI (PWA) served same-origin under /ui/ (AHC 0.1.3).

Design rules (see docs/SECURITY_013.md):
* only an explicit allow-list of packaged files is served (no filesystem path from the request is used);
* every response carries a strict Content-Security-Policy, no framing, no referrer;
* the UI adds NO data endpoints: all data goes through the existing /v1 API with its own authorization.
"""
from __future__ import annotations

from pathlib import Path

UI_DIR = Path(__file__).parent / "ui"

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; manifest-src 'self'; worker-src 'self'; font-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
          ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
          ".webmanifest": "application/manifest+json; charset=utf-8"}


def _load() -> dict[str, tuple[bytes, str]]:
    files: dict[str, tuple[bytes, str]] = {}
    for p in sorted(UI_DIR.rglob("*")):
        if p.is_file() and p.suffix in _TYPES:
            files[p.relative_to(UI_DIR).as_posix()] = (p.read_bytes(), _TYPES[p.suffix])
    return files


def asset_names() -> list[str]:
    return sorted(_load())


class _UIApp:
    def __init__(self) -> None:
        self.files = _load()

    async def __call__(self, scope, receive, send):
        from starlette.responses import PlainTextResponse, Response  # imported lazily: constants/asset_names need no starlette

        if scope["type"] != "http":
            return
        method = scope["method"]
        if method not in ("GET", "HEAD"):
            resp: Response = PlainTextResponse("method not allowed", 405, {"Allow": "GET, HEAD"})
        else:
            rel = scope.get("path", "")
            root = scope.get("root_path", "")
            if root and rel.startswith(root):
                rel = rel[len(root):]
            rel = rel.lstrip("/") or "index.html"
            hit = self.files.get(rel)  # exact allow-list lookup: '..', '%2e', backslashes simply miss
            if hit is None:
                resp = PlainTextResponse("not found", 404)
            else:
                body, ctype = hit
                resp = Response(b"" if method == "HEAD" else body, media_type=None,
                                headers={"Content-Type": ctype, "Content-Length": str(len(body))})
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        resp.headers["Cache-Control"] = "no-cache"  # the service worker, not the HTTP cache, owns offline shell caching
        await resp(scope, receive, send)


def mount_ui(app) -> None:
    """Mount the UI at /ui and redirect / to it. Works with FastAPI and plain Starlette apps."""
    from starlette.responses import RedirectResponse

    async def root(request):
        return RedirectResponse("/ui/", status_code=307)

    app.add_route("/", root, methods=["GET"], include_in_schema=False)
    app.mount("/ui", _UIApp(), name="ui")
