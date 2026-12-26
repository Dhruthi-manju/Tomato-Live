
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis

from app.core.database import get_db
from app.core.redis import get_redis
from app.api.deps import get_current_user

from app.models.user import User
from app.schemas.support import (
    SupportAskRequest,
    SupportAskResponse,
)

from app.services.support import (
    get_order_support_context,
    build_support_answer,
)

router = APIRouter(
    prefix="/api/support",
    tags=["Customer Support"],
)


@router.post(
    "/ask",
    response_model=SupportAskResponse,
)
async def ask_customer_support(
    data: SupportAskRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
):
    """
    Answer a customer's question using verified order data.
    """

    if current_user.role != "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only customers can use this support endpoint.",
        )

    context = await get_order_support_context(
        db=db,
        redis=redis,
        order_id=data.order_id,
        customer_id=current_user.id,
    )

    answer = build_support_answer(
        context=context,
        question=data.question,
    )

    return SupportAskResponse(
        order_id=context["order_id"],
        answer=answer,
        order_status=context["order_status"],
        rider_assigned=context["rider_assigned"],
        rider_online=context["rider_online"],
        rider_location=context["rider_location"],
        delay_reason=context["delay_reason"],
    )
