from __future__ import annotations

from fastapi import (
    APIRouter,
    Response,
    status,
)

from app.core.startup import connect_external_services

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", summary="Process liveness")
async def liveness() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/ready", summary="Readiness - can this pod actually serve traffic?")
async def readiness(response: Response) -> dict[str, object]:
    dependency_status = await connect_external_services()
    all_ok = all(dependency_status.values())
    response.status_code = status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ready" if all_ok else "not_ready",
        "dependencies": dependency_status,
    }
