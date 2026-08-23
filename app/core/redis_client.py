from __future__ import (
    annotations,
)

from redis.asyncio import Redis, from_url

from app.core.config import settings

redis_client: Redis = from_url(str(settings.REDIS_URL), decode_responses=True)


async def check_redis() -> None:
    await redis_client.ping()


async def close_redis() -> None:
    await redis_client.aclose()
