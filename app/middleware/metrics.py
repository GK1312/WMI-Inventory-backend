# Prometheus metrics middleware - records request count and duration for
# every HTTP request, labeled by the matched route template so cardinality
# stays bounded regardless of how many distinct IPs/IDs get requested.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/middleware; no forward-referenced hints actually needed here
)

import time  # time.perf_counter, a monotonic clock suitable for measuring elapsed duration
from collections.abc import Awaitable, Callable  # typing call_next's shape

from starlette.middleware.base import (
    BaseHTTPMiddleware,  # base class providing the dispatch() hook pattern
)
from starlette.requests import Request  # the incoming request object
from starlette.responses import Response  # the outgoing response object

from app.core.metrics import (  # the Prometheus Histogram/Counter this middleware feeds
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
)


class MetricsMiddleware(BaseHTTPMiddleware):
    """Labels by the ROUTE TEMPLATE (e.g. "/hosts/{ip}"), not the raw path,
    so Prometheus label cardinality stays bounded no matter how many
    distinct IPs/IDs get requested."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()  # timestamp taken right before the request is handled
        response = await call_next(
            request
        )  # runs the rest of the middleware chain + the route handler
        duration = (
            time.perf_counter() - started
        )  # elapsed wall time in seconds (Histogram is in seconds, unlike the logging middleware's milliseconds)

        route = request.scope.get(
            "route"
        )  # only populated AFTER routing has resolved which endpoint matched, hence reading request.scope here rather than earlier
        path_template = (
            route.path if route is not None else "unmatched"
        )  # e.g. "/hosts/{ip}" for a matched route; "unmatched" for 404s/no route found - keeps that case from creating one label per bad path

        HTTP_REQUEST_DURATION_SECONDS.labels(method=request.method, path=path_template).observe(
            duration  # records this request's duration into the histogram's buckets
        )
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            path=path_template,
            status_code=response.status_code,  # status_code is included here (unlike the histogram) since Counter cardinality is less of a concern
        ).inc()  # increments the total-requests counter for this method/path/status combination
        return response  # pass the response through unmodified - this middleware only observes, never alters the response
