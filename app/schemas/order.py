
from decimal import Decimal
from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

from app.models.order import OrderStatus


# --------------------------------------------------
# 1. VALIDATE INDIVIDUAL FOOD ITEMS
# --------------------------------------------------

class OrderItemCreate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        min_length=1,
        max_length=150
    )

    quantity: int = Field(
        gt=0,
        le=100
    )

    unit_price: Decimal = Field(
        ge=0,
        max_digits=10,
        decimal_places=2
    )

    @field_validator("name")
    @classmethod
    def validate_item_name(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Item name cannot be empty")

        return value


# --------------------------------------------------
# 2. VALIDATE COMPLETE ORDER REQUEST
# --------------------------------------------------

class OrderCreate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    restaurant_id: str = Field(
        min_length=1,
        max_length=100
    )

    items: list[OrderItemCreate] = Field(
        min_length=1,
        max_length=50
    )

    customer_lat: float = Field(
        ge=-90,
        le=90
    )

    customer_lng: float = Field(
        ge=-180,
        le=180
    )

    customer_address: str | None = Field(
        default=None,
        max_length=500
    )

    delivery_fee: Decimal = Field(
        default=Decimal("30.00"),
        ge=0,
        max_digits=10,
        decimal_places=2
    )


# --------------------------------------------------
# 3. VALIDATE ORDER STATUS UPDATE REQUEST
# --------------------------------------------------

class OrderStatusUpdate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    status: OrderStatus


# --------------------------------------------------
# 4. REPRESENT AN ITEM IN API RESPONSE
# --------------------------------------------------

class OrderItemResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    name: str
    quantity: int
    unit_price: Decimal


# --------------------------------------------------
# 5. STANDARD ORDER RESPONSE
# --------------------------------------------------

class OrderResponse(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    id: str

    customer_id: str
    restaurant_id: str
    rider_id: str | None

    items: list[OrderItemResponse]

    # Stored in paise, not rupees.
    total: int

    status: OrderStatus

    delivery_lat: float
    delivery_lng: float
    delivery_address: str | None
    restaurant_lat: float
    restaurant_lng: float

    created_at: datetime
    updated_at: datetime
