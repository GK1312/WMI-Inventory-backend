from __future__ import annotations

import asyncio
from collections.abc import (
    Awaitable,
    Callable,
)

import structlog

from app.core.database import (
    check_primary,
    check_replica,
)
from app.core.metrics import (
    EXTERNAL_SERVICE_UP,
)
from app.core.redis_client import check_redis
from app.core.vault import (
    get_vault_client,
)

logger = structlog.get_logger(__name__)

_DEPENDENCY_CHECKS: dict[str, Callable[[], Awaitable[None]]] = {
    "postgres_primary": check_primary,
    "postgres_replica": check_replica,
    "redis": check_redis,
    "vault": lambda: get_vault_client().check_connection(),
}


async def _probe(
    name: str, check: Callable[[], Awaitable[None]]
) -> tuple[str, bool, Exception | None]:
    try:
        await check()
    except Exception as exc:
        return name, False, exc
    return name, True, None


async def connect_external_services() -> dict[str, bool]:
    results = await asyncio.gather(
        *(_probe(name, check) for name, check in _DEPENDENCY_CHECKS.items())
    )

    dependency_status: dict[str, bool] = {}
    for name, ok, error in results:
        dependency_status[name] = ok
        EXTERNAL_SERVICE_UP.labels(service=name).set(1 if ok else 0)
        if ok:
            logger.info("dependency_up", service=name)
        else:
            logger.error("dependency_down", service=name, error=str(error))
    return dependency_status
