import os
import pytest

from types import SimpleNamespace
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SESSION_SECRET", "test-only-secret")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-client-id")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "test-client-secret")
os.environ.setdefault("FRONTEND_URL", "http://localhost:8000")
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.database import Base
from src.models.listings import Listing
from src.models.users import User
from src.models.categories import Category
from src.models.listing_location import ListingLocation
from src.models.listing_moderation import ListingModeration
from src.main import app
from src.dependencies import get_db
from src.services.session_service import get_current_user
from src.services.listing_service import ListingService
from src.services.session_service import get_current_session, hash_token
from src.services.exceptions import ConflictError
from src.services.exceptions import NotFoundError, BusinessRuleError

@pytest.fixture
def client(monkeypatch):
    db = MagicMock()

    monkeypatch.setitem(
        app.dependency_overrides,
        get_db,
        lambda: db
    )

    with TestClient(app) as client:
        yield client

def test_pending_listings_unauthenticated(client):
    response = client.get(
        "/api/v2/listings/pending-review"
    )

    assert response.status_code == 401

def test_pending_listings_regular_user(client, monkeypatch):
    user = SimpleNamespace(
        id="user_123",
        role="user"
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: user
    )

    response = client.get(
        "/api/v2/listings/pending-review"
    )

    assert response.status_code == 403

def test_pending_listings_admin(client, monkeypatch):
    admin = SimpleNamespace(
        id="admin_123",
        role="admin"
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: admin
    )

    fake_get = MagicMock(return_value=[])

    monkeypatch.setattr(
        ListingService,
        "get_pending_listings",
        fake_get
    )

    response = client.get(
        "/api/v2/listings/pending-review"
    )

    assert response.status_code == 200
    assert response.json() == []

    fake_get.assert_called_once()

@pytest.fixture
def admin_session(monkeypatch):
    admin = SimpleNamespace(
        id="admin_123",
        role="admin"
    )

    session = SimpleNamespace(
        user_id="admin_123",
        csrf_token_hash=hash_token("test-csrf-token")
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: admin
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_session,
        lambda: session
    )

    return session

@pytest.mark.parametrize(
    "token",
    [None, "wrong-token"]
)
def test_review_invalid_csrf(
    client, monkeypatch, admin_session, token
):
    fake_review = MagicMock()

    monkeypatch.setattr(
        ListingService,
        "review_listing",
        fake_review
    )

    headers = {}

    if token is not None:
        headers["X-CSRF-Token"] = token

    response = client.patch(
        "/api/v2/listings/42/review",
        headers=headers,
        json={
            "status": "approved",
            "content_version": 1
        }
    )

    assert response.status_code == 403

    fake_review.assert_not_called()

def test_review_conflict(client, monkeypatch, admin_session):
    fake_review = MagicMock(
        side_effect=ConflictError("Listing content has changed")
    )

    monkeypatch.setattr(
        ListingService,
        "review_listing",
        fake_review
    )

    response = client.patch(
        "/api/v2/listings/42/review",
        headers={
            "X-CSRF-Token": "test-csrf-token"
        },
        json={
            "status": "approved",
            "content_version": 1
        }
    )

    assert response.status_code == 409

    assert response.json()["detail"] == "Listing content has changed"

    fake_review.assert_called_once()

@pytest.fixture
def approved_listing():
    return {
        "id": 42,
        "title": "Bosch bušilica",
        "description": "Aku bušilica",
        "price_cents": 1500,
        "deposit_cents": 5000,
        "status": "active",
        "content_version": 1,
        "created_at": "2026-12-12T12:00:00Z",
        "owner": {
            "id": "user_123",
            "full_name": "Test User"
        },
        "category": {
            "name": "Tools & garden"
        },
        "location": {
            "public_location": "Zagreb"
        },
        "images": [],
        "tags": [],
        "features": []
    }

def test_review_success(
    client, monkeypatch, admin_session, approved_listing
):
    fake_review = MagicMock(
        return_value=approved_listing
    )

    monkeypatch.setattr(
        ListingService,
        "review_listing",
        fake_review
    )

    response = client.patch(
        "/api/v2/listings/42/review",
        headers={
            "X-CSRF-Token": "test-csrf-token"
        },
        json={
            "status": "approved",
            "content_version": 1
        }
    )

    assert response.status_code == 200
    assert response.json()["id"] == 42
    assert response.json()["is_available"] is True

    fake_review.assert_called_once()

    arguments = fake_review.call_args.kwargs

    assert arguments["listing_id"] == 42
    assert arguments["admin_id"] == "admin_123"
    assert arguments["decision"].status == "approved"
    assert arguments["decision"].content_version == 1

@pytest.mark.parametrize(
    "payload",
    [
        {"status": "active", "content_version": 1},
        {"status": "approved", "content_version": 0},
        {"status": "approved"}
    ]
)
def test_review_invalid_payload(
    client, monkeypatch, admin_session, payload
):
    fake_review = MagicMock()

    monkeypatch.setattr(
        ListingService,
        "review_listing",
        fake_review
    )

    response = client.patch(
        "/api/v2/listings/42/review",
        headers={
            "X-CSRF-Token": "test-csrf-token"
        },
        json=payload
    )

    assert response.status_code == 422

    fake_review.assert_not_called()

@pytest.mark.parametrize(
    "error, expected_status",
    [
        (NotFoundError("Oglas", 42), 404),
        (BusinessRuleError("Rejection reason is required"), 422)
    ]
)
def test_review_service_errors(
    client, monkeypatch, admin_session, error, expected_status
):
    fake_review = MagicMock(side_effect=error)

    monkeypatch.setattr(
        ListingService,
        "review_listing",
        fake_review
    )

    response = client.patch(
        "/api/v2/listings/42/review",
        headers={
            "X-CSRF-Token": "test-csrf-token"
        },
        json={
            "status": "rejected",
            "content_version": 1
        }
    )

    assert response.status_code == expected_status
    assert response.json()["detail"] == error.message

    fake_review.assert_called_once()

@pytest.fixture
def public_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False}
    )

    Base.metadata.create_all(
      engine,
      tables=[
         User.__table__,
         Category.__table__,
         Listing.__table__,
         ListingLocation.__table__,
         ListingModeration.__table__
      ]
    )

    with Session(engine) as db:
        db.add(
            User(
                id="user_123",
                name="Test User",
                email="test@example.com",
                role="user",
                is_active=True
            )
        )
        db.add(
            User(
               id="admin_123",
               name="Test Admin",
               email="admin@example.com",
               role="admin",
               is_active=True
            )
         )

        db.add(Category(id=1, name="Tools & garden"))
        db.flush()

        for listing_id, status in [
            (1, "active"),
            (2, "pending_review"),
            (3, "rejected")
        ]:
            db.add(
                Listing(
                    id=listing_id,
                    title=f"Test listing {listing_id}",
                    owner_id="user_123",
                    category_id=1,
                    price_cents=1500,
                    status=status,
                    content_version=2 if listing_id == 3 else 1
                )
            )

        db.flush()

        db.add_all([
            ListingModeration(
                listing_id=3,
                content_version=2,
                status="rejected",
                reason="Internal AI note",
                reviewed_by=None
            ),
            ListingModeration(
                listing_id=3,
                content_version=1,
                status="rejected",
                reason="Previous version",
                reviewed_by="admin_123"
            )
        ])

        db.commit()

    def override_get_db():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(
        app.dependency_overrides,
        get_db,
        override_get_db
    )

    try:
        with TestClient(app) as client:
            yield client
    finally:
        engine.dispose()

def test_public_listings_only_active(public_client):
    response = public_client.get("/api/v2/listings")

    assert response.status_code == 200

    listings = response.json()

    assert len(listings) == 1
    assert listings[0]["id"] == 1

    assert "rejection_reason" not in listings[0]

    assert "rejection_reason" not in public_client.get("/api/v2/listings/1").json()

@pytest.mark.parametrize(
    "listing_id, expected_status",
    [
        (1, 200),
        (2, 404),
        (3, 404)
    ]
)
def test_public_listing_visibility(
    public_client, listing_id, expected_status
):
    response = public_client.get(
        f"/api/v2/listings/{listing_id}"
    )

    assert response.status_code == expected_status

@pytest.mark.parametrize(
    "decision, expected_http_status",
    [
        ("approved", 200),
        ("rejected", 404)
    ]
)
def test_review_changes_visibility(
    public_client, admin_session, decision, expected_http_status
):
    before = public_client.get("/api/v2/listings/2")

    assert before.status_code == 404

    response = public_client.patch(
        "/api/v2/listings/2/review",
        headers={
            "X-CSRF-Token": "test-csrf-token"
        },
        json={
            "status": decision,
            "reason": "Administrator decision",
            "content_version": 1
        }
    )

    assert response.status_code == 200

    after = public_client.get("/api/v2/listings/2")

    assert after.status_code == expected_http_status

    pending = public_client.get(
        "/api/v2/listings/pending-review"
    )

    assert pending.status_code == 200
    assert pending.json() == []

def test_rejection_reason_only_for_current_version_and_owner(
    public_client, admin_session, monkeypatch
):
    path = "/api/v2/listings"
    reason = "Fotografija ne odgovara opisu predmeta."

    review = public_client.patch(
        f"{path}/2/review",
        headers={
            "X-CSRF-Token": "test-csrf-token"
        },
        json={
            "status": "rejected",
            "reason": reason,
            "content_version": 1
        }
    )

    assert review.status_code == 200
    assert "rejection_reason" not in review.json()

    # Administrator nije vlasnik nijednog oglasa
    other = public_client.get(
        f"{path}/me?owner_id=user_123"
    )

    assert other.status_code == 200
    assert other.json() == []

    # Simulacija prijavljenog vlasnika oglasa
    user = SimpleNamespace(
        id="user_123",
        role="user"
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: user
    )

    response = public_client.get(f"{path}/me")

    assert response.status_code == 200

    listings = response.json()

    assert len(listings) == 3

    assert {
        item["id"]: item["rejection_reason"]
        for item in listings
    } == {
        1: None,
        2: reason,
        3: None
    }

    assert public_client.get(f"{path}/2").status_code == 404

def test_my_listings_requires_login(public_client):
    response = public_client.get("/api/v2/listings/me")

    assert response.status_code == 401

def test_archive_listing_unauthenticated(client):
    response = client.patch(
        "/api/v2/listings/1/archive"
    )

    assert response.status_code == 401