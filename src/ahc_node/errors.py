"""Exception hierarchy. Every error maps to a stable machine-readable code and HTTP status.

Error messages must never contain user content (titles, memory text, search queries): they can end
up in logs and API responses.
"""
from __future__ import annotations


class AHCError(Exception):
    code = "internal_error"
    http_status = 500
    public_message = "Internal error."
    expose_message = True

    def __init__(self, message: str | None = None, *, reason: str | None = None, **extra):
        self.message = message or self.public_message
        super().__init__(self.message)
        self.reason = reason or self.code
        self.extra = extra


class ConfigError(AHCError):
    code = "config_error"
    http_status = 500


class MigrationError(AHCError):
    code = "migration_error"
    http_status = 500


class ValidationFailed(AHCError):
    code = "validation_error"
    http_status = 422
    public_message = "Invalid input."


class AuthenticationFailed(AHCError):
    code = "authentication_failed"
    http_status = 401
    public_message = "Authentication required."
    expose_message = False


class Forbidden(AHCError):
    """Permission or governance denial. `reason` is a short code (never user content).

    masked=True means: tell the caller "not found" instead, so existence of data above the
    caller's clearance is not leaked. The denial is still audited with the real reason.
    """

    code = "forbidden"
    http_status = 403
    public_message = "Operation not permitted."
    expose_message = False

    def __init__(self, message: str | None = None, *, reason: str | None = None, masked: bool = False, **extra):
        super().__init__(message, reason=reason, **extra)
        self.masked = masked


class GovernanceViolation(Forbidden):
    code = "governance_violation"


class NotFound(AHCError):
    code = "not_found"
    http_status = 404
    public_message = "Not found."


class Conflict(AHCError):
    code = "version_conflict"
    http_status = 409
    public_message = "The resource was modified; reload and retry."


class InvalidTransition(AHCError):
    code = "invalid_transition"
    http_status = 409
    public_message = "This state transition is not allowed."


class BackupError(AHCError):
    code = "backup_error"
    http_status = 400
    public_message = "Backup or restore failed."


class BudgetExceeded(AHCError):
    code = "budget_exceeded"
    http_status = 429
    public_message = "Local AI run budget for today is used up."
