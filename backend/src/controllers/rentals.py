from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from src.dependencies import get_db
from src.models.users import User
from src.schemas.error import ErrorResponse
from src.schemas.rentals import (
    HandoverCreate,
    RentalAcceptanceResponse,
    RentalBookingCreate,
    RentalBookingResponse,
    RentalRequestListItem,
    RentalQuoteCreate,
    RentalQuoteResponse,
)

from src.services import rental_service
from src.services import payment_service
from src.services.session_service import get_current_user, verify_csrf

# ruter za rezervacije i najam
router = APIRouter(prefix = "/api/v2/rentals", tags = ["Rentals"])


@router.get("/requests", response_model=list[RentalRequestListItem])
def get_rental_requests(
    perspective: Literal["renter", "owner"] = "renter",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return rental_service.list_rental_requests(db, current_user.id, perspective)

# POST /api/v2/rentals/quote - izračun cijene najma
@router.post(
    "/quote",
    response_model = RentalQuoteResponse,
    status_code = status.HTTP_200_OK,
    responses = {400: {"model": ErrorResponse}}
)
def create_rental_quote(
    payload: RentalQuoteCreate,
    db: Session = Depends(get_db),
):
    quote = rental_service.calculate_quote(db = db, quote_data = payload)
    if not quote:
        raise HTTPException(
            status_code = status.HTTP_400_BAD_REQUEST,
            detail = {
                "code": "DATES_UNAVAILABLE",
                "message": "Oglas nije dostupan za odabrani vremenski period"
            },
        )
    return quote

# POST /api/v2/rentals - potvrda i kreiranje rezervacije
@router.post(
    "",
    response_model=RentalBookingResponse,
    status_code = status.HTTP_201_CREATED,
    responses = {
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
def create_booking(
    payload: RentalBookingCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    booking = rental_service.create_booking(
        db = db, booking_data = payload, renter_id = current_user.id
    )
    if not booking:
        raise HTTPException(
            status_code = status.HTTP_400_BAD_REQUEST,
            detail = {
                "code": "INVALID_BOOKING_REQUEST",
                "message": "Oglas, datumi ili dostupnost ne dopuštaju ovu rezervaciju."
            },
        )
    return booking


@router.post(
    "/requests/{request_id}/accept",
    response_model=RentalAcceptanceResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
def accept_rental_request(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    """Vlasnik prihvaća zahtjev na čekanju i prima potvrđeni najam."""
    rental = rental_service.accept_request(
        db=db, request_id=request_id, owner_id=current_user.id
    )
    if rental is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "REQUEST_NOT_FOUND_OR_NOT_ACCEPTABLE",
                "message": "Zahtjev nije pronađen, više nije dostupan ili niste vlasnik oglasa.",
            },
        )
    payment_result = payment_service.authorize_rental_deposit(
        db=db, rental=rental, actor_id=current_user.id
    )
    return {
        "id": rental.id,
        "request_id": rental.request_id,
        "listing_id": rental.listing_id,
        "renter_id": rental.renter_id,
        "status": rental.status,
        "deposit_authorization_status": payment_result["status"],
        "authorization_expires_at": payment_result["authorization_expires_at"],
        "terms": rental.terms,
    }

# POST /api/v2/rentals/{rental_id}/handover - primopredaja
@router.post(
    "/{rental_id}/handover",
    status_code = status.HTTP_200_OK,
    responses = {
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},   
    },
)
def record_handover(
    rental_id: int,
    payload: HandoverCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    success = rental_service.process_handover(
        db = db, rental_id = rental_id, handover_data = payload, user_id = current_user.id
    )
    if not success:
        raise HTTPException(
            status_code = status.HTTP_404_NOT_FOUND,
            detail={
                "code": "RENTAL_NOT_FOUND",
                "message": "Rezervacija nije pronađena ili niste sudionik u njoj.",
            },
        )
    return {"status": "success", "message": f"Handover '{payload.stage}' uspješno zabilježen."}
