"""KYC identity documents (BR-CUS-4..7)

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("kyc_id_type", sa.String(length=20), nullable=True))
    op.add_column("customers", sa.Column("kyc_id_last4", sa.String(length=4), nullable=True))
    op.add_column("customers", sa.Column("kyc_id_hash", sa.String(length=64), nullable=True))
    op.add_column("customers", sa.Column("kyc_submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("customers", sa.Column("kyc_rejection_reason", sa.String(length=300), nullable=True))
    op.create_unique_constraint("uq_customers_kyc_id_hash", "customers", ["kyc_id_hash"])


def downgrade() -> None:
    op.drop_constraint("uq_customers_kyc_id_hash", "customers", type_="unique")
    for col in ("kyc_rejection_reason", "kyc_submitted_at", "kyc_id_hash", "kyc_id_last4", "kyc_id_type"):
        op.drop_column("customers", col)
