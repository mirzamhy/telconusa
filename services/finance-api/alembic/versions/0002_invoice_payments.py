"""Invoice subscription code and payment records

Revision ID: 0002_invoice_payments
Revises: 0001_initial_finance
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_invoice_payments"
down_revision = "0001_initial_finance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("invoices", sa.Column("subscription_code", sa.String(20), nullable=True))
    op.create_table(
        "payments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("payment_no", sa.String(24), nullable=False, unique=True),
        sa.Column("invoice_no", sa.String(24), sa.ForeignKey("invoices.invoice_no"), nullable=False),
        sa.Column("amount", sa.BigInteger, nullable=False),
        sa.Column("bank_reference", sa.String(80), nullable=False),
        sa.Column("paid_at", sa.DateTime, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("payments")
    op.drop_column("invoices", "subscription_code")
