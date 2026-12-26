#this file provides the shared redis connection
from redis.asyncio import Redis

from app.core.config import get_settings


settings = get_settings()

redis_client: Redis | None = None


async def init_redis() -> None:
    global redis_client

    redis_client = Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True
    )

    # Verify that Redis is reachable
    await redis_client.ping()


async def close_redis() -> None:
    global redis_client

    if redis_client is not None:
        await redis_client.aclose()
        redis_client = None


def get_redis() -> Redis:
    if redis_client is None:
        raise RuntimeError("Redis connection has not been initialized")

    return redis_client
