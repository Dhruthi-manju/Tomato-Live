
from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.models.order import Order, OrderStatus

from app.schemas.order import OrderCreate, OrderResponse, OrderStatusUpdate
from app.services.order import create_order, update_order_status
from app.services.dispatch import enqueue_order_dispatch

import json
from redis.asyncio import Redis
from app.core.redis import get_redis
from app.services.rider import get_rider_location
from fastapi.responses import StreamingResponse
from fastapi import Request
import logging

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/orders",
    tags=["Orders"],
)


# --------------------------------------------------
# 1. CREATE ORDER
# --------------------------------------------------

@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_new_order(
    data: OrderCreate,
    response: Response,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=1,
        max_length=255,
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new order or return an existing order
    when the same idempotency key and request are received.
    """

    if current_user.role != "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only customers can place orders.",
        )

    idempotency_key = idempotency_key.strip()

    if not idempotency_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Idempotency-Key cannot be empty.",
        )

    order, created = await create_order(
        db=db,
        customer_id=current_user.id,
        data=data,
        idempotency_key=idempotency_key,
    )

    # New order -> 201 Created
    # Identical retry -> 200 OK
    if not created:
        response.status_code = status.HTTP_200_OK

    return order


# --------------------------------------------------
# UPDATE ORDER STATUS
# --------------------------------------------------


@router.post(
    "/{order_id}/status",
    response_model=OrderResponse,
)
async def change_order_status(
    order_id: str,
    data: OrderStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
):
    # STEP 1: Read the existing order status.
    existing_result = await db.execute(
        select(Order).where(Order.id == order_id)
    )

    existing_order = existing_result.scalar_one_or_none()

    previous_status = (
        existing_order.status if existing_order is not None else None
    )

    # STEP 2: Validate and update the order status.
    order = await update_order_status(
        db=db,
        order_id=order_id,
        actor_id=current_user.id,
        actor_role=current_user.role,
        new_status=data.status,
    )
    await redis.publish(
    f"tomato:order:{order.id}:tracking",
    json.dumps({
        "order_id": order.id,
        "status": order.status,
        "rider_id": order.rider_id,
    }),
)

    # STEP 3: Queue dispatch after successful READY transition.
    if (
        previous_status != OrderStatus.READY.value
        and order.status == OrderStatus.READY.value
    ):
        try:
            await enqueue_order_dispatch(order.id)

            logger.info(
                "Dispatch job queued for order %s",
                order.id,
            )

        except Exception:
            logger.exception(
                "Could not enqueue dispatch for order %s",
                order.id,
            )

    # STEP 4: Return the updated order.
    return order

# --------------------------------------------------
# 2. GET ALL ORDERS FOR CURRENT CUSTOMER
# --------------------------------------------------

@router.get(
    "/me",
    response_model=list[OrderResponse],
)
async def my_orders(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role != "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only customers can view their orders.",
        )

    result = await db.execute(
        select(Order)
        .where(Order.customer_id == current_user.id)
        .order_by(Order.created_at.desc())
    )

    return result.scalars().all()


# --------------------------------------------------
# 3. GET ONE ORDER
# --------------------------------------------------

@router.get(
    "/{order_id}",
    response_model=OrderResponse,
)
async def get_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Order).where(Order.id == order_id)
    )

    order = result.scalar_one_or_none()

    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )

    # Customers can view only their own orders.
    if (
        current_user.role == "customer"
        and order.customer_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot access this order.",
        )

    # Restaurants can view only their own orders.
    elif (
        current_user.role == "restaurant"
        and order.restaurant_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot access this order.",
        )

    # Riders can view only orders assigned to them.
    elif (
        current_user.role == "rider"
        and order.rider_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot access this order.",
        )

    elif current_user.role not in {
        "customer",
        "restaurant",
        "rider",
        "admin",
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access this order.",
        )

    return order

import asyncio
@router.get("/{order_id}/track")
async def track_order(
    order_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
):
    result = await db.execute(
        select(Order).where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if order is None:
        raise HTTPException(404, "Order not found.")

    # Verify order access.
    allowed = (
        current_user.role == "admin"
        or (
            current_user.role == "customer"
            and order.customer_id == current_user.id
        )
        or (
            current_user.role == "restaurant"
            and order.restaurant_id == current_user.id
        )
        or (
            current_user.role == "rider"
            and order.rider_id == current_user.id
        )
    )

    if not allowed:
        raise HTTPException(403, "You cannot track this order.")

    async def event_stream():
        pubsub = redis.pubsub()

        try:
            await pubsub.subscribe(
                f"tomato:order:{order_id}:tracking"
            )

            if order.rider_id:
                await pubsub.subscribe(
                    f"tomato:rider:{order.rider_id}:location"
                )

            # Send initial tracking snapshot.
            location = None
            if order.rider_id:
                location = await get_rider_location(
                    redis, order.rider_id
                )

            initial_data = {
                "order_id": order.id,
                "status": order.status,
                "rider_id": order.rider_id,
                "rider_location": location,
                "eta_minutes": None,
            }

            yield f"event: tracking\ndata: {json.dumps(initial_data)}\n\n"

            while not await request.is_disconnected():
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=15.0,
                )

                if message and message["data"]:
                    data = message["data"]

                    if isinstance(data, bytes):
                        data = data.decode("utf-8")

                    event_data = json.loads(data)

                    new_rider_id = event_data.get("rider_id")

                    if new_rider_id:
                        await pubsub.subscribe(
                            f"tomato:rider:{new_rider_id}:location"
                        )

                    yield (
                        f"event: tracking\n"
                        f"data: {json.dumps(event_data)}\n\n"
                    )
                else:
                    yield ": keep-alive\n\n"
        finally:
            await pubsub.unsubscribe()
            await pubsub.aclose()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )