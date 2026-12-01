from __future__ import annotations

from pathlib import Path
from typing import Any

from .. import audit
from ..auth import ActorContext
from ..backup import create_backup
from ..security import permissions as perm
from .base import BaseService


class BackupService(BaseService):
    def __init__(self, db, backup_dir: Path):
        super().__init__(db)
        self.backup_dir = Path(backup_dir)

    def create(self, ctx: ActorContext) -> dict[str, Any]:
        with self._guard(ctx, "backup.create", "backup"):
            with self.db.read() as conn:
                perm.clearance(conn, ctx, "backup", "create")  # human-only by AI_FORBIDDEN
            path, manifest = create_backup(self.db, self.backup_dir)
            with self.db.write() as conn:
                audit.append(conn, ctx, "backup.create", "backup", None, detail={
                    "backup_file": path.name, "head_seq": manifest["audit_head"]["seq"],
                    "schema_version": manifest["schema_version"]})
        return {"file": path.name, "directory": str(self.backup_dir), "manifest": manifest}
