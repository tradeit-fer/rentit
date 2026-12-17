import os
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from src.dependencies import get_db
from src.models.users import User
from src.schemas.error import ErrorResponse
from src.schemas.payments import (
    CardSetupRequest,
    PaymentMethodStatusResponse,
    PaymentSetupResponse,
)
from src.services.payment_provider import StripePaymentProvider
from src.services.payment_service import (
    create_card_setup_session,
    has_saved_card,
    process_stripe_webhook,
)
from src.services.session_service import get_current_user, verify_csrf


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v2/payments", tags=["Payments"])


@router.post(
    "/card-setup",
    response_model=PaymentSetupResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)
def start_card_setup(
    payload: CardSetupRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    """Return a Stripe-hosted page where the current user can save a test card."""
    try:
        return create_card_setup_session(db, current_user, payload.listing_id)
    except Exception as exc:
        db.rollback()
        logger.exception("Could not start Stripe card setup")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "PAYMENT_PROVIDER_UNAVAILABLE", "message": "Card setup is unavailable."},
        ) from exc


@router.get("/card-status", response_model=PaymentMethodStatusResponse)
def card_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return {"has_saved_card": has_saved_card(db, current_user.id)}


@router.post("/webhook")
async def stripe_webhook(
    request: Request,
    db: Session = Depends(get_db),
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
):
    """Verify Stripe's signature before updating payment-method state."""
    secret_key = os.getenv("STRIPE_SECRET_KEY", "")
    signing_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    if not secret_key.startswith("sk_test_") or not signing_secret.startswith("whsec_"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "PAYMENT_PROVIDER_UNAVAILABLE", "message": "Stripe test webhook is not configured."},
        )
    if not stripe_signature:
        raise HTTPException(status_code=400, detail="Missing Stripe-Signature header.")

    payload = await request.body()
    try:
        provider = StripePaymentProvider(secret_key)
        event = provider.verify_webhook(payload, stripe_signature, signing_secret)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook signature.") from exc

    try:
        process_stripe_webhook(db, event)
    except Exception as exc:
        db.rollback()
        logger.exception("Could not process Stripe webhook")
        raise HTTPException(status_code=500, detail="Stripe event could not be processed.") from exc
    return {"received": True}
