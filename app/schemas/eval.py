from typing import Literal

from pydantic import BaseModel, EmailStr, Field, model_validator


class ActorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8)

    role: Literal["customer", "restaurant", "rider", "admin"]

    # Required for restaurant accounts
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    address: str | None = None

    # Used for rider accounts
    capacity: int = Field(default=2, ge=1, le=20)
    vehicle: str | None = None

    @model_validator(mode="after")
    def validate_profile_fields(self):
        if self.role == "restaurant":
            if self.latitude is None or self.longitude is None:
                raise ValueError(
                    "Restaurant actors require latitude and longitude"
                )

        return self