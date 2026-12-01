from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from .. import audit
from ..auth import ActorContext
from ..db import Database
from ..errors import Forbidden, NotFound


class BaseService:
    def __init__(self, db: Database):
        self.db = db

    @contextmanager
    def _guard(self, ctx: ActorContext, action: str, rtype: str, rid: Any = None) -> Iterator[None]:
        """Wrap a whole operation (including its `with db.write()` block). When a permission or
        governance denial propagates out, the data transaction has already been rolled back; the
        denial is then audited in its own transaction with a reason code only (requirement 19)."""
        try:
            yield
        except Forbidden as exc:
            audit.record_denial(self.db, ctx, action, rtype, rid, exc.reason)
            if exc.masked:
                raise NotFound() from None
            raise
