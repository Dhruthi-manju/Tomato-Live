from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis

from app.models.order import Order
from app.models.user import User
from app.services.rider import (
    get_rider_location,
    is_rider_online,
)


def classify_order_delay(order: Order) -> str:

    if order.status == "PLACED":
        return "Order is waiting for restaurant acceptance."

    if order.status == "ACCEPTED":
        return "Restaurant has accepted the order. Food preparation may be in progress."

    if order.status == "READY" and not order.rider_id:
        return "Food is ready, but a rider has not yet been assigned."

    if order.status == "READY" and order.rider_id:
        return "A rider has been assigned. Order is awaiting pickup."

    if order.status == "PICKED_UP":
        return "Rider has picked up the order and is travelling to the delivery location."

    if order.status == "DELIVERED":
        return "Order has been delivered."

    if order.status == "CANCELLED":
        return "Order has been cancelled."

    return "Current order stage is unavailable."


async def get_order_support_context(
    db: AsyncSession,
    redis: Redis,
    order_id: str,
    customer_id: str,
) -> dict:

    # 1. Retrieve order
    result = await db.execute(
        select(Order).where(Order.id == order_id)
    )

    order = result.scalar_one_or_none()

    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )

    # 2. Verify customer ownership
    if order.customer_id != customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot access another customer's order.",
        )

    # 3. Retrieve restaurant
    result = await db.execute(
        select(User).where(User.id == order.restaurant_id)
    )

    restaurant = result.scalar_one_or_none()

    restaurant_name = (
        restaurant.name if restaurant else "Restaurant unavailable"
    )

    # 4. Retrieve rider information
    rider_name = None
    rider_online = None
    rider_location = None

    if order.rider_id:

        result = await db.execute(
            select(User).where(User.id == order.rider_id)
        )

        rider = result.scalar_one_or_none()

        if rider:
            rider_name = rider.name

        rider_online = await is_rider_online(
            redis,
            order.rider_id,
        )

        if rider_online:
            rider_location = await get_rider_location(
                redis,
                order.rider_id,
            )

    # 5. Classify delivery stage
    delay_reason = classify_order_delay(order)

    # 6. Return verified information
    return {
        "order_id": order.id,
        "order_status": order.status,
        "order_total_paise": order.total,
        "restaurant_name": restaurant_name,
        "rider_assigned": order.rider_id is not None,
        "rider_name": rider_name,
        "rider_online": rider_online,
        "rider_location": rider_location,
        "delivery_address": order.delivery_address,
        "created_at": order.created_at,
        "updated_at": order.updated_at,
        "delay_reason": delay_reason,
    }


def build_support_answer(
    context: dict,
    question: str,
) -> str:

    answer = (
        f"Your order {context['order_id']} is currently "
        f"{context['order_status']}. "
        f"Restaurant: {context['restaurant_name']}. "
    )

    if context["rider_assigned"]:

        answer += (
            f"Your rider is {context['rider_name'] or 'assigned'}. "
        )

        if context["rider_online"]:
            answer += "The rider is currently online. "
        else:
            answer += "The rider's latest heartbeat is unavailable. "

        if context["rider_location"]:

            location = context["rider_location"]

            answer += (
                f"Latest coordinates: latitude "
                f"{location['latitude']}, longitude "
                f"{location['longitude']}. "
            )

    else:
        answer += "A delivery rider has not yet been assigned. "

    answer += context["delay_reason"]

    return answer