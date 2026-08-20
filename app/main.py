# The FastAPI application entrypoint - `uvicorn app.main:app` runs this.
# Wires together every core/middleware module into one app: configures
# logging, builds the middleware stack in the correct effective order,
# registers exception handlers, tracing, health routes, and the metrics
# endpoint, and defines startup/shutdown behavior.
from __future__ import annotations  # lets the AsyncGenerator[None] lifespan hint below stay lazy

from collections.abc import AsyncGenerator  # return type of the lifespan async generator
from contextlib import (
    asynccontextmanager,  # decorator turning the lifespan generator into the object FastAPI's lifespan= param expects
)

import structlog  # structured logger for startup/shutdown log lines
from fastapi import FastAPI  # the web framework this whole app is built on
from fastapi.middleware.cors import CORSMiddleware  # built-in CORS handling middleware
from prometheus_client import (  # renders all registered Prometheus metrics into the exposition text format
    CONTENT_TYPE_LATEST,
    generate_latest,
)
from starlette.middleware.gzip import GZipMiddleware  # compresses responses above a size threshold
from starlette.responses import (
    Response,  # raw response type used for the /metrics endpoint (not JSON)
)

from app.api.health import (
    router as health_router,  # the only route module that exists so far (/health/live, /health/ready)
)
from app.core.config import settings  # app name/debug flag/API prefix/CORS origins, etc.
from app.core.database import dispose_engines  # closes the primary/replica DB engines on shutdown
from app.core.handlers import (
    register_exception_handlers,  # normalizes every error path to one response shape
)
from app.core.logging import configure_logging  # sets up structlog - must run before anything logs
from app.core.redis_client import close_redis  # closes the shared Redis connection pool on shutdown
from app.core.startup import connect_external_services  # probes Postgres/Redis/Vault at startup
from app.core.tracing import (
    configure_tracing,  # optional OpenTelemetry instrumentation, no-op unless configured
)
from app.core.vault import (
    get_vault_client,  # provides the Vault client whose connection is closed on shutdown
)
from app.middleware.logging import AccessLogMiddleware  # logs one line per completed request
from app.middleware.metrics import MetricsMiddleware  # records Prometheus request count/duration
from app.middleware.rate_limit import (
    register_rate_limiting,  # attaches slowapi's limiter + 429 handler + middleware
)
from app.middleware.request_id import (
    RequestIDMiddleware,  # binds a correlation id to each request/its logs
)
from app.middleware.security_headers import (
    SecurityHeadersMiddleware,  # adds defensive response headers
)

configure_logging()  # runs at import time, before `logger` below or any other module-level logging call
logger = structlog.get_logger(__name__)  # module-scoped structured logger


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    logger.info(
        "startup_begin", environment=settings.ENVIRONMENT.value
    )  # marks the start of process startup, tagged with which environment this is
    await connect_external_services()  # probes Postgres/Redis/Vault once at boot (results are logged/metriced inside, not used here directly)
    logger.info(
        "startup_complete"
    )  # everything above ran without raising - the app is about to start serving
    yield  # control returns to FastAPI here; the app serves requests for as long as this generator is suspended
    logger.info(
        "shutdown_begin"
    )  # process is shutting down (e.g. SIGTERM from Kubernetes) - everything below is cleanup
    await dispose_engines()  # closes primary + replica DB connection pools
    await close_redis()  # closes the Redis connection pool
    await get_vault_client().close()  # closes the Vault HTTP client's underlying session
    logger.info("shutdown_complete")  # cleanup finished; process can now exit


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,  # shown in the auto-generated OpenAPI docs
        debug=settings.DEBUG,  # should be False outside local dev
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",  # versions the OpenAPI schema URL alongside the API itself
        docs_url=f"{settings.API_V1_PREFIX}/docs",  # versions the interactive Swagger UI URL alongside the API itself
        lifespan=lifespan,  # wires in the startup/shutdown generator defined above
    )

    # Starlette wraps the LAST-added middleware as the OUTERMOST layer (it
    # runs first on the request, last on the response) - so to get the
    # documented execution order RequestID -> Logging -> CORS -> RateLimit ->
    # Metrics -> ErrorHandler, they must be *added* in the reverse of that
    # order. ErrorHandler = the exception handlers below, which Starlette
    # always places innermost (right next to the router) on its own.
    app.add_middleware(
        GZipMiddleware, minimum_size=1024
    )  # innermost of the explicitly-added middleware - only compresses responses >= 1024 bytes
    app.add_middleware(
        MetricsMiddleware
    )  # added 2nd-to-last so it ends up 2nd-from-outermost, matching the documented order (... -> Metrics -> ErrorHandler)
    register_rate_limiting(
        app
    )  # attaches app.state.limiter, the 429 exception handler, and adds SlowAPIMiddleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            str(origin) for origin in settings.CORS_ALLOW_ORIGINS
        ],  # exact frontend origin(s) allowed to call this API cross-origin
        allow_credentials=True,  # permits cookies/Authorization headers on cross-origin requests
        allow_methods=["*"],  # all HTTP methods allowed for the origins above
        allow_headers=["*"],  # all request headers allowed for the origins above
    )
    app.add_middleware(
        AccessLogMiddleware
    )  # logs the completed request (added after CORS so CORS runs first per the reversed-order rule above)
    app.add_middleware(
        RequestIDMiddleware
    )  # binds the request id early in execution order, so every other middleware's logs can carry it
    app.add_middleware(
        SecurityHeadersMiddleware
    )  # added LAST, so per the reversed-add rule it ends up OUTERMOST - runs first on the request, last on the response, guaranteeing every response (even error responses) carries the security headers

    register_exception_handlers(
        app
    )  # normalizes AppError/validation/HTTPException/unhandled-exception responses to one shape
    configure_tracing(
        app
    )  # optional OpenTelemetry instrumentation; no-op unless OTEL_EXPORTER_OTLP_ENDPOINT is set

    app.include_router(
        health_router, prefix=settings.API_V1_PREFIX
    )  # mounts /health/live and /health/ready under e.g. /api/v1

    @app.get(
        "/metrics", include_in_schema=False
    )  # deliberately NOT versioned/prefixed and hidden from the OpenAPI docs - this is a scrape endpoint, not a public API route
    async def metrics() -> Response:
        return Response(
            generate_latest(), media_type=CONTENT_TYPE_LATEST
        )  # renders every registered Counter/Histogram/Gauge in Prometheus's text exposition format

    return app  # the fully configured FastAPI application


app = (
    create_app()
)  # module-level app object - what `uvicorn app.main:app` actually imports and serves
