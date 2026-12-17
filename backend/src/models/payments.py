from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base


class Payment(Base):
    """One provider payment intent, such as a deposit hold or rental charge."""

    __tablename__ = "payments"

    __table_args__ = (
        CheckConstraint("amount_cents >= 0", name="ck_payments_amount_nonnegative"),
        UniqueConstraint("provider", "provider_payment_id", name="uq_payment_provider_id"),
        Index("idx_payments_rental_id", "rental_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    rental_id: Mapped[int] = mapped_column(
        ForeignKey("rentals.id", ondelete="CASCADE"), nullable=False
    )
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    provider: Mapped[str] = mapped_column(String(30), nullable=False, default="stripe")
    provider_payment_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="created")
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="eur")
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    authorization_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    rental: Mapped["Rental"] = relationship(back_populates="payments")
    events: Mapped[list["PaymentEvent"]] = relationship(
        back_populates="payment", cascade="all, delete-orphan", order_by="PaymentEvent.id"
    )


class PaymentEvent(Base):
    """Append-only audit entry for a payment state or money movement decision."""

    __tablename__ = "payment_events"

    __table_args__ = (
        CheckConstraint("amount_cents IS NULL OR amount_cents >= 0", name="ck_payment_events_amount_nonnegative"),
        UniqueConstraint("provider", "provider_event_id", name="uq_payment_event_provider_id"),
        UniqueConstraint("idempotency_key", name="uq_payment_event_idempotency_key"),
        Index("idx_payment_events_payment_id", "payment_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    amount_cents: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(500))
    provider: Mapped[str] = mapped_column(String(30), nullable=False, default="stripe")
    provider_event_id: Mapped[str | None] = mapped_column(String(255))
    idempotency_key: Mapped[str | None] = mapped_column(String(255))
    details: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    payment: Mapped[Payment] = relationship(back_populates="events")


class PaymentCustomer(Base):
    """Stripe customer and reusable payment-method references for one user."""

    __tablename__ = "payment_customers"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(String(30), nullable=False, default="stripe")
    provider_customer_id: Mapped[str] = mapped_column(
        String(255), nullable=False, unique=True
    )
    default_payment_method_id: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PaymentWebhookEvent(Base):
    """Deduplication record for signed, processed Stripe webhook events."""

    __tablename__ = "payment_webhook_events"

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    provider_event_id: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
