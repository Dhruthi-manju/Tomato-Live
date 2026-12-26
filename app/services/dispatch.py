
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from fastapi import HTTPException

from redis.asyncio import Redis

from app.models.order import Order, OrderStatus
from app.models.offer import OrderOffer, OfferStatus
from app.models.user import User, RiderProfile

from app.services.rider import get_nearby_rider_ids
from app.core.config import get_settings
from sqlalchemy import select, func,update

from arq import create_pool
from arq.connections import RedisSettings

settings = get_settings()
async def enqueue_order_dispatch(order_id: str) -> None:
    """
    Submit an order dispatch job to ARQ.
    The job runs independently of the HTTP request.
    """

    redis = await create_pool(
        RedisSettings.from_dsn(settings.REDIS_URL)
    )

    try:
        await redis.enqueue_job(
            "dispatch_order",
            order_id,
            _job_id=f"dispatch:{order_id}",
        )
    finally:
        await redis.aclose()

async def find_eligible_riders(
    db: AsyncSession,
    redis: Redis,
    order: Order,
) -> list[str]:
    """
    Find online riders near the restaurant who have
    enough remaining capacity and have not already
    received an offer for this order.
    """

    # Step 1: Find online riders near the restaurant.
    nearby_rider_ids = await get_nearby_rider_ids(
        redis=redis,
        latitude=order.restaurant_lat,
        longitude=order.restaurant_lng,
        radius_km=settings.DISPATCH_RADIUS_KM,
        limit=50,
    )

    if not nearby_rider_ids:
        return []

    # Step 2: Retrieve rider profiles and capacities.
    result = await db.execute(
        select(RiderProfile)
        .join(User, User.id == RiderProfile.user_id)
        .where(
            RiderProfile.user_id.in_(nearby_rider_ids),
            User.role == "rider",
        )
    )

    profiles = result.scalars().all()

    eligible_riders = []

    # Step 3: Check each rider's capacity and offer history.
    for profile in profiles:

        rider_id = profile.user_id

        # Count active orders already assigned to this rider.
        active_orders_result = await db.execute(
            select(func.count(Order.id))
            .where(
                Order.rider_id == rider_id,
                Order.status.in_([
                    OrderStatus.READY.value,
                    OrderStatus.PICKED_UP.value,
                ]),
            )
        )

        active_order_count = active_orders_result.scalar_one()

        # Skip riders who have reached their capacity.
        if active_order_count >= profile.capacity:
            continue

        # Check whether this rider has already received
        # an offer for this particular order.
        previous_offer_result = await db.execute(
            select(OrderOffer.id)
            .where(
                OrderOffer.order_id == order.id,
                OrderOffer.rider_id == rider_id,
            )
            .limit(1)
        )

        if previous_offer_result.scalar_one_or_none():
            continue

        eligible_riders.append(rider_id)

    # Redis GEOSEARCH already returns riders nearest first.
    # Preserve that ordering.
    eligible_set = set(eligible_riders)

    return [
        rider_id
        for rider_id in nearby_rider_ids
        if rider_id in eligible_set
    ]


async def create_rider_offer(
    db: AsyncSession,
    order_id: str,
    rider_id: str,
) -> OrderOffer:
    """
    Create a 30-second offer for one rider.
    """

    # Lock the order so simultaneous dispatch attempts
    # cannot create offers for different riders.
    result = await db.execute(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
    )

    order = result.scalar_one_or_none()

    if order is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found.",
        )

    if order.status != OrderStatus.READY.value:
        raise HTTPException(
            status_code=409,
            detail="Order is not ready for dispatch.",
        )

    if order.rider_id is not None:
        raise HTTPException(
            status_code=409,
            detail="Order already has an assigned rider.",
        )

    # Ensure this rider has not already received an offer.
    existing_result = await db.execute(
        select(OrderOffer)
        .where(
            OrderOffer.order_id == order_id,
            OrderOffer.rider_id == rider_id,
        )
    )

    if existing_result.scalar_one_or_none():
        raise HTTPException(
            status_code=409,
            detail="This rider already received an offer.",
        )

    now = datetime.now(timezone.utc)

    offer = OrderOffer(
        order_id=order_id,
        rider_id=rider_id,
        status=OfferStatus.PENDING.value,
        offered_at=now,
        expires_at=now + timedelta(
            seconds=settings.OFFER_TIMEOUT_SECONDS
        ),
    )

    db.add(offer)

    try:
        await db.commit()
        await db.refresh(offer)

    except Exception:
        await db.rollback()
        raise

    return offer


async def accept_rider_offer(
    db: AsyncSession,
    offer_id: str,
    rider_id: str,
) -> Order:
    """Accept an offer with consistent database lock ordering."""

    try:
        # 1. Read the offer's order ID without locking the offer.
        initial_result = await db.execute(
            select(OrderOffer.order_id).where(
                OrderOffer.id == offer_id
            )
        )
        order_id = initial_result.scalar_one_or_none()

        if order_id is None:
            raise HTTPException(404, "Offer not found.")

        # 2. Lock the order first.
        order_result = await db.execute(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
        )
        order = order_result.scalar_one_or_none()

        if order is None:
            raise HTTPException(404, "Order not found.")

        # 3. Now lock the offer.
        offer_result = await db.execute(
            select(OrderOffer)
            .where(OrderOffer.id == offer_id)
            .with_for_update()
        )
        offer = offer_result.scalar_one_or_none()

        if offer is None:
            raise HTTPException(404, "Offer not found.")

        if offer.order_id != order.id:
            raise HTTPException(409, "Offer order mismatch.")

        if offer.rider_id != rider_id:
            raise HTTPException(403, "This offer does not belong to you.")

        if offer.status != OfferStatus.PENDING.value:
            raise HTTPException(
                409,
                f"Offer is already {offer.status}."
            )

        now = datetime.now(timezone.utc)

        if offer.expires_at <= now:
            offer.status = OfferStatus.EXPIRED.value
            offer.responded_at = now
            await db.commit()

            raise HTTPException(410, "This rider offer has expired.")

        if order.status != OrderStatus.READY.value:
            raise HTTPException(409, "Order is no longer ready.")

        if order.rider_id is not None:
            raise HTTPException(409, "Order already assigned.")

        # 4. Lock rider profile to serialize capacity checks.
        profile_result = await db.execute(
            select(RiderProfile)
            .where(RiderProfile.user_id == rider_id)
            .with_for_update()
        )
        profile = profile_result.scalar_one_or_none()

        if profile is None:
            raise HTTPException(404, "Rider profile not found.")

        # 5. Check current active assignments.
        active_result = await db.execute(
            select(func.count(Order.id)).where(
                Order.rider_id == rider_id,
                Order.status.in_([
                    OrderStatus.READY.value,
                    OrderStatus.PICKED_UP.value,
                ]),
            )
        )
        active_count = active_result.scalar_one()

        if active_count >= profile.capacity:
            raise HTTPException(
                409,
                "Rider has reached maximum order capacity."
            )

        # 6. Assign the rider.
        order.rider_id = rider_id
        offer.status = OfferStatus.ACCEPTED.value
        offer.responded_at = now

        # 7. Cancel other outstanding offers.
        await db.execute(
            update(OrderOffer)
            .where(
                OrderOffer.order_id == order.id,
                OrderOffer.id != offer.id,
                OrderOffer.status == OfferStatus.PENDING.value,
            )
            .values(
                status=OfferStatus.CANCELLED.value,
                responded_at=now,
            )
        )

        # 8. Commit assignment and offer changes together.
        await db.commit()
        await db.refresh(order)

        return order

    except HTTPException:
        if db.in_transaction():
            await db.rollback()
        raise

    except Exception:
        await db.rollback()
        raise
