"""Dodaje detalje rezervacije i cjenovne snimke zahtjevima za najam."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a81c5ef3d204"
down_revision: Union[str, Sequence[str], None] = "c695d782dbb4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("rental_request", sa.Column("message_to_owner", sa.Text(), nullable=True))
    op.add_column(
        "rental_request", sa.Column("accepted_terms_version", sa.String(length=50), nullable=True)
    )
    op.add_column(
        "rental_request", sa.Column("rental_amount_cents", sa.Integer(), nullable=True)
    )
    op.add_column(
        "rental_request", sa.Column("service_fee_cents", sa.Integer(), nullable=True)
    )
    op.add_column("rental_request", sa.Column("deposit_cents", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_rental_request_rental_amount",
        "rental_request",
        "rental_amount_cents IS NULL OR rental_amount_cents >= 0",
    )
    op.create_check_constraint(
        "ck_rental_request_service_fee",
        "rental_request",
        "service_fee_cents IS NULL OR service_fee_cents >= 0",
    )
    op.create_check_constraint(
        "ck_rental_request_deposit",
        "rental_request",
        "deposit_cents IS NULL OR deposit_cents >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_rental_request_deposit", "rental_request", type_="check")
    op.drop_constraint("ck_rental_request_service_fee", "rental_request", type_="check")
    op.drop_constraint("ck_rental_request_rental_amount", "rental_request", type_="check")
    op.drop_column("rental_request", "deposit_cents")
    op.drop_column("rental_request", "service_fee_cents")
    op.drop_column("rental_request", "rental_amount_cents")
    op.drop_column("rental_request", "accepted_terms_version")
    op.drop_column("rental_request", "message_to_owner")
