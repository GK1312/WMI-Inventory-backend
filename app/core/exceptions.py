from __future__ import (
    annotations,
)


class AppError(Exception):

    code: str = "internal_error"
    status_code: int = 500

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(AppError):
    code = "not_found"
    status_code = 404


class ConflictError(AppError):
    code = "conflict"
    status_code = 409


class ForbiddenError(AppError):
    code = "forbidden"
    status_code = 403


class UnauthorizedError(AppError):
    code = "unauthorized"
    status_code = 401


class ValidationAppError(AppError):
    code = "validation_error"
    status_code = 422


class ExternalServiceError(AppError):
    code = "external_service_error"
    status_code = 503
