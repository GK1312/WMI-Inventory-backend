# The single shared async Redis client used across the whole app (and, once
# they exist, the Celery workers) - queues, cache, locks, progress, pub/sub,
# revoked-token set, rate limits (see redis.txt for the full key map).
from __future__ import (
    annotations,  # kept for consistency with the rest of app/core; no forward-referenced hints actually needed here
)

from redis.asyncio import Redis, from_url  # async Redis client class and its URL-based constructor

from app.core.config import settings  # settings.REDIS_URL is the connection string

redis_client: Redis = from_url(
    str(settings.REDIS_URL), decode_responses=True
)  # module-level singleton connection pool; decode_responses=True so callers get str, not bytes, back


async def check_redis() -> None:
    await redis_client.ping()  # raises if Redis is unreachable; used as the readiness probe in app/core/startup.py


async def close_redis() -> None:
    await redis_client.aclose()  # gracefully closes the connection pool; called from app/main.py's lifespan shutdown
