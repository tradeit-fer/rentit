from datetime import date, datetime, time, timedelta, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session, joinedload

from src.models.listings import Listing # oglas
from src.models.rentals import Rental   # potvrđeni ili aktivni najam
from src.models.rental_request import RentalRequest # zatjev za najam
from src.models.rental_terms import RentalTerms # financijski uvjeti najma

from src.schemas.rentals import (
    HandoverCreate, # podatci za preuzimanje/povrat predmeta
    RentalBookingCreate,    # ulazni podatci zahtjeva za najam
    RentalQuoteCreate,  # ulazni podatci za izračun cijene
    RentalQuoteResponse,    # oblik odgovora s izračunom
    RentalRequestListItem,
)

PLATFORM_FEE_RATE = 0.10
MAX_RENTAL_DURATION = timedelta(hours=24)


def list_rental_requests(db: Session, user_id: str, perspective: str) -> list[RentalRequestListItem]:
    """Return saved requests for the renter or the listing owner."""
    stmt = (
        sa.select(RentalRequest)
        .join(Listing, Listing.id == RentalRequest.listing_id)
        .options(
            joinedload(RentalRequest.listing).joinedload(Listing.owner),
            joinedload(RentalRequest.renter),
            joinedload(RentalRequest.rental),
        )
        .order_by(RentalRequest.id.desc())
    )
    stmt = stmt.where(Listing.owner_id == user_id if perspective == "owner" else RentalRequest.renter_id == user_id)
    items = []
    for request in db.scalars(stmt).all():
        listing = request.listing
        total = None
        if request.rental_amount_cents is not None and request.service_fee_cents is not None:
            total = request.rental_amount_cents + request.service_fee_cents
        items.append(RentalRequestListItem(
            id=request.id,
            rental_id=request.rental.id if request.rental else None,
            listing_id=listing.id,
            listing_title=listing.title,
            listing_image=next(iter(listing.images or []), None),
            owner_name=listing.owner.name,
            renter_name=request.renter.name,
            start_date=request.start_date.date(),
            end_date=request.end_date.date(),
            status=request.status,
            rental_status=request.rental.status if request.rental else None,
            total_cents=total,
        ))
    return items

# Statusi najmova koji blokiraju termin
BLOCKING_RENTAL_STATUSES = ("confirmed", "active")


def _as_utc_midnight(day: date | datetime) -> datetime:
    """Pretvara kalendarski datum najma u UTC granicu pohranjenu u bazi."""
    if isinstance(day, datetime):
        day = day.astimezone(timezone.utc).date()
    return datetime.combine(day, time.min, tzinfo=timezone.utc)


def _is_available(db: Session, listing_id: int, start_date, end_date) -> bool:
    """
    Termin je zauzet ako postoji najam (rentals) za isti oglas čiji se
    datumi (pohranjeni u rental_request) preklapaju s traženim rasponom.
    """
    stmt = (
        sa.select(Rental.id)
        .join(RentalRequest, RentalRequest.id == Rental.request_id)
        .where(
            Rental.listing_id == listing_id,
            Rental.status.in_(BLOCKING_RENTAL_STATUSES),
            RentalRequest.start_date < _as_utc_midnight(end_date),
            RentalRequest.end_date > _as_utc_midnight(start_date),
        )
        .limit(1)
    )
    return db.scalar(stmt) is None


def _compute_price(price_cents: int, days: int) -> tuple[int, int, int]:
    """Vraća međuzbroj najma, naknadu platforme i ukupni iznos, sve u centima."""
    rental_amount_cents = price_cents * days
    platform_fee_cents = int(rental_amount_cents * PLATFORM_FEE_RATE)
    return rental_amount_cents, platform_fee_cents, rental_amount_cents + platform_fee_cents


def _is_valid_duration(start_date: date | datetime, end_date: date | datetime) -> bool:
    duration = end_date - start_date
    return timedelta(0) < duration <= MAX_RENTAL_DURATION


def calculate_quote(db: Session, quote_data: RentalQuoteCreate) -> RentalQuoteResponse | None:
    """
    Provjerava dostupnost oglasa i računa cijenu (dnevna cijena * broj dana + provizija).
    Shema nema tablicu za privremene ponude pa se ništa ne sprema u bazu 
    izračun je bez stanja, a konačne cijene upisuju se u rental_terms pri prihvaćanju zahtjeva.
    """
    listing = db.get(Listing, quote_data.listing_id)
    if not listing or listing.status != "active":
        return None

    if not _is_valid_duration(quote_data.start_date, quote_data.end_date):
        return None

    days = (quote_data.end_date - quote_data.start_date).days

    if not _is_available(db, listing.id, quote_data.start_date, quote_data.end_date):
        return None

    rental_amount_cents, platform_fee_cents, total_cents = _compute_price(
        listing.price_cents, days
    )

    return RentalQuoteResponse(
        listing_id=listing.id,
        start_date=quote_data.start_date,
        end_date=quote_data.end_date,
        days=days,
        price_per_day_cents=listing.price_cents,
        rental_amount_cents=rental_amount_cents,
        service_fee_cents=platform_fee_cents,
        deposit_cents=listing.deposit_cents,
        total_cents=total_cents,
        total_with_deposit_cents=total_cents + listing.deposit_cents,
    )


def create_booking(
    db: Session, booking_data: RentalBookingCreate, renter_id: str
) -> RentalRequest | None:
    """
    Najmoprimac kreira zahtjev za najam (rental_request) sa statusom "pending".
    Stvarni najam (rentals + rental_terms) nastaje tek kad vlasnik prihvati zahtjev
    (vidi accept_request).
    Vraća None ako oglas ne postoji, najmoprimac je vlasnik, datumi nisu ispravni
    ili je termin već zauzet.
    """
    listing = db.get(Listing, booking_data.listing_id, with_for_update=True, populate_existing=True)
    if not listing or listing.status != "active" or listing.owner_id == renter_id:
        return None

    if not _is_valid_duration(booking_data.start_date, booking_data.end_date):
        return None

    if not _is_available(db, listing.id, booking_data.start_date, booking_data.end_date):
        return None

    rental_amount_cents, service_fee_cents, _ = _compute_price(
        listing.price_cents, (booking_data.end_date - booking_data.start_date).days
    )

    request_row = RentalRequest(
        listing_id=listing.id,
        renter_id=renter_id,
        start_date=_as_utc_midnight(booking_data.start_date),
        end_date=_as_utc_midnight(booking_data.end_date),
        status="pending",
        message_to_owner=booking_data.message_to_owner,
        accepted_terms_version=booking_data.accepted_terms_version,
        rental_amount_cents=rental_amount_cents,
        service_fee_cents=service_fee_cents,
        deposit_cents=listing.deposit_cents,
    )
    db.add(request_row)
    db.commit()
    db.refresh(request_row)

    return request_row


def accept_request(db: Session, request_id: int, owner_id: str) -> Rental | None:
    """
    Vlasnik oglasa prihvaća zahtjev: kreira se Rental (status "confirmed")
    i RentalTerms s fiksiranim iznosima. Vraća None ako zahtjev ne postoji,
    nije "pending", korisnik nije vlasnik ili je termin u međuvremenu zauzet.
    """
    request_row = db.get(RentalRequest, request_id)
    if not request_row or request_row.status != "pending":
        return None

    listing = db.get(Listing, request_row.listing_id)
    if not listing or listing.owner_id != owner_id:
        return None

    if not _is_valid_duration(request_row.start_date, request_row.end_date):
        return None

    if not _is_available(db, listing.id, request_row.start_date, request_row.end_date):
        return None

    days = (request_row.end_date - request_row.start_date).days
    if request_row.rental_amount_cents is None or request_row.service_fee_cents is None:
        # Stariji zahtjevi nemaju cjenovni snimak pa zadržavamo prijašnji izračun.
        rental_amount_cents, platform_fee_cents, total_cents = _compute_price(
            listing.price_cents, days
        )
    else:
        rental_amount_cents = request_row.rental_amount_cents
        platform_fee_cents = request_row.service_fee_cents
        total_cents = rental_amount_cents + platform_fee_cents

    rental_row = Rental(
        request_id=request_row.id,
        listing_id=listing.id,
        renter_id=request_row.renter_id,
        status="payment_pending",
    )
    db.add(rental_row)
    db.flush()  # dohvaća rental_row.id za rental_terms

    db.add(
        RentalTerms(
            rental_id=rental_row.id,
            rental_amount_cents=rental_amount_cents,
            platform_fee_cents=platform_fee_cents,
            total_amount_cents=total_cents,
        )
    )
    request_row.status = "payment_pending"
    db.commit()
    db.refresh(rental_row)

    return rental_row


def process_handover(
    db: Session, rental_id: int, handover_data: HandoverCreate, user_id: str
) -> bool:
    """
    Ažurira status najma pri primopredaji (pickup -> active, return -> completed)
    ako je korisnik sudionik najma (vlasnik oglasa ili najmoprimac).
    Shema nema tablicu rental_handover, pa se bilješke ne spremaju.
    Vraća True pri uspjehu, inače False.
    """
    rental = db.get(Rental, rental_id)
    if not rental:
        return False

    # rentals nema owner_id – vlasnik se dohvaća preko oglasa
    listing = db.get(Listing, rental.listing_id)
    if not listing:
        return False

    if user_id not in (listing.owner_id, rental.renter_id):
        return False

    if handover_data.stage == "pickup" and rental.status == "confirmed":
        rental.status = "active"
    elif handover_data.stage == "return" and rental.status == "active":
        rental.status = "completed"
    else:
        return False

    db.commit()
    return True
