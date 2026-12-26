import json

from fastapi import APIRouter, Depends, Request, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services.payment import (
    verify_webhook_signature,
    process_payment_webhook,
)


router = APIRouter(
    prefix="/api/payments",
    tags=["Payments"],
)


@router.post("/webhook")
async def payment_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    payload = await request.body()

    timestamp = request.headers.get("X-Timestamp")
    signature = request.headers.get("X-Signature")

    if not timestamp:
        raise HTTPException(401, "Missing webhook timestamp.")

    verify_webhook_signature(
        payload=payload,
        timestamp=timestamp,
        signature=signature,
    )

    try:
        event = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(400, "Invalid JSON payload.")

    if not isinstance(event, dict):
        raise HTTPException(400, "Webhook payload must be a JSON object.")

    return await process_payment_webhook(
        db=db,
        event=event,
    )