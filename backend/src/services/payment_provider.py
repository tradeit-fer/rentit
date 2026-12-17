"""Provider boundary for card payments. Card details stay with Stripe."""

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol


@dataclass(frozen=True)
class ProviderPayment:
    payment_id: str
    status: str
    amount_cents: int
    currency: str
    authorization_expires_at: datetime | None = None


class PaymentProvider(Protocol):
    def authorize_deposit(
        self,
        *,
        amount_cents: int,
        customer_id: str,
        payment_method_id: str,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> ProviderPayment: ...

    def charge_rental(
        self,
        *,
        amount_cents: int,
        customer_id: str,
        payment_method_id: str,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> ProviderPayment: ...

    def capture_deposit(
        self, *, payment_id: str, amount_cents: int, idempotency_key: str
    ) -> ProviderPayment: ...

    def release_deposit(self, *, payment_id: str, idempotency_key: str) -> ProviderPayment: ...

    def refund_rental(
        self, *, payment_id: str, amount_cents: int, idempotency_key: str
    ) -> ProviderPayment: ...


class StripePaymentProvider:
    """Stripe adapter configured for test mode by default and by policy."""

    def __init__(self, secret_key: str | None = None, stripe_module: Any | None = None):
        secret_key = secret_key or os.getenv("STRIPE_SECRET_KEY", "")
        if not secret_key.startswith("sk_test_"):
            raise ValueError("RentIt test payments require a Stripe test secret key (sk_test_...).")

        if stripe_module is None:
            import stripe as stripe_module

        self._stripe = stripe_module
        self._stripe.api_key = secret_key

    def create_customer(
        self, *, email: str, name: str, user_id: str, idempotency_key: str
    ) -> str:
        customer = self._stripe.Customer.create(
            email=email,
            name=name,
            metadata={"rentit_user_id": user_id},
            idempotency_key=idempotency_key,
        )
        return str(self._value(customer, "id"))

    def create_card_setup_session(
        self,
        *,
        customer_id: str,
        user_id: str,
        success_url: str,
        cancel_url: str,
        idempotency_key: str,
    ) -> tuple[str, str]:
        session = self._stripe.checkout.Session.create(
            mode="setup",
            customer=customer_id,
            allowed_payment_method_types=["card"],
            success_url=success_url,
            cancel_url=cancel_url,
            setup_intent_data={"metadata": {"rentit_user_id": user_id}},
            idempotency_key=idempotency_key,
        )
        return str(self._value(session, "id")), str(self._value(session, "url"))

    def verify_webhook(self, payload: bytes, signature: str, signing_secret: str) -> Any:
        if not signing_secret.startswith("whsec_"):
            raise ValueError("A Stripe test webhook signing secret (whsec_...) is required.")
        return self._stripe.Webhook.construct_event(payload, signature, signing_secret)

    @staticmethod
    def _value(obj: Any, key: str, default: Any = None) -> Any:
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default)

    @classmethod
    def _payment(cls, intent: Any) -> ProviderPayment:
        capture_before = None
        charge = cls._value(intent, "latest_charge")
        if charge and not isinstance(charge, str):
            details = cls._value(charge, "payment_method_details") or {}
            card = cls._value(details, "card") or {}
            deadline = cls._value(card, "capture_before")
            if deadline:
                capture_before = datetime.fromtimestamp(int(deadline), tz=timezone.utc)
        return ProviderPayment(
            payment_id=str(cls._value(intent, "id")),
            status=str(cls._value(intent, "status")),
            amount_cents=int(cls._value(intent, "amount", 0)),
            currency=str(cls._value(intent, "currency", "eur")).lower(),
            authorization_expires_at=capture_before,
        )

    def authorize_deposit(
        self,
        *,
        amount_cents: int,
        customer_id: str,
        payment_method_id: str,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> ProviderPayment:
        intent = self._stripe.PaymentIntent.create(
            amount=amount_cents,
            currency="eur",
            customer=customer_id,
            payment_method=payment_method_id,
            confirm=True,
            capture_method="manual",
            off_session=True,
            metadata=metadata,
            expand=["latest_charge"],
            idempotency_key=idempotency_key,
        )
        return self._payment(intent)

    def charge_rental(
        self,
        *,
        amount_cents: int,
        customer_id: str,
        payment_method_id: str,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> ProviderPayment:
        intent = self._stripe.PaymentIntent.create(
            amount=amount_cents,
            currency="eur",
            customer=customer_id,
            payment_method=payment_method_id,
            confirm=True,
            off_session=True,
            metadata=metadata,
            idempotency_key=idempotency_key,
        )
        return self._payment(intent)

    def capture_deposit(
        self, *, payment_id: str, amount_cents: int, idempotency_key: str
    ) -> ProviderPayment:
        intent = self._stripe.PaymentIntent.capture(
            payment_id,
            amount_to_capture=amount_cents,
            idempotency_key=idempotency_key,
        )
        return self._payment(intent)

    def release_deposit(self, *, payment_id: str, idempotency_key: str) -> ProviderPayment:
        intent = self._stripe.PaymentIntent.cancel(
            payment_id,
            idempotency_key=idempotency_key,
        )
        return self._payment(intent)

    def refund_rental(
        self, *, payment_id: str, amount_cents: int, idempotency_key: str
    ) -> ProviderPayment:
        refund = self._stripe.Refund.create(
            payment_intent=payment_id,
            amount=amount_cents,
            idempotency_key=idempotency_key,
        )
        return ProviderPayment(
            payment_id=str(self._value(refund, "id")),
            status=str(self._value(refund, "status")),
            amount_cents=int(self._value(refund, "amount", amount_cents)),
            currency=str(self._value(refund, "currency", "eur")).lower(),
        )
