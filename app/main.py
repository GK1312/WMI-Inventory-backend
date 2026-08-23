from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import (
    asynccontextmanager,
)

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    generate_latest,
)
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import (
    Response,
)

from app.api.health import (
    router as health_router,
)
from app.core.config import settings
from app.core.database import dispose_engines
from app.core.handlers import (
    register_exception_handlers,
)
from app.core.logging import configure_logging
from app.core.redis_client import close_redis
from app.core.startup import connect_external_services
from app.core.tracing import (
    configure_tracing,
)
from app.core.vault import (
    get_vault_client,
)
from app.middleware.logging import AccessLogMiddleware
from app.middleware.metrics import MetricsMiddleware
from app.middleware.rate_limit import (
    register_rate_limiting,
)
from app.middleware.request_id import (
    RequestIDMiddleware,
)
from app.middleware.security_headers import (
    SecurityHeadersMiddleware,
)

configure_logging()
logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    logger.info("startup_begin", environment=settings.ENVIRONMENT.value)
    await connect_external_services()
    logger.info("startup_complete")
    yield
    logger.info("shutdown_begin")
    await dispose_engines()
    await close_redis()
    await get_vault_client().close()
    logger.info("shutdown_complete")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        debug=settings.DEBUG,
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
        docs_url=f"{settings.API_V1_PREFIX}/docs",
        lifespan=lifespan,
    )

    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(MetricsMiddleware)
    register_rate_limiting(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[str(origin) for origin in settings.CORS_ALLOW_ORIGINS],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    register_exception_handlers(app)
    configure_tracing(app)

    app.include_router(health_router, prefix=settings.API_V1_PREFIX)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
