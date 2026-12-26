
from redis.asyncio import Redis

GEO_KEY = "tomato:riders:geo"
HEARTBEAT_PREFIX = "tomato:rider:heartbeat:"


def heartbeat_key(rider_id: str) -> str:
    return f"{HEARTBEAT_PREFIX}{rider_id}"


async def update_rider_location(
    redis: Redis,
    rider_id: str,
    latitude: float,
    longitude: float,
    offline_seconds: int = 60,
) -> None:
    """
    Store coordinates and refresh the rider's online heartbeat.

    Redis GEO argument order:
    longitude, latitude, member.
    """

    # Execute both operations in one Redis transaction.
    async with redis.pipeline(transaction=True) as pipeline:
        pipeline.geoadd(
            GEO_KEY,
            [longitude, latitude, rider_id],
        )
        pipeline.set(
            heartbeat_key(rider_id),
            "online",
            ex=offline_seconds,
        )
        await pipeline.execute()


async def is_rider_online(
    redis: Redis,
    rider_id: str,
) -> bool:
    """A rider is online while their heartbeat key exists."""

    return bool(
        await redis.exists(heartbeat_key(rider_id))
    )


async def get_rider_location(
    redis: Redis,
    rider_id: str,
) -> dict | None:
    """Retrieve the rider's most recently stored coordinates."""

    result = await redis.geopos(
        GEO_KEY,
        rider_id,
    )

    if not result or result[0] is None:
        return None

    longitude, latitude = result[0]

    return {
        "rider_id": rider_id,
        "latitude": float(latitude),
        "longitude": float(longitude),
    }


async def get_nearby_rider_ids(
    redis: Redis,
    latitude: float,
    longitude: float,
    radius_km: float,
    limit: int = 50,
) -> list[str]:
    """
    Find nearby riders and return only those
    with active heartbeats.
    """

    nearby_riders = await redis.geosearch(
        GEO_KEY,
        longitude=longitude,
        latitude=latitude,
        radius=radius_km,
        unit="km",
        sort="ASC",
        count=limit,
    )
    # ARQ Redis may return bytes, while the normal
    # Redis client returns strings. Normalize IDs
    # before using them in PostgreSQL queries.
    nearby_riders = [
        rider_id.decode("utf-8")
        if isinstance(rider_id, bytes)
        else rider_id
        for rider_id in nearby_riders
    ]

    if not nearby_riders:
        return []

    pipeline = redis.pipeline(transaction=False)

    for rider_id in nearby_riders:
        pipeline.exists(heartbeat_key(rider_id))

    heartbeat_results = await pipeline.execute()

    online_riders = []
    offline_riders = []

    for rider_id, is_online in zip(
        nearby_riders,
        heartbeat_results,
    ):
        if is_online:
            online_riders.append(rider_id)
        else:
            offline_riders.append(rider_id)

    # Clean stale geographical entries.
    if offline_riders:
        await redis.zrem(GEO_KEY, *offline_riders)

    return online_riders


async def mark_rider_offline(
    redis: Redis,
    rider_id: str,
) -> None:
    """Explicitly remove a rider from the online location index."""

    await redis.zrem(GEO_KEY, rider_id)
    await redis.delete(heartbeat_key(rider_id))
