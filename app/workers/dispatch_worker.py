
import logging
from datetime import datetime, timezone

from arq.connections import RedisSettings
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.models.order import Order, OrderStatus
from app.models.offer import OrderOffer, OfferStatus
from app.services.dispatch import (
    find_eligible_riders,
    create_rider_offer,
)

settings = get_settings()

logger = logging.getLogger(__name__)


async def dispatch_order(ctx, order_id: str):
    """
    Find the nearest eligible rider and create an offer.
    This function runs in the ARQ background worker.
    """

    redis = ctx["redis"]

    async with AsyncSessionLocal() as db:

        # 1. Fetch the order.
        result = await db.execute(
            select(Order).where(Order.id == order_id)
        )
        order = result.scalar_one_or_none()

        if order is None:
            logger.warning("Order %s not found.", order_id)
            return

        # 2. Stop if the order is no longer dispatchable.
        if (
            order.status != OrderStatus.READY.value
            or order.rider_id is not None
        ):
            logger.info("Order %s is not awaiting dispatch.", order_id)
            return

        # 3. Check whether an offer is already pending.
        pending_result = await db.execute(
            select(OrderOffer).where(
                OrderOffer.order_id == order_id,
                OrderOffer.status == OfferStatus.PENDING.value,
            )
        )
        pending_offer = pending_result.scalar_one_or_none()

        if pending_offer is not None:
            # Schedule expiry handling for the existing offer.
            remaining = (
                pending_offer.expires_at -
                datetime.now(timezone.utc)
            ).total_seconds()

            await redis.enqueue_job(
                "expire_offer_and_retry",
                order_id,
                pending_offer.id,
                _defer_by=max(0, int(remaining) + 1),
                _job_id=f"expire:{pending_offer.id}",
            )
            return

        # 4. Find eligible riders, nearest first.
        rider_ids = await find_eligible_riders(
            db=db,
            redis=redis,
            order=order,
        )

        if not rider_ids:
            logger.warning(
                "No eligible riders found for order %s.",
                order_id,
            )
            return

        # 5. Offer the order to the nearest eligible rider.
        rider_id = rider_ids[0]

        offer = await create_rider_offer(
            db=db,
            order_id=order_id,
            rider_id=rider_id,
        )

        logger.info(
            "Offer %s created for rider %s and order %s.",
            offer.id,
            rider_id,
            order_id,
        )

        # 6. Schedule automatic expiry and retry.
        await redis.enqueue_job(
            "expire_offer_and_retry",
            order_id,
            offer.id,
            _defer_by=settings.OFFER_TIMEOUT_SECONDS,
            _job_id=f"expire:{offer.id}",
        )


async def expire_offer_and_retry(
    ctx,
    order_id: str,
    offer_id: str,
):
    """
    Expire an unanswered offer and queue another dispatch attempt.
    """

    redis = ctx["redis"]

    async with AsyncSessionLocal() as db:

        # Lock the order first, following the same lock order
        # used by accept_rider_offer().
        order_result = await db.execute(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
        )
        order = order_result.scalar_one_or_none()

        if order is None:
            return

        offer_result = await db.execute(
            select(OrderOffer)
            .where(OrderOffer.id == offer_id)
            .with_for_update()
        )
        offer = offer_result.scalar_one_or_none()

        if offer is None:
            return

        # A rider may already have accepted, or the order
        # may have been assigned through another valid action.
        if (
            offer.status != OfferStatus.PENDING.value
            or order.rider_id is not None
            or order.status != OrderStatus.READY.value
        ):
            return

        now = datetime.now(timezone.utc)

        # If the delayed job ran slightly early, reschedule it.
        if offer.expires_at > now:
            remaining = (offer.expires_at - now).total_seconds()

            await redis.enqueue_job(
                "expire_offer_and_retry",
                order_id,
                offer_id,
                _defer_by=max(1, int(remaining) + 1),
                _job_id=f"expire-retry:{offer_id}",
            )
            return

        # Expire the offer.
        offer.status = OfferStatus.EXPIRED.value
        offer.responded_at = now

        await db.commit()

    logger.info("Offer %s expired. Retrying order %s.", offer_id, order_id)

    # Queue a new dispatch attempt. The previous rider is excluded
    # by find_eligible_riders() because an offer history exists.
    await redis.enqueue_job(
        "dispatch_order",
        order_id,
        _job_id=f"dispatch-retry:{offer_id}",
    )


class WorkerSettings:
    functions = [
        dispatch_order,
        expire_offer_and_retry,
    ]

    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)

    max_jobs = 10
    job_timeout = 60
    keep_result = 3600
