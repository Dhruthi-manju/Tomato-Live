import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base
from app.models.offer import OrderOffer

if TYPE_CHECKING:
    from app.models.offer import OrderOffer


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4())
    )
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(
        String, nullable=False
    )  # customer, restaurant, rider, admin
    name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    rider_profile: Mapped[RiderProfile] = relationship(
        back_populates="user", uselist=False
    )
    restaurant_profile: Mapped[RestaurantProfile] = relationship(
        back_populates="user", uselist=False
    )
    received_offers: Mapped[list[OrderOffer]] = relationship(
        "OrderOffer",
        back_populates="rider",
        foreign_keys="OrderOffer.rider_id",
    )


class RiderProfile(Base):
    __tablename__ = "rider_profiles"

    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id"), primary_key=True
    )
    capacity: Mapped[int] = mapped_column(Integer, default=2)
    vehicle: Mapped[str | None] = mapped_column(String, nullable=True)

    user: Mapped[User] = relationship(back_populates="rider_profile")


class RestaurantProfile(Base):
    __tablename__ = "restaurant_profiles"

    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id"), primary_key=True
    )
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped[User] = relationship(back_populates="restaurant_profile")
