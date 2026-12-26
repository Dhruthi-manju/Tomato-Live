
import uuid
import enum
from datetime import datetime

from sqlalchemy import (
    String,
    DateTime,
    ForeignKey,
    Integer,
    UniqueConstraint,
    Index,
    CheckConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models.order import Order
    from app.models.user import User


class OfferStatus(str, enum.Enum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class OrderOffer(Base):
    __tablename__ = "order_offers"

    __table_args__ = (
        #prevents the same rider from recieving multiple offers for the same order
        UniqueConstraint(
            "order_id",
            "rider_id",
            name="uq_order_offer_order_rider",
        ),
        #Helps queries that look for offers associated with an order and their statuses.
        Index(
            "ix_order_offers_order_status",
            "order_id",
            "status",
        ),
        Index(
            "ix_order_offers_rider_status",
            "rider_id",
            "status",
        ),
        # Prevents creating an offer whose expiry is earlier than its offer time.
        CheckConstraint(
            "expires_at > offered_at",
            name="ck_order_offer_expiry",
        ),
    )

    # Unique identifier for each offer
    id: Mapped[str] = mapped_column(
        String,
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )

    # Order receiving the offer
    order_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Rider receiving the offer
    rider_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # Current offer state
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=OfferStatus.PENDING.value,
        server_default=text("'PENDING'"),
    )

    # Time when the offer was created
    offered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Time after which the offer cannot be accepted
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    # Time when the rider responded
    responded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Optional reason for rejection
    rejection_reason: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    order: Mapped["Order"] = relationship(
        "Order",
        back_populates="offers",
    )

    rider: Mapped["User"] = relationship(
        "User",
        back_populates="received_offers",
        foreign_keys=[rider_id],
    )
