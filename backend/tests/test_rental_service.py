import os
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://app_user:dev_password@localhost:5432/tradeIt",
)
os.environ.setdefault("SESSION_SECRET", "test-only-secret")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-client-id")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "test-client-secret")
os.environ.setdefault("FRONTEND_URL", "http://localhost:8000")

from src.database import Base
from src.dependencies import get_db
from src.models.listings import Listing
from src.models.rental_request import RentalRequest
from src.models.rental_terms import RentalTerms
from src.models.rentals import Rental
from src.models.users import User
from src.main import app
from src.schemas.rentals import (
    RentalBookingCreate,
    RentalBookingResponse,
    RentalQuoteCreate,
)
from src.services import payment_service, rental_service
from src.services.session_service import get_current_user, verify_csrf


@pytest.fixture
def db():
    return MagicMock(spec=Session)


@pytest.fixture
def listing():
    return SimpleNamespace(
        id=7,
        owner_id="owner-1",
        status="active",
        price_cents=1200,
        deposit_cents=5000,
    )


def test_quote_response_matches_calculated_price_contract(db, listing):
    db.get.return_value = listing
    db.scalar.return_value = None

    quote = rental_service.calculate_quote(
        db,
        RentalQuoteCreate(
            listing_id=7,
            start_date=date(2027, 1, 10),
            end_date=date(2027, 1, 11),
        ),
    )

    assert quote is not None
    assert quote.model_dump() == {
        "listing_id": 7,
        "start_date": date(2027, 1, 10),
        "end_date": date(2027, 1, 11),
        "days": 1,
        "price_per_day_cents": 1200,
        "rental_amount_cents": 1200,
        "service_fee_cents": 120,
        "deposit_cents": 5000,
        "total_cents": 1320,
        "total_with_deposit_cents": 6320,
        "currency": "EUR",
    }


def test_quote_is_unavailable_when_dates_are_already_blocked(db, listing):
    db.get.return_value = listing
    db.scalar.return_value = 42

    quote = rental_service.calculate_quote(
        db,
        RentalQuoteCreate(
            listing_id=7,
            start_date=date(2027, 1, 10),
            end_date=date(2027, 1, 11),
        ),
    )

    assert quote is None


@pytest.mark.parametrize(
    "start_date,end_date",
    [
        (date(2027, 1, 13), date(2027, 1, 13)),
        (date(2027, 1, 14), date(2027, 1, 13)),
        (date(2027, 1, 10), date(2027, 1, 12)),
    ],
)
def test_quote_rejects_empty_or_negative_date_ranges(db, listing, start_date, end_date):
    db.get.return_value = listing

    quote = rental_service.calculate_quote(
        db,
        RentalQuoteCreate(listing_id=7, start_date=start_date, end_date=end_date),
    )

    assert quote is None
    db.scalar.assert_not_called()


def test_booking_request_saves_dates_message_terms_and_price_snapshot(
    db, listing, monkeypatch
):
    db.get.return_value = listing
    db.refresh.side_effect = lambda row: setattr(row, "id", 19)
    monkeypatch.setattr(rental_service, "_is_available", lambda *args: True)
    payload = RentalBookingCreate(
        listing_id=7,
        start_date=date(2027, 1, 10),
        end_date=date(2027, 1, 11),
        message_to_owner="Pickup after 10?",
        accepted_terms_version="v1.0",
    )

    request = rental_service.create_booking(db, payload, renter_id="renter-1")

    assert isinstance(request, RentalRequest)
    assert request.start_date == datetime(2027, 1, 10, tzinfo=timezone.utc)
    assert request.end_date == datetime(2027, 1, 11, tzinfo=timezone.utc)
    assert request.message_to_owner == "Pickup after 10?"
    assert request.accepted_terms_version == "v1.0"
    assert request.rental_amount_cents == 1200
    assert request.service_fee_cents == 120
    assert request.deposit_cents == 5000

    response = RentalBookingResponse.model_validate(request)
    assert response.total_cents == 1320
    assert response.total_with_deposit_cents == 6320


def test_owner_acceptance_uses_booking_price_snapshot(db, listing, monkeypatch):
    request = RentalRequest(
        id=11,
        listing_id=7,
        renter_id="renter-1",
        start_date=datetime(2027, 1, 10, tzinfo=timezone.utc),
        end_date=datetime(2027, 1, 11, tzinfo=timezone.utc),
        status="pending",
        rental_amount_cents=1200,
        service_fee_cents=120,
        deposit_cents=5000,
    )
    listing.price_cents = 9900  # cijena je promijenjena nakon slanja zahtjeva
    db.get.side_effect = [request, listing]
    db.flush.side_effect = lambda: setattr(db.add.call_args.args[0], "id", 23)
    monkeypatch.setattr(rental_service, "_is_available", lambda *args: True)

    rental = rental_service.accept_request(db, request_id=11, owner_id="owner-1")

    assert isinstance(rental, Rental)
    assert rental.status == "payment_pending"
    terms = db.add.call_args_list[-1].args[0]
    assert isinstance(terms, RentalTerms)
    assert terms.rental_amount_cents == 1200
    assert terms.platform_fee_cents == 120
    assert terms.total_amount_cents == 1320
    assert request.status == "payment_pending"


def test_owner_acceptance_rejects_request_over_24_hours(db, listing, monkeypatch):
    request = RentalRequest(
        id=11,
        listing_id=7,
        renter_id="renter-1",
        start_date=datetime(2027, 1, 10, tzinfo=timezone.utc),
        end_date=datetime(2027, 1, 12, tzinfo=timezone.utc),
        status="pending",
        rental_amount_cents=2400,
        service_fee_cents=240,
        deposit_cents=5000,
    )
    db.get.side_effect = [request, listing]

    rental = rental_service.accept_request(db, request_id=11, owner_id="owner-1")

    assert rental is None
    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_booking_rejects_owner_booking(db, listing, monkeypatch):
    db.get.return_value = listing
    monkeypatch.setattr(rental_service, "_is_available", lambda *args: True)
    payload = RentalBookingCreate(
        listing_id=7,
        start_date=date(2027, 1, 10),
        end_date=date(2027, 1, 11),
        accepted_terms_version="v1.0",
    )

    request = rental_service.create_booking(db, payload, renter_id="owner-1")

    assert request is None
    db.add.assert_not_called()


def test_booking_rechecks_availability_before_saving(db, listing, monkeypatch):
    db.get.return_value = listing
    monkeypatch.setattr(rental_service, "_is_available", lambda *args: False)
    payload = RentalBookingCreate(
        listing_id=7,
        start_date=date(2027, 1, 10),
        end_date=date(2027, 1, 11),
        accepted_terms_version="v1.0",
    )

    request = rental_service.create_booking(db, payload, renter_id="renter-1")

    assert request is None
    db.add.assert_not_called()


def test_booking_rejects_duration_over_24_hours(db, listing, monkeypatch):
    db.get.return_value = listing
    payload = RentalBookingCreate(
        listing_id=7,
        start_date=date(2027, 1, 10),
        end_date=date(2027, 1, 12),
        accepted_terms_version="v1.0",
    )

    request = rental_service.create_booking(db, payload, renter_id="renter-1")

    assert request is None
    db.add.assert_not_called()
    db.scalar.assert_not_called()


def test_quote_booking_and_acceptance_database_flow_uses_saved_price_snapshot():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    try:
        with session_factory() as session:
            session.add_all(
                [
                    User(
                        id="owner-1",
                        name="Owner",
                        email="owner@example.test",
                        role="user",
                        is_active=True,
                    ),
                    User(
                        id="renter-1",
                        name="Renter",
                        email="renter@example.test",
                        role="user",
                        is_active=True,
                    ),
                ]
            )
            item = Listing(
                owner_id="owner-1",
                title="Projector",
                price_cents=1200,
                deposit_cents=5000,
            )
            session.add(item)
            session.commit()

            quote = rental_service.calculate_quote(
                session,
                RentalQuoteCreate(
                    listing_id=item.id,
                    start_date=date(2027, 1, 10),
                    end_date=date(2027, 1, 11),
                ),
            )
            assert quote is not None
            assert quote.total_cents == 1320
            assert quote.total_with_deposit_cents == 6320

            request = rental_service.create_booking(
                session,
                RentalBookingCreate(
                    listing_id=item.id,
                    start_date=date(2027, 1, 10),
                    end_date=date(2027, 1, 11),
                    message_to_owner="Pickup after 10?",
                    accepted_terms_version="v1.0",
                ),
                renter_id="renter-1",
            )
            assert request is not None
            assert request.status == "pending"
            assert RentalBookingResponse.model_validate(request).total_cents == 1320
            renter_requests = rental_service.list_rental_requests(session, "renter-1", "renter")
            owner_requests = rental_service.list_rental_requests(session, "owner-1", "owner")
            assert [r.id for r in renter_requests] == [request.id]
            assert [r.id for r in owner_requests] == [request.id]
            assert renter_requests[0].listing_title == "Projector"
            assert renter_requests[0].total_cents == 1320
            assert rental_service.list_rental_requests(session, "other-user", "renter") == []

            item.price_cents = 9900
            session.commit()
            rental = rental_service.accept_request(
                session, request_id=request.id, owner_id="owner-1"
            )

            assert rental is not None
            assert rental.status == "payment_pending"
            assert rental.terms is not None
            assert rental.terms.rental_amount_cents == 1200
            assert rental.terms.platform_fee_cents == 120
            assert rental.terms.total_amount_cents == 1320
            assert request.status == "payment_pending"
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def acceptance_api_client(monkeypatch):
    db = MagicMock(spec=Session)
    owner = SimpleNamespace(id="owner-1", role="user")
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: owner)
    monkeypatch.setitem(app.dependency_overrides, verify_csrf, lambda: None)

    with TestClient(app) as client:
        yield client, db


def test_accept_request_endpoint_returns_confirmed_rental(
    acceptance_api_client, monkeypatch
):
    client, db = acceptance_api_client
    accepted_rental = Rental(
        id=23,
        request_id=11,
        listing_id=7,
        renter_id="renter-1",
        status="confirmed",
        terms=RentalTerms(
            rental_id=23,
            rental_amount_cents=3600,
            platform_fee_cents=360,
            total_amount_cents=3960,
        ),
    )
    accept = MagicMock(return_value=accepted_rental)
    monkeypatch.setattr(rental_service, "accept_request", accept)
    authorize = MagicMock(
        return_value={"status": "authorized", "authorization_expires_at": None}
    )
    monkeypatch.setattr(payment_service, "authorize_rental_deposit", authorize)

    response = client.post(
        "/api/v2/rentals/requests/11/accept",
        headers={"X-CSRF-Token": "test"},
    )

    assert response.status_code == 201
    assert response.json() == {
        "id": 23,
        "request_id": 11,
        "listing_id": 7,
        "renter_id": "renter-1",
        "status": "confirmed",
        "deposit_authorization_status": "authorized",
        "authorization_expires_at": None,
        "terms": {
            "rental_amount_cents": 3600,
            "platform_fee_cents": 360,
            "total_amount_cents": 3960,
            "currency": "EUR",
        },
    }
    accept.assert_called_once_with(db=db, request_id=11, owner_id="owner-1")


def test_accept_request_endpoint_returns_not_found_when_service_rejects(
    acceptance_api_client, monkeypatch
):
    client, _ = acceptance_api_client
    monkeypatch.setattr(rental_service, "accept_request", lambda **kwargs: None)

    response = client.post(
        "/api/v2/rentals/requests/11/accept",
        headers={"X-CSRF-Token": "test"},
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "REQUEST_NOT_FOUND_OR_NOT_ACCEPTABLE"


def test_accept_request_endpoint_requires_authentication(monkeypatch):
    db = MagicMock(spec=Session)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)

    with TestClient(app) as client:
        response = client.post("/api/v2/rentals/requests/11/accept")

    assert response.status_code == 401
