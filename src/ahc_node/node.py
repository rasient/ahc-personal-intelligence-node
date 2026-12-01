from __future__ import annotations

from .config import Settings
from .db import Database
from .services.admin import AdminService
from .services.audit_service import AuditService
from .services.backup_service import BackupService
from .services.decisions import DecisionService
from .services.export import ExportService
from .services.memory import MemoryService
from .services.lifecycle import LifecycleService
from .services.tasks import TaskService
from .services.links import LinkService, ContradictionService
from .services.decision_intel import DecisionIntelService
from .services.dashboard import DashboardService


class Node:
    """Composition root. Transport-independent: the REST API is just one front end for this."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.db = Database(settings.db_path)
        self.memory = MemoryService(self.db)
        self.lifecycle = LifecycleService(self.db)
        self.decisions = DecisionService(self.db)
        self.admin = AdminService(self.db)
        self.audit = AuditService(self.db)
        self.export = ExportService(self.db)
        self.backups = BackupService(self.db, settings.backup_dir)
        self.tasks = TaskService(self.db)
        self.links = LinkService(self.db)
        self.contradictions = ContradictionService(self.db)
        self.decision_intel = DecisionIntelService(self.db)
        self.dashboard = DashboardService(self.db, self)

    def initialize(self) -> None:
        self.db.initialize()
