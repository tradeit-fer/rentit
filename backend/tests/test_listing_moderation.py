import pytest

from unittest.mock import MagicMock
from sqlalchemy.orm import Session

from src.services.listing_service import ListingService
from src.services.moderation_service import ModerationService
from src.services.categories import CategoryService
from src.services.exceptions import ModerationError
from src.schemas.listing import ListingCreate
from src.schemas.moderation import ModerationResponse
from src.models.listing_moderation import ListingModeration

from src.models.listings import Listing
from src.schemas.moderation import AdminModerationRequest
from src.services.exceptions import ConflictError, BusinessRuleError
from src.schemas.listing import ListingUpdate
from src.services.exceptions import PermissionDeniedError

@pytest.fixture
def db():
    session = MagicMock(spec=Session)

    def fake_flush():
        listing = session.add.call_args.args[0]
        listing.id = 42

    session.flush.side_effect = fake_flush

    return session

@pytest.fixture
def listing_data():
    return ListingCreate(
        title="Bosch bušilica",
        description="Iznajmljujem bušilicu.",
        category="Tools & garden",
        location="Zagreb",
        price_per_day=1500,
        deposit=5000,
        images=[]
    )

def test_create_approved_listing(monkeypatch, db, listing_data):

    monkeypatch.setattr(
        CategoryService,
        "get_ID_by_name",
        lambda self, name: 1
    )

    def fake_check_content(self, **kwargs):
        return ModerationResponse(
            text_appropriate=True,
            image_appropriate=True,
            category_match=True,
            status="approved",
            reason="Listing is appropriate."
        )

    monkeypatch.setattr(
        ModerationService,
        "check_content",
        fake_check_content
    )

    service = ListingService(db)

    listing = service.create_listing(
        listing_data,
        "user_123"
    )

    assert listing.status == "active"
    assert listing.content_version == 1

    moderation = db.add.call_args_list[1].args[0]

    assert isinstance(moderation, ListingModeration)
    assert moderation.listing_id == 42
    assert moderation.status == "approved"

    db.commit.assert_called_once()

@pytest.mark.parametrize("ai_status", ["rejected", "uncertain"])
def test_create_pending_listing(
    monkeypatch, db, listing_data, ai_status
):
    monkeypatch.setattr(
        CategoryService,
        "get_ID_by_name",
        lambda self, name: 1
    )

    def fake_check_content(self, **kwargs):
        return ModerationResponse(
            text_appropriate=False,
            image_appropriate=True,
            category_match=True,
            status=ai_status,
            reason="Manual review required."
        )

    monkeypatch.setattr(
        ModerationService,
        "check_content",
        fake_check_content
    )

    service = ListingService(db)
    listing = service.create_listing(listing_data, "user_123")

    assert listing.status == "pending_review"

    moderation = db.add.call_args_list[1].args[0]

    assert moderation.status == "review_required"
    assert moderation.result["status"] == ai_status
    assert moderation.reason == "Manual review required."

    db.commit.assert_called_once()

def test_create_listing_ai_error(
    monkeypatch, db, listing_data
):
    monkeypatch.setattr(
        CategoryService,
        "get_ID_by_name",
        lambda self, name: 1
    )

    def fake_check_content(self, **kwargs):
        raise ModerationError("AI service timeout")

    monkeypatch.setattr(
        ModerationService,
        "check_content",
        fake_check_content
    )

    service = ListingService(db)
    listing = service.create_listing(listing_data, "user_123")

    assert listing.status == "pending_review"

    moderation = db.add.call_args_list[1].args[0]

    assert moderation.status == "review_required"
    assert moderation.result is None
    assert moderation.reason == "AI service timeout"

    db.commit.assert_called_once()

@pytest.fixture
def pending_listing():
    return Listing(
        id=42,
        owner_id="user_123",
        status="pending_review",
        content_version=1
    )

@pytest.mark.parametrize(
    "decision_status, expected_status",
    [
        ("approved", "active"),
        ("rejected", "rejected")
    ]
)
def test_admin_review(
    db, pending_listing, decision_status, expected_status
):
    db.scalar.return_value = pending_listing

    decision = AdminModerationRequest(
        status=decision_status,
        reason="Administrator decision",
        content_version=1
    )

    result = ListingService(db).review_listing(
        listing_id=42,
        admin_id="admin_123",
        decision=decision
    )

    assert result.status == expected_status

    moderation = db.add.call_args.args[0]

    assert isinstance(moderation, ListingModeration)
    assert moderation.listing_id == 42
    assert moderation.reviewed_by == "admin_123"
    assert moderation.status == decision_status
    assert moderation.content_version == 1

    db.commit.assert_called_once()

def test_admin_review_outdated_version(db, pending_listing):
    pending_listing.content_version = 2
    db.scalar.return_value = pending_listing

    decision = AdminModerationRequest(
        status="approved",
        content_version=1
    )

    with pytest.raises(ConflictError):
        ListingService(db).review_listing(
            listing_id=42,
            admin_id="admin_123",
            decision=decision
        )

    assert pending_listing.status == "pending_review"

    db.commit.assert_not_called()
    db.add.assert_not_called()
    db.rollback.assert_called_once()

def test_update_listing(monkeypatch, db, pending_listing, listing_data):
    db.scalar.return_value = pending_listing

    monkeypatch.setattr(
        CategoryService,
        "get_ID_by_name",
        lambda self, name: 1
    )

    fake_check = MagicMock(
        return_value=ModerationResponse(
            text_appropriate=True,
            image_appropriate=True,
            category_match=True,
            status="approved",
            reason="Listing is appropriate."
        )
    )

    monkeypatch.setattr(
        ModerationService,
        "check_content",
        fake_check
    )

    data = ListingUpdate(
        **listing_data.model_dump(),
        content_version=1
    )

    data.title = "Izmijenjena Bosch bušilica"

    result = ListingService(db).update_listing(
        listing_id=42,
        owner_id="user_123",
        data=data
    )

    assert result.title == "Izmijenjena Bosch bušilica"
    assert result.content_version == 2
    assert result.status == "active"

    fake_check.assert_called_once()

    moderation = db.add.call_args.args[0]

    assert moderation.content_version == 2
    assert moderation.status == "approved"

    db.commit.assert_called_once()

def test_update_listing_wrong_owner(db, pending_listing, listing_data):
    db.scalar.return_value = pending_listing

    data = ListingUpdate(
        **listing_data.model_dump(),
        content_version=1
    )

    with pytest.raises(PermissionDeniedError):
        ListingService(db).update_listing(
            listing_id=42,
            owner_id="another_user",
            data=data
        )

    db.commit.assert_not_called()
    db.add.assert_not_called()
    db.rollback.assert_called_once()

def test_update_listing_outdated_version(db, pending_listing, listing_data):
    pending_listing.content_version = 2
    db.scalar.return_value = pending_listing

    data = ListingUpdate(
        **listing_data.model_dump(),
        content_version=1
    )

    with pytest.raises(ConflictError):
        ListingService(db).update_listing(
            listing_id=42,
            owner_id="user_123",
            data=data
        )

    assert pending_listing.content_version == 2

    db.commit.assert_not_called()
    db.add.assert_not_called()
    db.rollback.assert_called_once()

def test_update_listing_ai_error(
    monkeypatch, db, pending_listing, listing_data
):
    pending_listing.status = "active"
    db.scalar.return_value = pending_listing

    monkeypatch.setattr(
        CategoryService,
        "get_ID_by_name",
        lambda self, name: 1
    )

    fake_check = MagicMock(
        side_effect=ModerationError("AI service timeout")
    )

    monkeypatch.setattr(
        ModerationService,
        "check_content",
        fake_check
    )

    data = ListingUpdate(
        **listing_data.model_dump(),
        content_version=1
    )

    result = ListingService(db).update_listing(
        listing_id=42,
        owner_id="user_123",
        data=data
    )

    assert result.status == "pending_review"
    assert result.content_version == 2

    moderation = db.add.call_args.args[0]

    assert moderation.status == "review_required"
    assert moderation.result is None
    assert moderation.reason == "AI service timeout"
    assert moderation.content_version == 2

    db.commit.assert_called_once()

def test_admin_reject_without_reason(db, pending_listing):
    db.scalar.return_value = pending_listing

    decision = AdminModerationRequest(
        status="rejected",
        reason=None,
        content_version=1
    )

    with pytest.raises(BusinessRuleError):
        ListingService(db).review_listing(
            listing_id=42,
            admin_id="admin_123",
            decision=decision
        )

    assert pending_listing.status == "pending_review"

    db.add.assert_not_called()
    db.commit.assert_not_called()
    db.rollback.assert_called_once()

def test_admin_review_active_listing(db, pending_listing):
    pending_listing.status = "active"
    db.scalar.return_value = pending_listing

    decision = AdminModerationRequest(
        status="approved",
        content_version=1
    )

    with pytest.raises(ConflictError):
        ListingService(db).review_listing(
            listing_id=42,
            admin_id="admin_123",
            decision=decision
        )

    db.add.assert_not_called()
    db.commit.assert_not_called()
    db.rollback.assert_called_once()