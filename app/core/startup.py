# Probes every external dependency (Postgres primary/replica, Redis, Vault)
# so the app can report accurate readiness. Called once at process startup
# (app/main.py's lifespan) and again on every /health/ready poll.
from __future__ import annotations  # lets the dict[str, bool] / tuple hints below stay lazy

import asyncio  # asyncio.gather, to run all dependency probes concurrently instead of one after another
from collections.abc import (  # typing the shape of each entry in _DEPENDENCY_CHECKS
    Awaitable,
    Callable,
)

import structlog  # structured logger for dependency_up/dependency_down events

from app.core.database import (  # raises if the respective Postgres endpoint is unreachable
    check_primary,
    check_replica,
)
from app.core.metrics import (
    EXTERNAL_SERVICE_UP,  # Prometheus gauge updated with each probe's outcome
)
from app.core.redis_client import check_redis  # raises if Redis is unreachable
from app.core.vault import (
    get_vault_client,  # provides the Vault client whose check_connection() is probed below
)

logger = structlog.get_logger(__name__)  # module-scoped structured logger

_DEPENDENCY_CHECKS: dict[str, Callable[[], Awaitable[None]]] = {
    "postgres_primary": check_primary,  # name -> zero-arg async callable; each raises on failure, returns None on success
    "postgres_replica": check_replica,
    "redis": check_redis,
    "vault": lambda: get_vault_client().check_connection(),  # wrapped in a lambda since get_vault_client() must be called each time (not partially applied at import time)
}


async def _probe(
    name: str, check: Callable[[], Awaitable[None]]
) -> tuple[str, bool, Exception | None]:
    try:
        await check()  # run the dependency's check function
    except (
        Exception
    ) as exc:  # deliberately broad - ANY failure from ANY dependency check must be caught here, never propagate and crash the gather
        return name, False, exc  # failure: report which dependency, that it's down, and why
    return name, True, None  # success: report which dependency, that it's up, no error


async def connect_external_services() -> dict[str, bool]:
    """Probes every external dependency IN PARALLEL - Postgres primary,
    Postgres replica, Redis, Vault - both at startup and whenever
    /health/ready is polled.

    Never raises: liveness must not depend on external services (a brief
    Redis blip must not get every pod killed - see deployement.txt's
    liveness-vs-readiness distinction), so a failed dependency here is only
    ever reported, not thrown.
    """
    results = await asyncio.gather(
        *(
            _probe(name, check) for name, check in _DEPENDENCY_CHECKS.items()
        )  # fires all four probes concurrently; _probe() ensures none of them can raise out of gather()
    )

    dependency_status: dict[str, bool] = (
        {}
    )  # the final name -> up/down map returned to callers (e.g. the /health/ready route)
    for name, ok, error in results:
        dependency_status[name] = ok  # record this dependency's up/down state
        EXTERNAL_SERVICE_UP.labels(service=name).set(
            1 if ok else 0
        )  # mirror the same state into the Prometheus gauge
        if ok:
            logger.info("dependency_up", service=name)  # info level: expected, healthy state
        else:
            logger.error(
                "dependency_down", service=name, error=str(error)
            )  # error level: something is unreachable, worth alerting on
    return dependency_status  # e.g. {"postgres_primary": True, "postgres_replica": True, "redis": True, "vault": False}
