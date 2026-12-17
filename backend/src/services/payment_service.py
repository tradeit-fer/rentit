"""Database coordination for Stripe customer setup and payment webhooks."""

import os
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.models.payments import Payment, PaymentCustomer, PaymentEvent, PaymentWebhookEvent
from src.models.rentals import Rental
from src.models.users import User
from src.services.payment_provider import StripePaymentProvider


def _provider_value(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def create_card_setup_session(db: Session, user: User, listing_id: str) -> dict[str, str]:
    """Create a Stripe-hosted test-mode Checkout flow to save a card off-session."""
    provider = StripePaymentProvider()
    record = db.get(PaymentCustomer, user.id)
    if record is None:
        customer_id = provider.create_customer(
            email=user.email,
            name=user.name,
            user_id=user.id,
            idempotency_key=f"rentit-user-customer-{user.id}",
        )
        record = PaymentCustomer(
            user_id=user.id,
            provider="stripe",
            provider_customer_id=customer_id,
        )
        db.add(record)
        db.commit()
        db.refresh(record)

    frontend_url = os.environ["FRONTEND_URL"].rstrip("/")
    session_id, checkout_url = provider.create_card_setup_session(
        customer_id=record.provider_customer_id,
        user_id=user.id,
        success_url=f"{frontend_url}/?payment_setup=success#/booking/{listing_id}",
        cancel_url=f"{frontend_url}/?payment_setup=cancelled#/booking/{listing_id}",
        idempotency_key=f"rentit-card-setup-{user.id}-{uuid4()}",
    )
    return {"session_id": session_id, "url": checkout_url}


def has_saved_card(db: Session, user_id: str) -> bool:
    record = db.get(PaymentCustomer, user_id)
    return bool(record and record.default_payment_method_id)


def authorize_rental_deposit(
    db: Session,
    rental: Rental,
    actor_id: str,
    provider: StripePaymentProvider | None = None,
) -> dict:
    """Authorize the saved card for the snapshotted deposit and audit the result."""
    request = rental.request
    amount = request.deposit_cents or 0
    customer = db.get(PaymentCustomer, rental.renter_id)
    attempt_count = db.scalar(
        select(func.count(Payment.id)).where(
            Payment.rental_id == rental.id,
            Payment.purpose == "deposit_authorization",
        )
    )
    attempt_number = attempt_count + 1
    idempotency_key = f"rental-{rental.id}-deposit-auth-{attempt_number}"
    payment = Payment(
        rental_id=rental.id,
        purpose="deposit_authorization",
        provider="stripe",
        status="pending",
        amount_cents=amount,
        currency="eur",
        idempotency_key=idempotency_key,
    )
    db.add(payment)
    db.flush()
    db.add(
        PaymentEvent(
            payment_id=payment.id,
            event_type="authorization_requested",
            actor_id=actor_id,
            amount_cents=amount,
            provider="stripe",
            idempotency_key=f"{idempotency_key}:requested",
        )
    )
    db.commit()

    if amount == 0:
        payment.status = "not_required"
        rental.status = "confirmed"
        request.status = "accepted"
        db.add(
            PaymentEvent(
                payment_id=payment.id,
                event_type="authorization_not_required",
                actor_id=actor_id,
                amount_cents=0,
                reason="The agreed deposit is zero.",
                provider="stripe",
                idempotency_key=f"{idempotency_key}:not-required",
            )
        )
        db.commit()
        return {"status": payment.status, "authorization_expires_at": None}

    if customer is None or not customer.default_payment_method_id:
        _mark_authorization_failed(
            db, rental, request, payment, actor_id, "NO_SAVED_PAYMENT_METHOD"
        )
        return {"status": payment.status, "authorization_expires_at": None}

    try:
        provider = provider or StripePaymentProvider()
        result = provider.authorize_deposit(
            amount_cents=amount,
            customer_id=customer.provider_customer_id,
            payment_method_id=customer.default_payment_method_id,
            idempotency_key=idempotency_key,
            metadata={"rental_id": str(rental.id), "request_id": str(request.id)},
        )
        payment.provider_payment_id = result.payment_id
        payment.status = result.status
        payment.authorization_expires_at = result.authorization_expires_at
        if result.status == "requires_capture":
            payment.status = "authorized"
            rental.status = "confirmed"
            request.status = "accepted"
            event_type = "deposit_authorized"
        else:
            rental.status = "payment_failed"
            request.status = "payment_failed"
            event_type = "authorization_action_required"
        db.add(
            PaymentEvent(
                payment_id=payment.id,
                event_type=event_type,
                actor_id=actor_id,
                amount_cents=amount,
                provider="stripe",
                details={"provider_status": result.status},
                idempotency_key=f"{idempotency_key}:result",
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        _mark_authorization_failed(
            db, rental, request, payment, actor_id, "STRIPE_AUTHORIZATION_FAILED"
        )

    return {
        "status": payment.status,
        "authorization_expires_at": payment.authorization_expires_at,
    }


def _mark_authorization_failed(db, rental, request, payment, actor_id, reason):
    payment.status = "failed"
    rental.status = "payment_failed"
    request.status = "payment_failed"
    db.add(
        PaymentEvent(
            payment_id=payment.id,
            event_type="authorization_failed",
            actor_id=actor_id,
            amount_cents=payment.amount_cents,
            reason=reason,
            provider="stripe",
            idempotency_key=f"{payment.idempotency_key}:failed",
        )
    )
    db.commit()


def process_stripe_webhook(db: Session, event) -> bool:
    """Apply a verified Stripe event once; return False for a duplicate delivery."""
    event_id = str(_provider_value(event, "id", ""))
    event_type = str(_provider_value(event, "type", ""))
    if not event_id or not event_type:
        raise ValueError("Stripe event is missing its id or type.")

    if db.scalar(
        select(PaymentWebhookEvent.id).where(
            PaymentWebhookEvent.provider_event_id == event_id
        )
    ) is not None:
        return False

    if event_type == "setup_intent.succeeded":
        data = _provider_value(event, "data", {})
        setup_intent = _provider_value(data, "object", {})
        customer_id = _provider_value(setup_intent, "customer")
        payment_method_id = _provider_value(setup_intent, "payment_method")
        metadata = _provider_value(setup_intent, "metadata", {}) or {}
        user_id = _provider_value(metadata, "rentit_user_id")
        record = db.scalar(
            select(PaymentCustomer).where(
                PaymentCustomer.provider_customer_id == customer_id
            )
        )
        if (
            record is None
            or not payment_method_id
            or (user_id and user_id != record.user_id)
        ):
            raise ValueError("SetupIntent does not match a RentIt customer.")
        record.default_payment_method_id = str(payment_method_id)

    db.add(
        PaymentWebhookEvent(
            provider_event_id=event_id,
            event_type=event_type,
        )
    )
    db.commit()
    return True
