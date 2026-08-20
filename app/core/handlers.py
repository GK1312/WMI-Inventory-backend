# Registers FastAPI exception handlers so every error path - app-raised
# AppErrors, FastAPI's own request-validation errors, Starlette HTTP
# exceptions, and any unexpected exception - all normalize to the one
# response shape {error: {code, message, details, request_id}}.
from __future__ import annotations  # lets the dict[str, object] hints below stay lazy

import structlog  # structured logger used to log app errors and unhandled exceptions
from fastapi import (  # FastAPI app type to register handlers on; Request for per-request context; status for HTTP codes
    FastAPI,
    Request,
    status,
)
from fastapi.exceptions import (
    RequestValidationError,  # raised automatically by FastAPI when request body/query/path validation fails
)
from fastapi.responses import JSONResponse  # the response type every handler here returns
from starlette.exceptions import (
    HTTPException as StarletteHTTPException,  # the underlying exception type FastAPI's own HTTPException is built on
)

from app.core.exceptions import (
    AppError,  # the app's own exception base class, handled specially below
)

logger = structlog.get_logger(
    __name__
)  # module-scoped structured logger, tagged with this module's name


def build_error_body(
    code: str, message: str, details: dict[str, object], request: Request
) -> dict[str, object]:
    """The one response shape every error takes, so the frontend's error
    interceptor never has to special-case where an error came from."""
    return {
        "error": {
            "code": code,  # machine-readable error code (e.g. "not_found", "validation_error")
            "message": message,  # human-readable message
            "details": details,  # structured extra info, error-type-specific (may be empty)
            "request_id": getattr(
                request.state, "request_id", None
            ),  # set by RequestIDMiddleware; None if that middleware hasn't run (shouldn't happen in practice)
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(
        AppError
    )  # catches every AppError subclass (NotFoundError, ConflictError, etc.)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        logger.warning(
            "app_error", code=exc.code, message=exc.message, path=request.url.path
        )  # warning level: expected/handled errors, not a 500-class incident
        return JSONResponse(
            status_code=exc.status_code,  # each AppError subclass carries its own HTTP status (404, 409, 403, 401, 422, 503)
            content=build_error_body(exc.code, exc.message, exc.details, request),
        )

    @app.exception_handler(
        RequestValidationError
    )  # catches Pydantic/FastAPI request-shape validation failures
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,  # standard FastAPI validation status code
            content=build_error_body(
                "validation_error",
                "Request validation failed",
                {"errors": exc.errors()},
                request,  # exc.errors() is Pydantic's structured per-field error list
            ),
        )

    @app.exception_handler(
        StarletteHTTPException
    )  # catches raw HTTPException raises (e.g. from routing/auth internals) not covered by AppError
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,  # preserve whatever status code the HTTPException was raised with
            content=build_error_body("http_error", str(exc.detail), {}, request),
        )

    @app.exception_handler(
        Exception
    )  # catch-all: anything not caught by the more specific handlers above
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "unhandled_error", path=request.url.path
        )  # logs at error level WITH the traceback - this is the "something actually broke" path
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=build_error_body(
                "internal_error", "An unexpected error occurred", {}, request
            ),  # deliberately vague message - never leak internals to the client
        )
