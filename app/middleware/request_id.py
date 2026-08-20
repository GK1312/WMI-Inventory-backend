# Attaches a correlation id (X-Request-ID) to every request: reuses one
# supplied by an upstream caller/load balancer if present, otherwise
# generates a fresh UUID. Binds it into structlog's context so every log
# line emitted during this request automatically carries it.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/middleware; no forward-referenced hints actually needed here
)

import uuid  # generates a fresh request id when the caller didn't supply one
from collections.abc import Awaitable, Callable  # typing call_next's shape

import structlog  # provides bind_contextvars/unbind_contextvars used to attach the id to log output
from starlette.middleware.base import (
    BaseHTTPMiddleware,  # base class providing the dispatch() hook pattern
)
from starlette.requests import Request  # the incoming request object
from starlette.responses import Response  # the outgoing response object

REQUEST_ID_HEADER = "X-Request-ID"  # the header name read from incoming requests and written onto outgoing responses


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Attaches a correlation id to every request so one host's path across
    api -> C1 -> C2 -> C3 can be traced end to end once the workers exist."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get(
            REQUEST_ID_HEADER, str(uuid.uuid4())
        )  # reuse an upstream-supplied id if present, else mint a new UUID
        request.state.request_id = request_id  # stored on request.state so route handlers and exception handlers (see build_error_body) can read it back
        structlog.contextvars.bind_contextvars(
            request_id=request_id
        )  # every structlog call made anywhere during this request now automatically includes request_id
        try:
            response = await call_next(
                request
            )  # runs the rest of the middleware chain + the route handler, with the context var bound
        finally:
            structlog.contextvars.unbind_contextvars(
                "request_id"
            )  # always clean up, even on exception, so the id doesn't leak into unrelated concurrent requests' logs
        response.headers[REQUEST_ID_HEADER] = (
            request_id  # echo the id back to the caller so it can correlate its own logs with the server's
        )
        return response
