# Health-check endpoints: Kubernetes/load-balancer liveness and readiness
# probes. These are the only two routes that exist in the whole API so far -
# every business module (auth, scanning, results, realtime) is a later task.
from __future__ import annotations  # lets type hints below be evaluated lazily (PEP 563)

from fastapi import (  # router builder, response object, HTTP status codes
    APIRouter,
    Response,
    status,
)

from app.core.startup import connect_external_services  # probes Postgres/Redis/Vault in parallel

# All routes here are mounted under /health, tagged "health" for the OpenAPI docs grouping
router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", summary="Process liveness")  # GET /api/v1/health/live
async def liveness() -> dict[str, str]:
    """No dependency checks here on purpose: a Redis/Postgres blip must
    never make Kubernetes kill every pod. That's what /ready is for."""
    return {
        "status": "alive"
    }  # the process is running and can answer HTTP at all - that's the whole check


@router.get(
    "/ready", summary="Readiness - can this pod actually serve traffic?"
)  # GET /api/v1/health/ready
async def readiness(response: Response) -> dict[str, object]:
    dependency_status = (
        await connect_external_services()
    )  # {"postgres_primary": bool, "postgres_replica": bool, "redis": bool, "vault": bool}
    all_ok = all(dependency_status.values())  # ready only if every dependency answered
    response.status_code = (
        status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    )  # so LBs/K8s can key off the HTTP status, not just the body
    return {
        "status": "ready" if all_ok else "not_ready",
        "dependencies": dependency_status,
    }  # body mirrors the status for humans/dashboards reading the JSON directly
