"""Ticket workflow: type, assignment, materials, photos and site profile

Revision ID: 0002_ticket_workflow
Revises: 0001_initial_crm
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_ticket_workflow"
down_revision = "0001_initial_crm"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("ticket_type", sa.String(20), nullable=False, server_default="INSTALLATION"))
    op.add_column("tickets", sa.Column("stock_request_no", sa.String(24), nullable=True))
    op.add_column("tickets", sa.Column("purchase_request_no", sa.String(24), nullable=True))
    op.add_column("tickets", sa.Column("photo_count", sa.Integer, nullable=False, server_default="0"))
    op.add_column("tickets", sa.Column("materials_status", sa.String(24), nullable=False, server_default="NOT_REQUESTED"))
    op.add_column("tickets", sa.Column("assigned_at", sa.DateTime, nullable=True))
    op.add_column("tickets", sa.Column("assigned_by", sa.String(40), nullable=True))
    op.add_column("tickets", sa.Column("resolved_at", sa.DateTime, nullable=True))
    op.add_column("tickets", sa.Column("site_profile", sa.Text, nullable=True))
    op.add_column("tickets", sa.Column("resolution_notes", sa.Text, nullable=True))

    op.alter_column("technician_ratings", "work_order_id", existing_type=sa.String(36), nullable=True)
    op.add_column("technician_ratings", sa.Column("ticket_id", sa.String(36), nullable=True))
    op.create_unique_constraint("uq_technician_ratings_ticket_id", "technician_ratings", ["ticket_id"])


def downgrade() -> None:
    op.drop_constraint("uq_technician_ratings_ticket_id", "technician_ratings", type_="unique")
    op.drop_column("technician_ratings", "ticket_id")
    op.alter_column("technician_ratings", "work_order_id", existing_type=sa.String(36), nullable=False)

    op.drop_column("tickets", "resolution_notes")
    op.drop_column("tickets", "site_profile")
    op.drop_column("tickets", "resolved_at")
    op.drop_column("tickets", "assigned_by")
    op.drop_column("tickets", "assigned_at")
    op.drop_column("tickets", "materials_status")
    op.drop_column("tickets", "photo_count")
    op.drop_column("tickets", "purchase_request_no")
    op.drop_column("tickets", "stock_request_no")
    op.drop_column("tickets", "ticket_type")
