from __future__ import (
    annotations,
)

import time
from collections.abc import Awaitable, Callable

from starlette.middleware.base import (
    BaseHTTPMiddleware,
)
from starlette.requests import Request
from starlette.responses import Response

from app.core.metrics import (
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
)


class MetricsMiddleware(BaseHTTPMiddleware):

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()
        response = await call_next(request)
        duration = time.perf_counter() - started

        route = request.scope.get("route")
        path_template = route.path if route is not None else "unmatched"

        HTTP_REQUEST_DURATION_SECONDS.labels(method=request.method, path=path_template).observe(
            duration
        )
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            path=path_template,
            status_code=response.status_code,
        ).inc()
        return response
