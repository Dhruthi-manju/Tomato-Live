import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base
from app.models.offer import OrderOffer

if TYPE_CHECKING:
    from app.models.offer import OrderOffer
    from app.models.user import User


class OrderStatus(str, enum.Enum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    READY = "READY"
    PICKED_UP = "PICKED_UP"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class Order(Base):
    __tablename__ = "orders"

    __table_args__ = (
        UniqueConstraint(
            "customer_id",
            "idempotency_key",
            name="uq_orders_customer_idempotency",
        ),
    )

    id: Mapped[str] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4())
    )
    customer_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id"), nullable=False
    )
    restaurant_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id"), nullable=False
    )
    rider_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("users.id"), nullable=True
    )

    status: Mapped[str] = mapped_column(
        String, default=OrderStatus.PLACED.value, nullable=False
    )
    total: Mapped[int] = mapped_column(
        Integer, nullable=False
    )  # amount in smallest currency unit
    items: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)

    delivery_lat: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_lng: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    restaurant_lat: Mapped[float] = mapped_column(Float, nullable=False)
    restaurant_lng: Mapped[float] = mapped_column(Float, nullable=False)

    idempotency_key: Mapped[str | None] = mapped_column(String, nullable=True)
    payment_id: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    customer: Mapped[User] = relationship(foreign_keys=[customer_id])
    restaurant: Mapped[User] = relationship(foreign_keys=[restaurant_id])
    rider: Mapped[User] = relationship(foreign_keys=[rider_id])
    offers: Mapped[list[OrderOffer]] = relationship(
        "OrderOffer",
        back_populates="order",
    )  # back_populates creates the two way relationship between Order and OrderOffer models, allowing access to related offers from an order instance and vice versa.
