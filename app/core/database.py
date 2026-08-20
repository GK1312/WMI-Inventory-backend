# FastAPI dependency-injection functions for DB sessions, plus the health
# probes and shutdown cleanup used by app/core/startup.py and app/main.py.
# This is the module that ENFORCES the primary/replica read-write split -
# routes pick the right session by which function they depend on.
from __future__ import annotations  # lets the AsyncGenerator[AsyncSession] hints below stay lazy

from collections.abc import AsyncGenerator  # return type for FastAPI generator-style dependencies

from sqlalchemy import text  # wraps a raw "SELECT 1" string so SQLAlchemy will execute it literally
from sqlalchemy.ext.asyncio import AsyncSession  # the session type yielded to route handlers

from app.db.session import (
    PrimarySessionFactory,  # async_sessionmaker bound to the primary engine
    ReplicaSessionFactory,  # async_sessionmaker bound to the replica engine
    primary_engine,  # the primary AsyncEngine itself, for health checks/disposal
    replica_engine,  # the replica AsyncEngine itself, for health checks/disposal
)


async def get_db() -> AsyncGenerator[AsyncSession]:
    """PRIMARY session - writes, and any read-after-write (the replica has
    lag, so a route that creates a row must return it from here, not from
    get_read_db())."""
    async with (
        PrimarySessionFactory() as session
    ):  # opens a session bound to the primary engine, closed automatically on exit
        yield session  # FastAPI's Depends() machinery injects this into the route, then resumes here to close it after the request


async def get_read_db() -> AsyncGenerator[AsyncSession]:
    """REPLICA session - every other read (lists, reports, history)."""
    async with (
        ReplicaSessionFactory() as session
    ):  # opens a session bound to the replica engine, closed automatically on exit
        yield session  # same generator-dependency pattern as get_db(), but against the replica


async def check_primary() -> None:
    async with (
        primary_engine.connect() as conn
    ):  # raw connection (not a session) is enough for a liveness probe
        await conn.execute(
            text("SELECT 1")
        )  # raises if the primary is unreachable; return value is discarded, only success/failure matters


async def check_replica() -> None:
    async with (
        replica_engine.connect() as conn
    ):  # same pattern as check_primary(), against the replica engine
        await conn.execute(text("SELECT 1"))  # raises if the replica is unreachable


async def dispose_engines() -> None:
    await primary_engine.dispose()  # closes every pooled connection to the primary; called from app/main.py's lifespan shutdown
    await replica_engine.dispose()  # closes every pooled connection to the replica
