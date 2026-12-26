#this file validates the incoming request data from rider

from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class RiderOfferResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    order_id: str
    rider_id: str
    status: str
    offered_at: datetime
    expires_at: datetime
    responded_at: datetime | None
    rejection_reason: str | None

class RiderLocationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)