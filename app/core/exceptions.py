# Application-level exception hierarchy. Raising one of these anywhere in
# route/service code is how the app signals an intentional error condition;
# app/core/handlers.py is what turns them into the standard HTTP response.
from __future__ import (
    annotations,  # not strictly needed here (no forward-referenced hints), kept for consistency with the rest of app/core
)


class AppError(Exception):
    """Base for every error the app raises on purpose. core/handlers.py turns
    every AppError into the single response shape
    {error: {code, message, details, request_id}}."""

    code: str = (
        "internal_error"  # machine-readable error code sent in the response body; subclasses override this
    )
    status_code: int = (
        500  # HTTP status code the handler will respond with; subclasses override this
    )

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message)  # so str(exc) / logging.exception still show a sensible message
        self.message = message  # human-readable message, echoed into the response body
        self.details = (
            details or {}
        )  # optional structured extra info (e.g. which field failed); defaults to an empty dict, never None


class NotFoundError(AppError):
    code = "not_found"  # e.g. requested host/job/target doesn't exist
    status_code = 404


class ConflictError(AppError):
    code = "conflict"  # e.g. duplicate target, or an action that conflicts with current state
    status_code = 409


class ForbiddenError(AppError):
    code = "forbidden"  # authenticated, but the caller's role doesn't permit this action (see require_role())
    status_code = 403


class UnauthorizedError(AppError):
    code = "unauthorized"  # missing/invalid/expired credentials - raised by app/core/security.py's decode_token()
    status_code = 401


class ValidationAppError(AppError):
    code = "validation_error"  # app-level validation failure distinct from FastAPI's own RequestValidationError
    status_code = 422


class ExternalServiceError(AppError):
    code = "external_service_error"  # a dependency (Vault, etc.) failed or is unreachable - raised by app/core/vault.py's check_connection()
    status_code = 503
