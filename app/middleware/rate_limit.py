# Wires up slowapi (a Redis-backed-capable rate limiter; currently
# in-memory per-process since no storage_uri is configured) and normalizes
# its 429 response into the app's standard error shape.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/middleware; no forward-referenced hints actually needed here
)

from fastapi import (  # app type to register the middleware/handler on; status for the 429 code
    FastAPI,
    status,
)
from slowapi import Limiter  # the core rate-limiter object
from slowapi.errors import (
    RateLimitExceeded,  # exception slowapi raises when a caller exceeds its limit
)
from slowapi.middleware import (
    SlowAPIMiddleware,  # the ASGI middleware that actually enforces limits on each request
)
from slowapi.util import get_remote_address  # default key function - rate-limits per client IP
from starlette.requests import (
    Request,  # the request object passed into the custom exception handler
)
from starlette.responses import JSONResponse  # the response type returned on rate-limit rejection

from app.core.config import settings  # RATE_LIMIT_DEFAULT (e.g. "100/minute")
from app.core.handlers import (
    build_error_body,  # reused here so a 429 has the same {error: {...}} shape as every other error
)

limiter = Limiter(
    key_func=get_remote_address, default_limits=[settings.RATE_LIMIT_DEFAULT]
)  # module-level singleton; key_func determines what "one client" means (here: remote IP)


async def _handle_rate_limit_exceeded(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content=build_error_body(
            "rate_limited",
            "Too many requests",
            {"limit": str(exc.detail)},
            request,  # exc.detail carries slowapi's description of which limit was hit
        ),
    )


def register_rate_limiting(app: FastAPI) -> None:
    app.state.limiter = limiter  # slowapi's middleware/decorators look up the limiter via app.state, so it must be attached here before use
    app.add_exception_handler(RateLimitExceeded, _handle_rate_limit_exceeded)  # type: ignore[arg-type]  # overrides slowapi's default plain-text 429 with the app's standard error body; the ignore is for slowapi's untyped exception-handler signature
    app.add_middleware(
        SlowAPIMiddleware
    )  # actually enforces the configured limits on every request; must be added after app.state.limiter is set
