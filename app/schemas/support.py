from pydantic import BaseModel, ConfigDict, Field


class SupportAskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=3, max_length=1000)


class SupportAskResponse(BaseModel):
    order_id: str
    answer: str
    order_status: str
    rider_assigned: bool
    rider_online: bool | None = None
    rider_location: dict | None = None
    delay_reason: str | None = None
