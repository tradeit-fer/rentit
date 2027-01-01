from datetime import date, datetime, timezone

import sqlalchemy as sa
from sqlalchemy import select, join
from sqlalchemy.orm import Session, joinedload, with_expression
from sqlalchemy.exc import IntegrityError

from src.services.exceptions import PermissionDeniedError, ConflictError, NotFoundError, ModerationError, BusinessRuleError
from src.services.categories import CategoryService
from src.services.user import UserService
from src.services.rental_service import BLOCKING_RENTAL_STATUSES

from src.models.listings import Listing
from src.models.listing_location import ListingLocation
from src.models.rental_request import RentalRequest
from src.models.rentals import Rental

from src.schemas.listing import OwnerInfo, ListingCreate, ListingUpdate
from src.services.moderation_service import ModerationService
from src.models.listing_moderation import ListingModeration
from src.schemas.moderation import AdminModerationRequest

EARTH_RADIUS_KM = 6371.0


def distance_km(lat: float, lng: float):
    # udaljenost u km od točke (lat, lng) do lokacije oglasa (haversine formula)
    # računa se u bazi da se može filtrirati prije paginacije
    listing_lat = sa.cast(ListingLocation.latitude, sa.Float)
    listing_lng = sa.cast(ListingLocation.longitude, sa.Float)

    half_dlat = sa.func.radians(listing_lat - lat) / 2
    half_dlng = sa.func.radians(listing_lng - lng) / 2

    a = (
        sa.func.pow(sa.func.sin(half_dlat), 2)
        + sa.func.cos(sa.func.radians(lat))
        * sa.func.cos(sa.func.radians(listing_lat))
        * sa.func.pow(sa.func.sin(half_dlng), 2)
    )

    # zbog zaokruživanja a zna biti malo veći od 1, pa asin pukne
    a = sa.case((a > 1.0, 1.0), else_=a)

    return 2 * EARTH_RADIUS_KM * sa.func.asin(sa.func.sqrt(a))


class ListingService:
    def __init__(self, db: Session):
        self.db = db
        self.moderation_service = ModerationService()

    def getOwner(self, listingID: int) -> OwnerInfo:
        us = UserService(self.db)
        listing = self.get_listing_by_id(listingID)
        if listing is None:
            raise NotFoundError("Oglas", listingID)
        return us.getOwnerByID(listing.owner_id)

    def create_listing(self, listing: ListingCreate, owner_ID: str) -> Listing:
        category_id = CategoryService(self.db).get_ID_by_name(listing.category)
        (
            listing_status,
            moderation_status,
            moderation_result,
            reason
        ) = self._moderate_content(listing)

        listing_row = Listing(
            title=listing.title,
            description=listing.description,
            owner_id=owner_ID,
            category_id=category_id,
            price_cents=listing.price_per_day,
            deposit_cents=listing.deposit,
            location=ListingLocation(public_location=listing.location),
            tags=listing.tags,
            features=listing.features,
            images=listing.images,
            status=listing_status,
            content_version=1,
        )
        try:
            self.db.add(listing_row)
            self.db.flush()

            moderation_row = ListingModeration(
                listing_id=listing_row.id,
                content_version=listing_row.content_version,
                status=moderation_status,
                reason=reason,
                result=(
                    moderation_result.model_dump(mode="json")
                    if moderation_result is not None
                    else None
                )
            )

            self.db.add(moderation_row)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.db.refresh(listing_row)
        return listing_row

    def get_listings(
            self,
            category: str | None = None,
            search: str | None = None,
            lat: float | None = None,
            lng: float | None = None,
            radius: float | None = None,
            min_price: int | None = None,
            max_price: int | None = None,
            start_date: date | None = None,
            end_date: date | None = None,
            sort: str | None = None,
            page: int = 1,
            limit: int = 20,
        ) -> list[Listing]:
            stmt = (
                sa.select(Listing)
                .outerjoin(ListingLocation, Listing.id == ListingLocation.listing_id)
                .options(
                    joinedload(Listing.category),
                    joinedload(Listing.location),
                    joinedload(Listing.owner),
                ).where(Listing.status == "active")
            )
    
            # 1. Filtriranje po kategoriji (uključujući potkategorije)
            if category:
                cs = CategoryService(self.db)
                categories = cs.get_with_descendants(category, True)
                stmt = stmt.where(Listing.category_id.in_(categories))
    
            # 2. Pretraga po naslovu ili opisu
            if search:
                stmt = stmt.where(
                    sa.or_(
                        Listing.title.ilike(f"%{search}%"),
                        Listing.description.ilike(f"%{search}%"),
                    )
                )
    
            # 3. Filtriranje po rasponu cijene (u centima)
            if min_price is not None:
                stmt = stmt.where(Listing.price_cents >= min_price)
            if max_price is not None:
                stmt = stmt.where(Listing.price_cents <= max_price)
    
            # 4. Udaljenost od točke (lat, lng) i filtriranje u radijusu (km)
            # udaljenost se računa čim je zadana točka, radius je opcionalan
            has_point = lat is not None and lng is not None
            if has_point:
                distance = distance_km(lat, lng)
                stmt = stmt.add_columns(distance)
                if radius is not None:
                    stmt = stmt.where(distance <= radius)

            # 5. Filtriranje po vremenskoj dostupnosti
            if start_date is not None and end_date is not None:
                zauzeto = (
                    sa.select(sa.literal(1))
                    .select_from(RentalRequest)
                    .join(Rental, Rental.request_id == RentalRequest.id)
                    .where(
                        RentalRequest.listing_id == Listing.id,
                        Rental.status.in_(BLOCKING_RENTAL_STATUSES),
                        RentalRequest.start_date < end_date,
                        RentalRequest.end_date > start_date,
                    )
                    .exists()
                )
                stmt = stmt.where(~zauzeto)

            # 6. Sortiranje rezultata
            # Listing.id je uvijek zadnji kriterij da redoslijed bude stabilan kod paginacije
            if sort == "price_asc":
                stmt = stmt.order_by(Listing.price_cents.asc(), Listing.id.desc())
            elif sort == "price_desc":
                stmt = stmt.order_by(Listing.price_cents.desc(), Listing.id.desc())
            elif sort == "distance" and has_point:
                # oglasi bez koordinata idu na kraj
                stmt = stmt.order_by(distance.asc().nulls_last(), Listing.id.desc())
            else:
                # zadano i "newest": najnoviji prvi
                stmt = stmt.order_by(Listing.created_at.desc(), Listing.id.desc())
    
            # 7. Paginacija
            offset = (page - 1) * limit
            stmt = stmt.offset(offset).limit(limit)
    
            if not has_point:
                return list(self.db.scalars(stmt).unique())

            # s točkom je svaki red (oglas, udaljenost)
            listings = []
            for listing, km in self.db.execute(stmt).unique():
                listing.distance = round(km, 1) if km is not None else None
                listings.append(listing)
            return listings

    def archive_listing(self, listing_id: int, owner_id: str) -> None:
        try:
            stmt = (
                sa.select(Listing)
                .where(Listing.id == listing_id)
                .with_for_update()
            )

            listing = self.db.scalar(stmt)

            if listing is None:
                raise NotFoundError("Oglas", listing_id)

            if listing.owner_id != owner_id:
                raise PermissionDeniedError("You do not own this listing")

            if listing.status not in ("active", "pending_review", "rejected", "archived"):
                raise ConflictError("Listing cannot be archived")

            if listing.status != "archived":
                listing.status = "archived"
                listing.updated_at = datetime.now(timezone.utc)

            self.db.commit()

        except Exception:
            self.db.rollback()
            raise
    def update_listing(self, listing_id: int, owner_id: str, data: ListingUpdate) -> Listing:
        try:
            stmt = (
                sa.select(Listing)
                .where(Listing.id == listing_id)
                .with_for_update()
            ) 

            listing = self.db.scalar(stmt)

            if listing is None:
                raise NotFoundError("Oglas", listing_id)

            if listing.owner_id != owner_id:
                raise PermissionDeniedError("You do not own this listing")

            if listing.content_version != data.content_version:
                raise ConflictError("Listing content has changed")

            if listing.status not in ("active", "pending_review", "rejected"):
                raise ConflictError("Listing cannot be edited")

            category_id = CategoryService(self.db).get_ID_by_name(data.category)

            (
                listing_status,
                moderation_status,
                moderation_result,
                reason
            ) = self._moderate_content(data)

            listing.title = data.title
            listing.description = data.description
            listing.category_id = category_id
            listing.price_cents = data.price_per_day
            listing.deposit_cents = data.deposit
            listing.tags = data.tags
            listing.features = data.features
            listing.images = data.images

            if listing.location is None:
                listing.location = ListingLocation(public_location=data.location)
            elif listing.location.public_location != data.location:
                listing.location.public_location = data.location
                listing.location.latitude = None
                listing.location.longitude = None

            listing.content_version += 1
            listing.status = listing_status
            listing.updated_at = datetime.now(timezone.utc)

            moderation_row = ListingModeration(
                listing_id=listing.id,
                content_version=listing.content_version,
                status=moderation_status,
                reason=reason,
                result=(
                    moderation_result.model_dump(mode="json")
                    if moderation_result is not None else None
                )
            )

            self.db.add(moderation_row)
            self.db.commit()

        except Exception:
            self.db.rollback()
            raise

        self.db.refresh(listing)
        return listing
    
    def get_listing_by_id(self, listing_id: int) -> Listing | None:
            stmt = (
                sa.select(Listing)
                .options(
                    joinedload(Listing.category),
                    joinedload(Listing.location),
                    joinedload(Listing.owner),
                )
                .where(Listing.id == listing_id, Listing.status == "active")
            )
            return self.db.scalar(stmt)
    
    def get_my_listings(self, owner_id: str) -> list[Listing]:

        rejection_reason = (
            sa.select(ListingModeration.reason)
            .where(
                Listing.status == "rejected",
                ListingModeration.listing_id == Listing.id,
                ListingModeration.content_version == Listing.content_version,
                ListingModeration.status == "rejected",
                ListingModeration.reviewed_by.is_not(None),
            )
            .order_by(ListingModeration.id.desc())
            .limit(1)
            .scalar_subquery()
        )

        stmt = (
            sa.select(Listing)
            .options(
                with_expression(Listing.rejection_reason, rejection_reason),
                joinedload(Listing.category),
                joinedload(Listing.location),
                joinedload(Listing.owner),
            )
            .where(Listing.owner_id == owner_id)
            .order_by(Listing.created_at.desc())
        )

        return list(self.db.scalars(stmt).unique())

    def get_pending_listings(self) -> list[Listing]:
        stmt = (
            sa.select(Listing)
            .options(
                joinedload(Listing.category),
                joinedload(Listing.location),
                joinedload(Listing.owner),
            )
            .where(Listing.status == "pending_review")
            .order_by(Listing.created_at.asc())
        )

        return list(self.db.scalars(stmt).unique())

    def review_listing(self, listing_id: int, admin_id: str, decision: AdminModerationRequest) -> Listing:
        try:
            stmt = (
                sa.select(Listing)
                .where(Listing.id == listing_id)
                .with_for_update()
            )

            listing = self.db.scalar(stmt)

            if listing is None:
                raise NotFoundError("Oglas", listing_id)

            if listing.content_version != decision.content_version:
                raise ConflictError("Listing content has changed")

            if listing.status != "pending_review":
                raise ConflictError("Listing is not pending review")

            reason = (decision.reason or "").strip()

            if decision.status == "rejected" and not reason:
                raise BusinessRuleError("Rejection reason is required")

            if decision.status == "approved":
                listing.status = "active"
            else:
                listing.status = "rejected"

            moderation_row = ListingModeration(
                listing_id=listing.id,
                content_version=listing.content_version,
                status=decision.status,
                reason=reason or "Approved by administrator",
                reviewed_by=admin_id,
                result=None
            )

            self.db.add(moderation_row)
            self.db.commit()

        except Exception:
            self.db.rollback()
            raise

        self.db.refresh(listing)
        return listing

    def get_ai_moderation(self, listing_id: int) -> ListingModeration:
        stmt = (
            sa.select(ListingModeration)
            .join(
                Listing,
                ListingModeration.listing_id == Listing.id
            )
            .where(
                Listing.id == listing_id,
                ListingModeration.content_version == Listing.content_version,
                ListingModeration.reviewed_by.is_(None)
            )
            .order_by(ListingModeration.id.desc())
            .limit(1)
        )

        moderation = self.db.scalar(stmt)

        if moderation is None:
            raise NotFoundError("AI moderacija", listing_id)

        return moderation

    def _moderate_content(self, listing: ListingCreate):
        listing_status = "pending_review"
        moderation_status = "review_required"
        moderation_result = None
        reason = "Moderation could not be completed"

        try:
            moderation_result = self.moderation_service.check_content(
                title=listing.title,
                description=listing.description or "",
                category=listing.category,
                images=listing.images
            )

            moderation_status = self.moderation_service.determine_status(moderation_result)

            reason = moderation_result.reason

            if moderation_status == "approved":
                listing_status = "active"

        except ModerationError as e:
            reason = str(e)

        return(
            listing_status,
            moderation_status,
            moderation_result,
            reason
        )