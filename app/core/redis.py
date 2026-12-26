# this file provides the shared redis connection
from redis.asyncio import Redis

from app.core.config import get_settings

settings = get_settings()

redis_client: Redis | None = None


async def init_redis() -> None:
    global redis_client

    redis_url = settings.REDIS_URL or ""

    print(
        "REDIS DIAGNOSTICS:",
        {
            "present": bool(redis_url),
            "scheme": redis_url.split("://", 1)[0] if "://" in redis_url else "MISSING",
            "length": len(redis_url),
            "leading_whitespace": redis_url != redis_url.lstrip(),
            "trailing_whitespace": redis_url != redis_url.rstrip(),
        },
    )

    redis_client = Redis.from_url(redis_url, decode_responses=True)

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
