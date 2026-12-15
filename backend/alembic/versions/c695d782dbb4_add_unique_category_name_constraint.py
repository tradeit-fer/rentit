"""add unique category name constraint

Revision ID: c695d782dbb4
Revises: 879cad454a9f
Create Date: 2026-12-12 15:05:28.422851

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c695d782dbb4'
down_revision: Union[str, Sequence[str], None] = '879cad454a9f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_categories_name",
        "categories",
        ["name"]
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_categories_name",
        "categories",
        type_="unique"
    )
