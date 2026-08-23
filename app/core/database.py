from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import (
    PrimarySessionFactory,
    ReplicaSessionFactory,
    primary_engine,
    replica_engine,
)


async def get_db() -> AsyncGenerator[AsyncSession]:
    async with PrimarySessionFactory() as session:
        yield session


async def get_read_db() -> AsyncGenerator[AsyncSession]:
    async with ReplicaSessionFactory() as session:
        yield session


async def check_primary() -> None:
    async with primary_engine.connect() as conn:
        await conn.execute(text("SELECT 1"))


async def check_replica() -> None:
    async with replica_engine.connect() as conn:
        await conn.execute(text("SELECT 1"))


async def dispose_engines() -> None:
    await primary_engine.dispose()
    await replica_engine.dispose()
