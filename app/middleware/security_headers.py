# Adds a standard set of defensive HTTP response headers to every response,
# covering MIME-sniffing, clickjacking, referrer leakage, unwanted browser
# feature access, and forcing HTTPS on repeat visits.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/middleware; no forward-referenced hints actually needed here
)

from collections.abc import Awaitable, Callable  # typing call_next's shape

from starlette.middleware.base import (
    BaseHTTPMiddleware,  # base class providing the dispatch() hook pattern
)
from starlette.requests import Request  # the incoming request object
from starlette.responses import Response  # the outgoing response object

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",  # stops browsers from MIME-sniffing a response away from its declared Content-Type
    "X-Frame-Options": "DENY",  # prevents the app from being embedded in an <iframe> anywhere, mitigating clickjacking
    "Referrer-Policy": "strict-origin-when-cross-origin",  # limits how much of the referring URL is sent to other origins
    "Permissions-Policy": "geolocation=(), camera=(), microphone=()",  # explicitly disables browser features this app never needs
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",  # tells browsers to only ever use HTTPS for this host (and subdomains) for the next ~2 years
}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(
            request
        )  # runs the rest of the middleware chain + the route handler first
        for header, value in _SECURITY_HEADERS.items():
            response.headers.setdefault(
                header, value
            )  # setdefault (not direct assignment) so a route/other middleware that already set a header intentionally isn't overridden
        return response
