from pydantic import BaseModel, Field


class CardSetupRequest(BaseModel):
    listing_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class PaymentSetupResponse(BaseModel):
    session_id: str
    url: str


class PaymentMethodStatusResponse(BaseModel):
    has_saved_card: bool
