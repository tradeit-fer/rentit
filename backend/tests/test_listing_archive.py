import os
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SESSION_SECRET", "test-only-secret")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-client-id")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "test-client-secret")
os.environ.setdefault("FRONTEND_URL", "http://localhost:8000")

from src.database import Base
from src.dependencies import get_db
from src.main import app
from src.models import Listing, PaymentCustomer, Rental, RentalRequest, RentalTerms, User
from src.services import payment_service, rental_service
from src.services.payment_provider import ProviderPayment
from src.services.session_service import get_current_session, hash_token


URL = "/api/v2/listings/1"
HEADERS = {"X-CSRF-Token": "archive-test"}

@pytest.fixture
def archive_app(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'archive.db'}")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        db.add_all([
            User(
                id="owner",
                name="Owner",
                email="owner@example.com",
                role="user",
                is_active=True
            ),
            User(
                id="other",
                name="Other",
                email="other@example.com",
                role="user",
                is_active=True
            ),
        ])

        db.flush()

        db.add(
            Listing(
                id=1,
                title="Camera",
                price_cents=1500,
                owner_id="owner"
            )
        )

        db.commit()

    def get_test_db():
        with Session(engine) as db:
            yield db

    session = SimpleNamespace(
        user_id="owner",
        csrf_token_hash=hash_token("archive-test")
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_db,
        get_test_db
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_session,
        lambda: session
    )

    try:
        with TestClient(app) as client:
            yield client, engine, session
    finally:
        engine.dispose()

def archive(client):
    response = client.patch(
        URL + "/archive",
        headers=HEADERS
    )

    assert response.status_code == 204, response.text
    assert response.content == b""

def test_archive_csrf_token_alone_is_not_login(
    archive_app, monkeypatch
):
    client, _, _ = archive_app

    monkeypatch.delitem(
        app.dependency_overrides,
        get_current_session
    )

    response = client.patch(
        URL + "/archive",
        headers=HEADERS
    )

    assert response.status_code == 401

@pytest.mark.parametrize(
    "headers",
    [{}, {"X-CSRF-Token": "wrong"}],
    ids=["missing", "wrong"]
)
def test_archive_invalid_csrf(archive_app, headers):
    client, _, _ = archive_app

    response = client.patch(
        URL + "/archive",
        headers=headers
    )

    assert response.status_code == 403
    assert client.get(URL).json()["status"] == "active"

def test_archive_not_owner(archive_app):
    client, _, session = archive_app

    session.user_id = "other"

    response = client.patch(
        URL + "/archive",
        headers=HEADERS
    )

    assert response.status_code == 403
    assert client.get(URL).json()["status"] == "active"

def test_archive_missing_listing(archive_app):
    client, _, _ = archive_app

    response = client.patch(
        "/api/v2/listings/99/archive",
        headers=HEADERS
    )

    assert response.status_code == 404

@pytest.mark.parametrize(
    "initial",
    ["active", "pending_review", "rejected"]
)
def test_archive_allowed_status_and_visibility(
    archive_app, initial
):
    client, engine, session = archive_app

    with Session(engine) as db:
        db.get(Listing, 1).status = initial
        db.commit()

    if initial == "active":
        assert client.get(URL).status_code == 200

        assert [
            p["id"] for p in client.get("/api/v2/listings").json()
        ] == [1]

    archive(client)

    assert client.get(URL).status_code == 404
    assert client.get("/api/v2/listings").json() == []

    [item] = client.get("/api/v2/listings/me").json()

    assert item["id"] == 1
    assert item["status"] == "archived"
    assert item["is_available"] is False
    assert item["price_per_day"] == 1500
    assert item["content_version"] == 1

    session.user_id = "other"

    assert client.get("/api/v2/listings/me").json() == []

def test_archive_repeated_request_preserves_timestamp(archive_app):
    client, engine, _ = archive_app

    previous = datetime(2020, 1, 1)

    with Session(engine) as db:
        row = db.get(Listing, 1)
        row.status = "archived"
        row.updated_at = previous
        db.commit()

    archive(client)

    with Session(engine) as db:
        row = db.get(Listing, 1)

        assert row.status == "archived"
        assert row.updated_at == previous


def test_archive_unexpected_status(archive_app):
    client, engine, _ = archive_app

    with Session(engine) as db:
        db.get(Listing, 1).status = "unknown"
        db.commit()

    response = client.patch(
        URL + "/archive",
        headers=HEADERS
    )

    assert response.status_code == 409

    with Session(engine) as db:
        assert db.get(Listing, 1).status == "unknown"

def test_archive_prevents_edit(archive_app):
    client, _, _ = archive_app

    archive(client)

    edit = dict(
        title="New",
        category="Photo",
        location="Zagreb",
        price_per_day=900,
        deposit=0,
        content_version=1
    )

    response = client.put(
        URL,
        headers=HEADERS,
        json=edit
    )

    assert response.status_code == 409


def test_archive_prevents_admin_approval(archive_app):
    client, engine, session = archive_app

    with Session(engine) as db:
        db.get(Listing, 1).status = "pending_review"
        db.get(User, "other").role = "admin"
        db.commit()

    archive(client)

    session.user_id = "other"

    assert client.get(
        "/api/v2/listings/pending-review"
    ).json() == []

    review = {
        "status": "approved",
        "content_version": 1
    }

    response = client.patch(
        URL + "/review",
        headers=HEADERS,
        json=review
    )

    assert response.status_code == 409

def test_archive_blocks_new_quote(archive_app):
    client, _, session = archive_app

    archive(client)

    session.user_id = "other"

    dates = dict(
        listing_id=1,
        start_date="2030-02-01",
        end_date="2030-02-03"
    )

    response = client.post(
        "/api/v2/rentals/quote",
        json=dates
    )

    assert response.status_code == 400


def test_archive_blocks_new_request_in_service(archive_app):
    client, engine, _ = archive_app

    archive(client)

    data = SimpleNamespace(
        listing_id=1,
        start_date=datetime(2030, 2, 1),
        end_date=datetime(2030, 2, 3)
    )

    with Session(engine) as db:
        assert rental_service.create_booking(
            db, data, "other"
        ) is None

        assert db.scalar(
            select(RentalRequest.id)
        ) is None

def test_archive_preserves_rental_terms_and_handover(archive_app):
    client, engine, _ = archive_app

    with Session(engine) as db:
        db.add(
            RentalRequest(
                id=1,
                listing_id=1,
                renter_id="other",
                start_date=datetime(2030, 1, 1),
                end_date=datetime(2030, 1, 2)
            )
        )
        db.add(
            PaymentCustomer(
                user_id="other",
                provider="stripe",
                provider_customer_id="cus_test_other",
                default_payment_method_id="pm_test_other",
            )
        )

        db.commit()

        rental = rental_service.accept_request(
            db, 1, "owner"
        )

        class FakeProvider:
            def authorize_deposit(self, **kwargs):
                return ProviderPayment(
                    payment_id="pi_archive_test",
                    status="requires_capture",
                    amount_cents=0,
                    currency="eur",
                )

        payment_service.authorize_rental_deposit(
            db, rental, "owner", FakeProvider()
        )
        rental_id = rental.id

        db.get(Listing, 1).price_cents = 2000
        db.commit()

    archive(client)

    with Session(engine) as db:
        terms = db.get(RentalTerms, rental_id)

        assert terms.rental_amount_cents == 1500
        assert terms.platform_fee_cents == 150
        assert terms.total_amount_cents == 1650

        assert db.get(
            Rental, rental_id
        ).status == "confirmed"

        assert db.get(
            RentalRequest, 1
        ).status == "accepted"

    for stage in ("pickup", "return"):
        response = client.post(
            f"/api/v2/rentals/{rental_id}/handover",
            headers=HEADERS,
            json={"stage": stage}
        )

        assert response.status_code == 200

    with Session(engine) as db:
        assert db.get(
            Rental, rental_id
        ).status == "completed"
