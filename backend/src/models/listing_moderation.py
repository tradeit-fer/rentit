from datetime import datetime

from sqlalchemy import Integer, String, Text, ForeignKey, DateTime, JSON, func
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base


class ListingModeration(Base):
    __tablename__ = "listing_moderations"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True
    )

    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id"),
        nullable=False,
        index=True
    )

    content_version: Mapped[int] = mapped_column(
        Integer, nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(50), nullable=False
    )

    reason: Mapped[str] = mapped_column(
        Text, nullable=False
    )

    result: Mapped[dict | None] = mapped_column(
        JSON, nullable=True
    )

    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.current_timestamp()
    )

    reviewed_by: Mapped[str | None] = mapped_column(
        String(255),
        ForeignKey("users.id", name="fk_listing_moderations_reviewed_by"),
        nullable=True
    )