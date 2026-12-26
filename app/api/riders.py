# receives HTTP requests and check authorization

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.config import get_settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.models.offer import OrderOffer
from app.schemas.rider import RiderLocationUpdate, RiderOfferResponse
from app.services.dispatch import accept_rider_offer
from app.services.rider import update_rider_location

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/riders",
    tags=["Riders"],
)

settings = get_settings()


@router.post("/{rider_id}/location")
async def update_location(
    rider_id: str,
    payload: RiderLocationUpdate,
    current_user=Depends(require_roles("rider")),
    redis=Depends(get_redis),
):
    """
    Receive and store the authenticated rider's live location.
    """

    # Ensure a rider can update only their own location.
    if current_user.id != rider_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot update another rider's location",
        )

    # Log before calling Redis service.
    logger.info(
        "Updating location for rider_id=%s",
        current_user.id,
    )

    # Store coordinates and refresh the online heartbeat.
    await update_rider_location(
        redis=redis,
        rider_id=current_user.id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        offline_seconds=settings.RIDER_OFFLINE_SECONDS,
    )
    await redis.publish(
        f"tomato:rider:{current_user.id}:location",
        __import__("json").dumps(
            {
                "rider_id": current_user.id,
                "latitude": payload.latitude,
                "longitude": payload.longitude,
            }
        ),
    )

    # Log after successful Redis update.
    logger.info(
        "Location updated successfully for rider_id=%s",
        current_user.id,
    )

    return {
        "message": "Rider location updated successfully",
        "rider_id": current_user.id,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "status": "online",
    }


@router.get(
    "/{rider_id}/offers",
    response_model=list[RiderOfferResponse],
)
async def get_rider_offers(
    rider_id: str,
    current_user=Depends(require_roles("rider")),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve all offers belonging to the authenticated rider.
    """

    # A rider can view only their own offers.
    if current_user.id != rider_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view another rider's offers.",
        )

    # Retrieve offers belonging to this rider.
    result = await db.execute(
        select(OrderOffer)
        .where(OrderOffer.rider_id == current_user.id)
        .order_by(OrderOffer.offered_at.desc())
    )

    offers = result.scalars().all()

    return offers


@router.post("/{rider_id}/offers/{offer_id}/accept")
async def accept_offer(
    rider_id: str,
    offer_id: str,
    current_user=Depends(require_roles("rider")),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
):
    """
    Allow an authenticated rider to accept their own offer.
    """

    # A rider can accept only their own offer.
    if current_user.id != rider_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot accept another rider's offer.",
        )

    # Accept the offer and assign the rider to the order.
    order = await accept_rider_offer(
        db=db,
        offer_id=offer_id,
        rider_id=current_user.id,
    )

    # Publish the updated order state after successful acceptance.
    await redis.publish(
        f"tomato:order:{order.id}:tracking",
        json.dumps(
            {
                "order_id": order.id,
                "status": order.status,
                "rider_id": order.rider_id,
            }
        ),
    )

    return {
        "message": "Rider offer accepted successfully.",
        "order_id": order.id,
        "rider_id": order.rider_id,
        "order_status": order.status,
    }
