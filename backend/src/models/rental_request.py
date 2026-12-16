from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from listings import Listing
from users import User
from rentals import Rental

from src.database import Base


class RentalRequest(Base):
    __tablename__ = "rental_request"

    __table_args__ = (
        CheckConstraint(
            "end_date > start_date",
            name="ck_rental_request_dates",
        ),
        CheckConstraint(
            "rental_amount_cents IS NULL OR rental_amount_cents >= 0",
            name="ck_rental_request_rental_amount",
        ),
        CheckConstraint(
            "service_fee_cents IS NULL OR service_fee_cents >= 0",
            name="ck_rental_request_service_fee",
        ),
        CheckConstraint(
            "deposit_cents IS NULL OR deposit_cents >= 0",
            name="ck_rental_request_deposit",
        ),
        Index("idx_rental_request_listing_id", "listing_id"),
        Index("idx_rental_request_renter_id", "renter_id"),
    )

    id: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True
    )

    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id"), nullable=False
    )

    renter_id: Mapped[str] = mapped_column(
        ForeignKey("users.id"), nullable=False
    )

    start_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    end_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default="pending"
    )

    message_to_owner: Mapped[str | None] = mapped_column(Text)
    accepted_terms_version: Mapped[str | None] = mapped_column(String(50))

    # Cijene se snimaju pri slanju zahtjeva. Polja dopuštaju NULL za starije zahtjeve.
    rental_amount_cents: Mapped[int | None] = mapped_column(Integer)
    service_fee_cents: Mapped[int | None] = mapped_column(Integer)
    deposit_cents: Mapped[int | None] = mapped_column(Integer)

    listing: Mapped[Listing] = relationship()
    renter: Mapped[User] = relationship()

    rental: Mapped[Rental | None] = relationship(
        back_populates="request",
        uselist=False,
    )
