
import asyncio

from app.core.redis import init_redis, get_redis, close_redis
from app.services.rider import (
    update_rider_location,
    is_rider_online,
    get_rider_location,
    get_nearby_rider_ids,
    mark_rider_offline,
    heartbeat_key,
)


async def main():
    test_rider_id = "phase3-test-rider"

    try:
        # 1. Initialize shared Redis connection.
        await init_redis()
        redis = get_redis()

        print("\n1. Redis connection established")

        # 2. Store test rider coordinates.
        await update_rider_location(
            redis=redis,
            rider_id=test_rider_id,
            latitude=12.2958,
            longitude=76.6394,
            offline_seconds=60,
        )

        print("2. Rider location stored")

        # 3. Verify heartbeat TTL.
        ttl = await redis.ttl(heartbeat_key(test_rider_id))
        print("3. Heartbeat TTL:", ttl, "seconds")

        assert 1 <= ttl <= 60

        # 4. Verify rider is online.
        online = await is_rider_online(redis, test_rider_id)
        print("4. Rider online:", online)

        assert online is True

        # 5. Retrieve stored coordinates.
        location = await get_rider_location(redis, test_rider_id)
        print("5. Retrieved location:", location)

        assert location is not None
        assert abs(location["latitude"] - 12.2958) < 0.0001
        assert abs(location["longitude"] - 76.6394) < 0.0001

        # 6. Search nearby riders.
        nearby = await get_nearby_rider_ids(
            redis=redis,
            latitude=12.2958,
            longitude=76.6394,
            radius_km=5,
        )

        print("6. Nearby riders:", nearby)
        assert test_rider_id in nearby

        # 7. Accelerate expiration for testing.
        # Production configuration remains 60 seconds.
        await redis.expire(heartbeat_key(test_rider_id), 2)

        print("7. Waiting for simulated heartbeat expiration...")
        await asyncio.sleep(3)

        online = await is_rider_online(redis, test_rider_id)
        print("8. Rider online after expiration:", online)

        assert online is False

        # 9. Nearby search should remove stale GEO member.
        nearby = await get_nearby_rider_ids(
            redis=redis,
            latitude=12.2958,
            longitude=76.6394,
            radius_km=5,
        )

        print("9. Nearby riders after expiration:", nearby)
        assert test_rider_id not in nearby

        print("\nALL RIDER LOCATION TESTS PASSED")

    finally:
        redis = get_redis() if False else None

        # Clean test data using the shared connection.
        try:
            from app.core.redis import redis_client

            if redis_client is not None:
                await mark_rider_offline(
                    redis_client,
                    test_rider_id,
                )
        finally:
            await close_redis()


if __name__ == "__main__":
    asyncio.run(main())
