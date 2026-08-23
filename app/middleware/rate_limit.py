from __future__ import (
    annotations,
)

from fastapi import (
    FastAPI,
    status,
)
from slowapi import Limiter
from slowapi.errors import (
    RateLimitExceeded,
)
from slowapi.middleware import (
    SlowAPIMiddleware,
)
from slowapi.util import get_remote_address
from starlette.requests import (
    Request,
)
from starlette.responses import JSONResponse

from app.core.config import settings
from app.core.handlers import (
    build_error_body,
)

limiter = Limiter(key_func=get_remote_address, default_limits=[settings.RATE_LIMIT_DEFAULT])


async def _handle_rate_limit_exceeded(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content=build_error_body(
            "rate_limited",
            "Too many requests",
            {"limit": str(exc.detail)},
            request,
        ),
    )


def register_rate_limiting(app: FastAPI) -> None:
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _handle_rate_limit_exceeded)  # type: ignore[arg-type]
    app.add_middleware(SlowAPIMiddleware)
