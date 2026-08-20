# Access-log middleware - logs one structured line per HTTP request with
# its method, path, status, and duration. Distinct from RequestIDMiddleware
# (which only binds the correlation id); this is the middleware that
# actually emits the request-completed log line.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/middleware; no forward-referenced hints actually needed here
)

import time  # time.perf_counter, a monotonic clock suitable for measuring elapsed duration
from collections.abc import Awaitable, Callable  # typing call_next's shape

import structlog  # structured logger this middleware emits through
from starlette.middleware.base import (
    BaseHTTPMiddleware,  # base class providing the dispatch() hook pattern
)
from starlette.requests import Request  # the incoming request object
from starlette.responses import Response  # the outgoing response object

logger = structlog.get_logger(
    "access"
)  # named "access" specifically (not __name__) so access logs are easy to filter/route separately from app logs


class AccessLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()  # timestamp taken right before the request is handled
        response = await call_next(
            request
        )  # runs the rest of the middleware chain + the route handler
        duration_ms = (time.perf_counter() - started) * 1000  # elapsed wall time in milliseconds
        logger.info(
            "http_request",  # the structlog event name for this log line
            method=request.method,  # e.g. "GET", "POST"
            path=request.url.path,  # the raw request path (not the route template - unlike MetricsMiddleware, cardinality isn't a concern for logs)
            status_code=response.status_code,  # the final HTTP status returned to the client
            duration_ms=round(duration_ms, 2),  # rounded for readability in log output
        )
        return response  # pass the response through unmodified - this middleware only observes, never alters the response
