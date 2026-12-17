from datetime import datetime, timezone
import pytest

from src.services.payment_provider import StripePaymentProvider


class FakeStripe:
    api_key = None
    calls = []

    class PaymentIntent:
        @staticmethod
        def create(**kwargs):
            FakeStripe.calls.append(("create", kwargs))
            return {
                "id": "pi_test_1",
                "status": "requires_capture",
                "amount": kwargs["amount"],
                "currency": "eur",
                "latest_charge": {
                    "payment_method_details": {
                        "card": {"capture_before": 1_798_000_000}
                    }
                },
            }

        @staticmethod
        def capture(payment_id, **kwargs):
            FakeStripe.calls.append(("capture", payment_id, kwargs))
            return {"id": payment_id, "status": "succeeded", "amount": kwargs["amount_to_capture"]}

        @staticmethod
        def cancel(payment_id, **kwargs):
            FakeStripe.calls.append(("cancel", payment_id, kwargs))
            return {"id": payment_id, "status": "canceled", "amount": 5000}

    class Refund:
        @staticmethod
        def create(**kwargs):
            FakeStripe.calls.append(("refund", kwargs))
            return {"id": "re_test_1", "status": "succeeded", "amount": kwargs["amount"]}


@pytest.fixture(autouse=True)
def clear_calls():
    FakeStripe.calls.clear()


def test_deposit_authorization_uses_manual_capture_and_idempotency():
    provider = StripePaymentProvider("sk_test_example", FakeStripe)

    result = provider.authorize_deposit(
        amount_cents=5000,
        customer_id="cus_test_1",
        payment_method_id="pm_test_1",
        idempotency_key="rental-12-deposit",
        metadata={"rental_id": "12"},
    )

    call = FakeStripe.calls[0]
    assert call[0] == "create"
    assert call[1]["capture_method"] == "manual"
    assert call[1]["confirm"] is True
    assert call[1]["off_session"] is True
    assert call[1]["idempotency_key"] == "rental-12-deposit"
    assert result.payment_id == "pi_test_1"
    assert result.status == "requires_capture"
    assert result.authorization_expires_at == datetime.fromtimestamp(
        1_798_000_000, tz=timezone.utc
    )


def test_capture_release_and_refund_use_provider_idempotency_keys():
    provider = StripePaymentProvider("sk_test_example", FakeStripe)
    provider.capture_deposit(
        payment_id="pi_test_1", amount_cents=1200, idempotency_key="capture-1"
    )
    provider.release_deposit(payment_id="pi_test_1", idempotency_key="release-1")
    refund = provider.refund_rental(
        payment_id="pi_rent_1", amount_cents=600, idempotency_key="refund-1"
    )

    assert FakeStripe.calls[0][2]["idempotency_key"] == "capture-1"
    assert FakeStripe.calls[1][2]["idempotency_key"] == "release-1"
    assert FakeStripe.calls[2][1]["idempotency_key"] == "refund-1"
    assert refund.payment_id == "re_test_1"
    assert refund.amount_cents == 600


def test_provider_refuses_live_keys_for_test_mode():
    with pytest.raises(ValueError, match="test secret key"):
        StripePaymentProvider("sk_live_example", FakeStripe)
