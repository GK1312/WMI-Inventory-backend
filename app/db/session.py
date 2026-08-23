from __future__ import (
    annotations,
)

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import (
    NullPool,
)

from app.core.config import settings

_ENGINE_KWARGS: dict[str, object] = {
    "poolclass": NullPool,
    "connect_args": {"statement_cache_size": settings.DB_STATEMENT_CACHE_SIZE},
    "pool_pre_ping": True,
}

primary_engine: AsyncEngine = create_async_engine(str(settings.DATABASE_URL), **_ENGINE_KWARGS)
replica_engine: AsyncEngine = create_async_engine(
    str(settings.DATABASE_REPLICA_URL),
    **_ENGINE_KWARGS,
)

PrimarySessionFactory = async_sessionmaker(primary_engine, expire_on_commit=False, autoflush=False)
ReplicaSessionFactory = async_sessionmaker(replica_engine, expire_on_commit=False, autoflush=False)
