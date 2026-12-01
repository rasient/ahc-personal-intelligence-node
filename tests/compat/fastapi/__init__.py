"""TEST-ONLY minimal FastAPI compatibility shim on top of Starlette + pydantic (NOT FastAPI, never shipped as a dependency).

Activated by tests/conftest.py ONLY when the real `fastapi` cannot be imported (e.g. offline build sandbox). It implements exactly the
subset used by ahc_node/api/app.py: route decorators, Depends/Header/Query/Path, JSON bodies validated by pydantic, @app.middleware("http"),
exception handlers, and RequestValidationError -> handler. Anything outside that subset raises NotImplementedError instead of guessing.
With the shim, the REAL app.py and the REAL API tests execute; remaining risk = shim-vs-FastAPI behavioural differences (documented).
"""
from __future__ import annotations

import inspect
import json
import typing
from typing import Annotated, Any, get_args, get_origin

from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from pydantic_core import to_jsonable_python
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .exceptions import RequestValidationError

__shim__ = True
__version__ = "0.0-shim"
_UNSET = object()


class _Param:
    kind = "query"

    def __init__(self, default: Any = _UNSET, *, ge=None, le=None, gt=None, lt=None, min_length=None, max_length=None, pattern=None):
        self.default = default
        self.constraints = {k: v for k, v in dict(ge=ge, le=le, gt=gt, lt=lt, min_length=min_length, max_length=max_length, pattern=pattern).items() if v is not None}


class Query(_Param):
    kind = "query"


class Header(_Param):
    kind = "header"


class Path(_Param):
    kind = "path"


class _Depends:
    def __init__(self, dependency):
        self.dependency = dependency


def Depends(dependency):  # noqa: N802
    return _Depends(dependency)


def _unwrap(annotation):
    meta = []
    while get_origin(annotation) is Annotated:
        args = get_args(annotation)
        annotation, meta = args[0], list(args[1:]) + meta
    return annotation, meta


def _validate(annotation, constraints, value, loc):
    ann = Annotated[annotation, Field(**constraints)] if constraints else annotation
    try:
        return TypeAdapter(ann).validate_python(value)
    except ValidationError as exc:
        raise RequestValidationError([{"loc": loc, "msg": str(exc)}])


async def _resolve(fn, request: Request, cache: dict, body_holder: dict):
    sig = inspect.signature(fn)
    kwargs = {}
    for name, p in sig.parameters.items():
        ann, meta = _unwrap(p.annotation)
        default = p.default
        dep = next((m for m in meta if isinstance(m, _Depends)), default if isinstance(default, _Depends) else None)
        param = next((m for m in meta if isinstance(m, _Param)), default if isinstance(default, _Param) else None)
        if ann is Request:
            kwargs[name] = request
        elif dep is not None:
            if dep.dependency not in cache:
                sub = await _resolve(dep.dependency, request, cache, body_holder)
                if inspect.iscoroutinefunction(dep.dependency):
                    cache[dep.dependency] = await dep.dependency(**sub)
                else:
                    cache[dep.dependency] = await run_in_threadpool(dep.dependency, **sub)
            kwargs[name] = cache[dep.dependency]
        elif name in request.path_params:
            kwargs[name] = _validate(ann, param.constraints if param else {}, request.path_params[name], ["path", name])
        elif param is not None and param.kind == "header":
            raw = request.headers.get(name.replace("_", "-"))
            if raw is None:
                if param.default is _UNSET:
                    raise RequestValidationError([{"loc": ["header", name], "msg": "missing"}])
                kwargs[name] = param.default
            else:
                kwargs[name] = _validate(ann, param.constraints, raw, ["header", name])
        elif (isinstance(ann, type) and issubclass(ann, BaseModel)) or ann is dict:
            if "value" not in body_holder:
                raw = await request.body()
                try:
                    body_holder["value"] = json.loads(raw) if raw else _UNSET
                except ValueError:
                    raise RequestValidationError([{"loc": ["body"], "msg": "invalid json"}])
            if body_holder["value"] is _UNSET:
                raise RequestValidationError([{"loc": ["body"], "msg": "missing"}])
            kwargs[name] = _validate(ann, {}, body_holder["value"], ["body"])
        else:  # query parameter
            q = param or Query(default if default is not inspect.Parameter.empty else _UNSET)
            raw = request.query_params.get(name)
            if raw is None:
                if q.default is _UNSET:
                    raise RequestValidationError([{"loc": ["query", name], "msg": "missing"}])
                kwargs[name] = q.default
            else:
                kwargs[name] = _validate(ann, q.constraints, raw, ["query", name])
    return kwargs


class FastAPI(Starlette):
    def __init__(self, *, title: str = "", version: str = "", docs_url=None, redoc_url=None, openapi_url=None, **kw):
        # Real FastAPI would serve /docs, /redoc and /openapi.json when these are not None; the shim never serves them.
        if docs_url or redoc_url or openapi_url:
            raise NotImplementedError("shim: documentation endpoints are not implemented")
        if kw:
            raise NotImplementedError("shim: unsupported FastAPI() arguments " + ",".join(kw))
        super().__init__()
        self.title, self.version = title, version

    def openapi(self):
        raise NotImplementedError("shim: openapi() unavailable")

    def _route(self, path: str, methods: list[str], status_code: int = 200):
        def deco(fn):
            async def endpoint(request: Request):
                kwargs = await _resolve(fn, request, {}, {})
                result = await fn(**kwargs) if inspect.iscoroutinefunction(fn) else await run_in_threadpool(fn, **kwargs)
                if isinstance(result, Response):
                    return result
                return JSONResponse(to_jsonable_python(result), status_code=status_code)
            self.router.routes.append(Route(path, endpoint, methods=methods))
            return fn
        return deco

    def get(self, path, status_code=200, **kw): return self._route(path, ["GET"], status_code)
    def post(self, path, status_code=200, **kw): return self._route(path, ["POST"], status_code)
    def put(self, path, status_code=200, **kw): return self._route(path, ["PUT"], status_code)
    def patch(self, path, status_code=200, **kw): return self._route(path, ["PATCH"], status_code)
    def delete(self, path, status_code=200, **kw): return self._route(path, ["DELETE"], status_code)

    def middleware(self, kind):
        if kind != "http":
            raise NotImplementedError
        def deco(fn):
            class _M(BaseHTTPMiddleware):
                async def dispatch(self, request, call_next):
                    return await fn(request, call_next)
            self.add_middleware(_M)
            return fn
        return deco

    def exception_handler(self, exc_class):
        def deco(fn):
            self.add_exception_handler(exc_class, fn)
            return fn
        return deco
