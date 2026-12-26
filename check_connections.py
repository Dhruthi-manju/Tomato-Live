import asyncio

from sqlalchemy import text

from app.core.database import engine
from app.core.redis import close_redis, get_redis, init_redis


async def main():
    try:
        # Check PostgreSQL
        async with engine.connect() as connection:
            result = await connection.execute(text("SELECT 1"))
            print("PostgreSQL:", result.scalar())

        # Check Redis
        await init_redis()

        redis = get_redis()
        result = await redis.ping()

        print("Redis:", result)

    finally:
        await close_redis()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
