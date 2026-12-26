
from decimal import Decimal
from math import isclose

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderStatus
from app.models.user import RestaurantProfile
from app.schemas.order import OrderCreate


# ==================================================
# PART 1: ORDER CREATION AND IDEMPOTENCY
# ==================================================


def calculate_order_total(data: OrderCreate) -> int:
    """Calculate total and convert rupees into paise."""

    subtotal = sum(
        (
            item.unit_price * item.quantity
            for item in data.items
        ),
        Decimal("0.00"),
    )

    total_rupees = subtotal + data.delivery_fee

    return int(total_rupees * 100)


def prepare_order_items(data: OrderCreate) -> list[dict]:
    """Convert Pydantic items into JSON-compatible dictionaries."""

    return [
        item.model_dump(mode="json")
        for item in data.items
    ]


def is_same_order_request(
    existing_order: Order,
    data: OrderCreate,
    total: int,
    items: list[dict],
) -> bool:
    """Check whether a repeated key represents the same order."""

    return (
        existing_order.restaurant_id == data.restaurant_id
        and existing_order.total == total
        and existing_order.items == items
        and existing_order.delivery_address == data.customer_address
        and isclose(
            existing_order.delivery_lat,
            data.customer_lat,
            abs_tol=1e-9,
        )
        and isclose(
            existing_order.delivery_lng,
            data.customer_lng,
            abs_tol=1e-9,
        )
    )


async def get_existing_order(
    db: AsyncSession,
    customer_id: str,
    idempotency_key: str,
) -> Order | None:
    """Find an existing order belonging to this customer and key."""

    result = await db.execute(
        select(Order).where(
            Order.customer_id == customer_id,
            Order.idempotency_key == idempotency_key,
        )
    )

    return result.scalar_one_or_none()


async def create_order(
    db: AsyncSession,
    customer_id: str,
    data: OrderCreate,
    idempotency_key: str,
) -> tuple[Order, bool]:
    """
    Create an order safely.

    True  = new order created.
    False = identical order already existed.
    """

    total = calculate_order_total(data)
    order_items = prepare_order_items(data)

    # STEP 1: Check for an existing request.
    existing_order = await get_existing_order(
        db,
        customer_id,
        idempotency_key,
    )

    if existing_order is not None:
        if not is_same_order_request(
            existing_order,
            data,
            total,
            order_items,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This Idempotency-Key has already been used for a different order.",
            )

        return existing_order, False

    # STEP 2: Find the restaurant profile.
    result = await db.execute(
        select(RestaurantProfile).where(
            RestaurantProfile.user_id == data.restaurant_id
        )
    )

    restaurant = result.scalar_one_or_none()

    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Restaurant not found or restaurant profile not configured.",
        )

    # STEP 3: Create the order object.
    order = Order(
        customer_id=customer_id,
        restaurant_id=data.restaurant_id,
        items=order_items,
        total=total,
        delivery_lat=data.customer_lat,
        delivery_lng=data.customer_lng,
        delivery_address=data.customer_address,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        idempotency_key=idempotency_key,
        status=OrderStatus.PLACED.value,
    )

    db.add(order)

    # STEP 4: Commit the new order.
    try:
        await db.commit()
        await db.refresh(order)

        return order, True

    except IntegrityError:
        # A simultaneous request may have inserted the same key.
        await db.rollback()

        existing_order = await get_existing_order(
            db,
            customer_id,
            idempotency_key,
        )

        if existing_order is None:
            raise

        if not is_same_order_request(
            existing_order,
            data,
            total,
            order_items,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This Idempotency-Key has already been used for a different order.",
            )

        return existing_order, False


# ==================================================
# PART 2: ORDER STATE MACHINE
# ==================================================


ALLOWED_TRANSITIONS = {
    OrderStatus.PLACED: {
        OrderStatus.ACCEPTED,
        OrderStatus.CANCELLED,
    },
    OrderStatus.ACCEPTED: {
        OrderStatus.READY,
        OrderStatus.CANCELLED,
    },
    OrderStatus.READY: {
        OrderStatus.PICKED_UP,
        OrderStatus.CANCELLED,
    },
    OrderStatus.PICKED_UP: {
        OrderStatus.DELIVERED,
    },
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}


async def update_order_status(
    db: AsyncSession,
    order_id: str,
    actor_id: str,
    actor_role: str,
    new_status: OrderStatus,
) -> Order:
    """Validate permissions and transitions before updating an order."""

    # STEP 1: Fetch and lock the order.
    result = await db.execute(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
    )

    order = result.scalar_one_or_none()

    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )

    current_status = OrderStatus(order.status)

    # STEP 2: Verify order ownership.
    if actor_role == "customer":
        if order.customer_id != actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You cannot update another customer's order.",
            )

    elif actor_role == "restaurant":
        if order.restaurant_id != actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This order does not belong to your restaurant.",
            )

    elif actor_role == "rider":
        if order.rider_id != actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This order is not assigned to you.",
            )

    elif actor_role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to update orders.",
        )

    # STEP 3: Validate the state transition.
    if new_status not in ALLOWED_TRANSITIONS[current_status]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot change order from {current_status.value} "
                f"to {new_status.value}."
            ),
        )

    # STEP 4: Validate role permissions.
    allowed_by_role = {
        "customer": {
            OrderStatus.CANCELLED,
        },
        "restaurant": {
            OrderStatus.ACCEPTED,
            OrderStatus.READY,
            OrderStatus.CANCELLED,
        },
        "rider": {
            OrderStatus.PICKED_UP,
            OrderStatus.DELIVERED,
        },
        "admin": set(OrderStatus),
    }

    if new_status not in allowed_by_role[actor_role]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Role '{actor_role}' cannot set status "
                f"to '{new_status.value}'."
            ),
        )

    # STEP 5: Update and save.
    order.status = new_status.value

    await db.commit()
    await db.refresh(order)

    return order
