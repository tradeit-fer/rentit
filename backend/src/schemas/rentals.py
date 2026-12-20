from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field, computed_field

# frontend šalje kada želi izračunati cijenu i provjeriti dostupnost na određene datume
class RentalQuoteCreate(BaseModel):
    listing_id: int = Field(..., example = 1)
    start_date: date = Field(..., example = "2026-11-07")    # ISO format datuma
    end_date: date = Field(..., example = "2026-11-10")

# backend vraća odgovor na izračun cijena
class RentalQuoteResponse(BaseModel):
    listing_id: int
    start_date: date
    end_date: date
    days: int
    price_per_day_cents: int
    rental_amount_cents: int
    service_fee_cents: int
    deposit_cents: int
    total_cents: int = Field(description="Iznos najma i naknada za uslugu; bez pologa.")
    total_with_deposit_cents: int
    currency: str = "EUR"

# frontend šalje kada korisnik potvrdi i zatraži rezervaciju
class RentalBookingCreate(BaseModel):
    listing_id: int = Field(..., example=1)
    start_date: date = Field(..., example="2026-11-07")
    end_date: date = Field(..., example="2026-11-10")
    message_to_owner: Optional[str] = Field(
        None, example="Pozdrav, treba mi kalkulator za ispit u ponedjeljak."
    )
    accepted_terms_version: str = Field(..., min_length=1, max_length=50, example="v1.0")


class RentalBookingResponse(BaseModel):
    id: int
    listing_id: int
    renter_id: str
    start_date: date
    end_date: date
    status: str
    message_to_owner: Optional[str] = None
    accepted_terms_version: Optional[str] = None
    rental_amount_cents: Optional[int] = None
    service_fee_cents: Optional[int] = None
    deposit_cents: Optional[int] = None
    currency: str = "EUR"

    model_config = {"from_attributes": True}

    @computed_field
    @property
    def total_cents(self) -> Optional[int]:
        if self.rental_amount_cents is None or self.service_fee_cents is None:
            return None
        return self.rental_amount_cents + self.service_fee_cents

    @computed_field
    @property
    def total_with_deposit_cents(self) -> Optional[int]:
        total = self.total_cents
        if total is None or self.deposit_cents is None:
            return None
        return total + self.deposit_cents


class RentalRequestListItem(BaseModel):
    id: int
    rental_id: int | None = None
    listing_id: int
    listing_title: str
    listing_image: str | None = None
    owner_name: str
    renter_name: str
    start_date: date
    end_date: date
    status: str
    rental_status: str | None = None
    total_cents: int | None = None


class RentalTermsResponse(BaseModel):
    rental_amount_cents: int
    platform_fee_cents: int
    total_amount_cents: int
    currency: str = "EUR"

    model_config = {"from_attributes": True}


class RentalAcceptanceResponse(BaseModel):
    id: int
    request_id: int
    listing_id: int
    renter_id: str
    status: str
    deposit_authorization_status: str
    authorization_expires_at: Optional[datetime] = None
    terms: RentalTermsResponse

    model_config = {"from_attributes": True}

# što frontend šalje prilikom primopredaje (preuzimanje ili vraćanje stvari)
class HandoverCreate(BaseModel):
    stage: str = Field(..., example = "pickup") # preuzimanje/povrat
    condition_checklist: List[str] = Field(
        default = [],
        example = ["Uređaj radi", "Svi kablovi prisutni", "Nema ogrebotina"]
    )
    photo_media_ids: List[str] = Field(         # ID-evi fotografija stvari
        default = [],
        example = ["media_id_789", "media_id_012"]
    )
