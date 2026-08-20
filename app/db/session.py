# Builds the two async SQLAlchemy engines (primary, replica) and their
# session factories. app/core/database.py's get_db()/get_read_db() are what
# actually hand these out to routes; this module just constructs them.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/db; no forward-referenced hints actually needed here
)

from sqlalchemy.ext.asyncio import (  # async engine type, session-factory builder, and the engine constructor
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import (
    NullPool,  # disables SQLAlchemy's own connection pooling (see comment below for why)
)

from app.core.config import settings  # DATABASE_URL, DATABASE_REPLICA_URL, DB_STATEMENT_CACHE_SIZE

# NullPool: PgBouncer (pool_mode=transaction, see postgress.txt) already does
# the real connection pooling in front of Postgres. A second pool here would
# just fight it. statement_cache_size=0 is required for asyncpg behind
# PgBouncer's transaction-mode pooling (prepared statements don't survive
# across pooled connections).
_ENGINE_KWARGS: dict[str, object] = {
    "poolclass": NullPool,  # every "connection" SQLAlchemy opens goes straight through to PgBouncer, which does the actual pooling
    "connect_args": {
        "statement_cache_size": settings.DB_STATEMENT_CACHE_SIZE
    },  # asyncpg-specific: must be 0 behind PgBouncer transaction pooling, per settings.py's comment
    "pool_pre_ping": True,  # tests each connection with a lightweight ping before use, so a stale/dropped connection doesn't surface as a request-time error
}  # shared kwargs so the primary and replica engines are configured identically

primary_engine: AsyncEngine = create_async_engine(
    str(settings.DATABASE_URL), **_ENGINE_KWARGS
)  # engine for writes and read-after-write (see get_db())
replica_engine: AsyncEngine = create_async_engine(
    str(settings.DATABASE_REPLICA_URL),
    **_ENGINE_KWARGS,  # engine for all other reads (see get_read_db())
)

PrimarySessionFactory = async_sessionmaker(
    primary_engine, expire_on_commit=False, autoflush=False
)  # expire_on_commit=False: objects stay usable after commit without re-fetching; autoflush=False: explicit control over when SQL is sent
ReplicaSessionFactory = async_sessionmaker(
    replica_engine, expire_on_commit=False, autoflush=False
)  # same settings as the primary factory, bound to the replica engine instead
