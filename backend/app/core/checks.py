from functools import lru_cache

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import settings


@lru_cache
def engine() -> AsyncEngine:
    return create_async_engine(settings().database_url, pool_pre_ping=True, connect_args={"connect_timeout": 2})


@lru_cache
def redis() -> Redis:
    return Redis.from_url(settings().redis_url, socket_timeout=2, socket_connect_timeout=2)


async def check_db() -> None:
    async with engine().connect() as conn:
        await conn.execute(text("SELECT 1"))


async def check_redis() -> None:
    await redis().ping()
