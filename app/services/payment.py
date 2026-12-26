import hashlib
import hmac
import json
import time

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.order import Order
from app.models.payment import Payment, PaymentStatus, PaymentWebhookEvent


settings = get_settings()


def verify_webhook_signature(
    payload: bytes,
    timestamp: str,
    signature: str | None,
) -> None:
    if not signature:
        raise HTTPException(401, "Missing webhook signature.")

    try:
        timestamp_value = int(timestamp)
    except (TypeError, ValueError):
        raise HTTPException(401, "Invalid webhook timestamp.")

    # Reject requests older or newer than the permitted five-minute window.
    if abs(int(time.time()) - timestamp_value) > 300:
        raise HTTPException(401, "Webhook timestamp expired.")

    signed_payload = timestamp.encode() + b"." + payload

    expected_signature = hmac.new(
        settings.WEBHOOK_SECRET.encode(),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected_signature, signature):
        raise HTTPException(401, "Invalid webhook signature.")


async def process_payment_webhook(
    db: AsyncSession,
    event: dict,
) -> dict:

    required = {
        "event_id",
        "event_type",
        "payment_id",
        "order_id",
        "amount",
        "status",
    }

    if not required.issubset(event):
        raise HTTPException(400, "Missing webhook fields.")

    if event["event_type"] != "payment.success":
        raise HTTPException(400, "Unsupported payment event.")

    if event["status"] != "PAID":
        raise HTTPException(400, "Invalid payment status.")

    try:
        amount = int(event["amount"])
    except (ValueError, TypeError):
        raise HTTPException(400, "Invalid payment amount.")

    if amount <= 0:
        raise HTTPException(400, "Payment amount must be positive.")

    try:
        # Lock payment first so concurrent events for the same payment
        # are serialized.
        result = await db.execute(
            select(Payment)
            .where(
                Payment.provider_payment_id == event["payment_id"]
            )
            .with_for_update()
        )
        payment = result.scalar_one_or_none()

        if payment is None:
            raise HTTPException(404, "Payment record not found.")

        if payment.order_id != event["order_id"]:
            raise HTTPException(409, "Payment/order mismatch.")

        if payment.amount != amount:
            raise HTTPException(409, "Payment amount mismatch.")

        # Check the event ID after locking the payment.
        existing_event = await db.execute(
            select(PaymentWebhookEvent).where(
                PaymentWebhookEvent.event_id == event["event_id"]
            )
        )

        if existing_event.scalar_one_or_none():
            await db.rollback()
            return {
                "message": "Webhook already processed.",
                "duplicate": True,
            }

        if payment.status == PaymentStatus.PAID.value:
            raise HTTPException(409, "Payment is already marked as paid.")

        order_result = await db.execute(
            select(Order)
            .where(Order.id == payment.order_id)
            .with_for_update()
        )
        order = order_result.scalar_one_or_none()

        if order is None:
            raise HTTPException(404, "Order not found.")

        if order.payment_id and order.payment_id != payment.provider_payment_id:
            raise HTTPException(409, "Order has a different payment reference.")

        payment.status = PaymentStatus.PAID.value
        order.payment_id = payment.provider_payment_id

        db.add(
            PaymentWebhookEvent(
                event_id=event["event_id"],
                payment_id=event["payment_id"],
                event_type=event["event_type"],
            )
        )

        await db.commit()

        return {
            "message": "Payment processed successfully.",
            "duplicate": False,
            "payment_id": payment.provider_payment_id,
            "order_id": order.id,
            "status": payment.status,
        }

    except HTTPException:
        await db.rollback()
        raise

    except IntegrityError:
        await db.rollback()

        # A concurrent request may have inserted this event first.
        existing = await db.execute(
            select(PaymentWebhookEvent).where(
                PaymentWebhookEvent.event_id == event["event_id"]
            )
        )

        if existing.scalar_one_or_none():
            return {
                "message": "Webhook already processed.",
                "duplicate": True,
            }

        raise HTTPException(409, "Payment event conflict.")

    except Exception:
        await db.rollback()
        raise