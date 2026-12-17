from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.database import Base
from src.models.payments import PaymentCustomer, PaymentWebhookEvent
from src.models.payments import Payment, PaymentEvent
from src.models.rental_request import RentalRequest
from src.models.rentals import Rental
from src.dependencies import get_db
from src.main import app
from src.services import payment_service
from src.services.payment_provider import ProviderPayment
from src.services.session_service import get_current_user, verify_csrf


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = Session(engine, expire_on_commit=False)
    yield session
    session.close()
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_setup_session_creates_and_persists_provider_customer(db, monkeypatch):
    user = SimpleNamespace(id="user-1", name="Test User", email="test@example.test")
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5500")

    class FakeProvider:
        def __init__(self):
            pass

        def create_customer(self, **kwargs):
            assert kwargs["user_id"] == "user-1"
            return "cus_test_1"

        def create_card_setup_session(self, **kwargs):
            assert kwargs["customer_id"] == "cus_test_1"
            assert "#/booking/camera" in kwargs["success_url"]
            return "cs_test_1", "https://checkout.stripe.test/session"

    monkeypatch.setattr(payment_service, "StripePaymentProvider", FakeProvider)

    result = payment_service.create_card_setup_session(db, user, "camera")

    assert result == {
        "session_id": "cs_test_1",
        "url": "https://checkout.stripe.test/session",
    }
    saved = db.get(PaymentCustomer, "user-1")
    assert saved.provider_customer_id == "cus_test_1"
    assert saved.default_payment_method_id is None


def test_setup_intent_webhook_saves_method_and_deduplicates(db):
    db.add_all(
        [
            PaymentCustomer(user_id="user-1", provider_customer_id="cus_test_1"),
        ]
    )
    db.commit()
    event = {
        "id": "evt_test_setup_1",
        "type": "setup_intent.succeeded",
        "data": {
            "object": {
                "customer": "cus_test_1",
                "payment_method": "pm_test_1",
                "metadata": {"rentit_user_id": "user-1"},
            }
        },
    }

    assert payment_service.process_stripe_webhook(db, event) is True
    assert payment_service.process_stripe_webhook(db, event) is False
    assert db.get(PaymentCustomer, "user-1").default_payment_method_id == "pm_test_1"
    assert db.query(PaymentWebhookEvent).count() == 1


def test_setup_intent_webhook_rejects_unlinked_customer(db):
    event = SimpleNamespace(
        id="evt_test_orphan",
        type="setup_intent.succeeded",
        data=SimpleNamespace(
            object=SimpleNamespace(
                customer="cus_unknown",
                payment_method="pm_test_1",
                metadata={"rentit_user_id": "missing-user"},
            )
        ),
    )

    with pytest.raises(ValueError, match="does not match"):
        payment_service.process_stripe_webhook(db, event)
    assert db.query(PaymentWebhookEvent).count() == 0


def test_card_setup_endpoint_requires_session_and_csrf(monkeypatch):
    db = SimpleNamespace(rollback=lambda: None)
    user = SimpleNamespace(id="user-1")
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    monkeypatch.setitem(app.dependency_overrides, verify_csrf, lambda: None)
    monkeypatch.setattr(
        "src.controllers.payments.create_card_setup_session",
        lambda db, user, listing_id: {
            "session_id": "cs_test_1",
            "url": "https://checkout.test",
        },
    )
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v2/payments/card-setup",
                json={"listing_id": "camera"},
                headers={"X-CSRF-Token": "test"},
            )
        assert response.status_code == 200
        assert response.json()["session_id"] == "cs_test_1"
    finally:
        app.dependency_overrides.clear()


def test_webhook_endpoint_verifies_signature_before_processing(monkeypatch):
    db = SimpleNamespace(rollback=lambda: None)
    event = {"id": "evt_test_1", "type": "setup_intent.succeeded"}

    class FakeProvider:
        def __init__(self, secret_key):
            assert secret_key == "sk_test_example"

        def verify_webhook(self, payload, signature, signing_secret):
            assert payload == b"signed payload"
            assert signature == "test-signature"
            assert signing_secret == "whsec_example"
            return event

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_example")
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    monkeypatch.setattr("src.controllers.payments.StripePaymentProvider", FakeProvider)
    process = SimpleNamespace(calls=[])

    def fake_process(session, stripe_event):
        process.calls.append((session, stripe_event))
        return True

    monkeypatch.setattr("src.controllers.payments.process_stripe_webhook", fake_process)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v2/payments/webhook",
                content=b"signed payload",
                headers={"Stripe-Signature": "test-signature"},
            )
        assert response.status_code == 200
        assert response.json() == {"received": True}
        assert process.calls == [(db, event)]
    finally:
        app.dependency_overrides.clear()


def _saved_rental(db, deposit_cents=5000):
    request = RentalRequest(
        id=11,
        listing_id=7,
        renter_id="user-1",
        start_date=datetime(2027, 1, 10),
        end_date=datetime(2027, 1, 11),
        status="payment_pending",
        rental_amount_cents=1200,
        service_fee_cents=120,
        deposit_cents=deposit_cents,
    )
    rental = Rental(
        id=23,
        request_id=11,
        listing_id=7,
        renter_id="user-1",
        status="payment_pending",
        request=request,
    )
    db.add_all([request, rental])
    db.add(
        PaymentCustomer(
            user_id="user-1",
            provider_customer_id="cus_test_1",
            default_payment_method_id="pm_test_1",
        )
    )
    db.commit()
    return rental


def test_deposit_authorization_records_provider_reference_and_audit_event(db):
    rental = _saved_rental(db)

    class FakeProvider:
        def authorize_deposit(self, **kwargs):
            assert kwargs["amount_cents"] == 5000
            assert kwargs["customer_id"] == "cus_test_1"
            assert kwargs["payment_method_id"] == "pm_test_1"
            return ProviderPayment(
                payment_id="pi_test_deposit",
                status="requires_capture",
                amount_cents=5000,
                currency="eur",
                authorization_expires_at=None,
            )

    result = payment_service.authorize_rental_deposit(db, rental, "owner-1", FakeProvider())

    payment = db.query(Payment).one()
    assert result["status"] == "authorized"
    assert rental.status == "confirmed"
    assert rental.request.status == "accepted"
    assert payment.provider_payment_id == "pi_test_deposit"
    assert payment.status == "authorized"
    assert [event.event_type for event in db.query(PaymentEvent).all()] == [
        "authorization_requested",
        "deposit_authorized",
    ]


def test_failed_deposit_authorization_is_recorded_for_retry(db):
    rental = _saved_rental(db)

    class FailedProvider:
        def authorize_deposit(self, **kwargs):
            raise RuntimeError("simulated decline")

    result = payment_service.authorize_rental_deposit(db, rental, "owner-1", FailedProvider())

    payment = db.query(Payment).one()
    assert result["status"] == "failed"
    assert rental.status == "payment_failed"
    assert rental.request.status == "payment_failed"
    assert payment.status == "failed"
    failure = db.query(PaymentEvent).filter_by(event_type="authorization_failed").one()
    assert failure.reason == "STRIPE_AUTHORIZATION_FAILED"
