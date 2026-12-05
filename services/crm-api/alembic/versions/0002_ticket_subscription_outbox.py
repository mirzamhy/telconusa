"""Merge WorkOrder into Ticket, add Subscription recipient + SiteProfile, and adopt shared outbox/id_counters.

Revision ID: 0002_ticket_subscription_outbox
Revises: 0001_initial_crm
Create Date: 2026-12-04
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_ticket_subscription_outbox"
down_revision = "0001_initial_crm"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "id_counters" not in tables:
        op.create_table(
            "id_counters",
            sa.Column("key", sa.String(64), primary_key=True),
            sa.Column("value", sa.BigInteger, nullable=False, server_default="0"),
        )

    if "outbox_events" in tables:
        outbox_cols = {c["name"] for c in insp.get_columns("outbox_events")}
        if "event_id" not in outbox_cols:
            op.drop_table("outbox_events")
            tables.remove("outbox_events")
    if "outbox_events" not in tables:
        op.create_table(
            "outbox_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("event_id", sa.String(40), nullable=False, unique=True),
            sa.Column("event_type", sa.String(60), nullable=False),
            sa.Column("correlation_id", sa.String(40), nullable=False),
            sa.Column("source", sa.String(20), nullable=False),
            sa.Column("payload_json", sa.Text, nullable=False),
            sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
            sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
            sa.Column("next_attempt_at", sa.DateTime, nullable=False),
            sa.Column("last_error", sa.Text, nullable=True),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        )

    if "dead_letter_events" not in tables:
        op.create_table(
            "dead_letter_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("event_id", sa.String(40), nullable=False),
            sa.Column("event_type", sa.String(60), nullable=False),
            sa.Column("correlation_id", sa.String(40), nullable=False),
            sa.Column("source", sa.String(20), nullable=False),
            sa.Column("payload_json", sa.Text, nullable=False),
            sa.Column("attempts", sa.Integer, nullable=False),
            sa.Column("last_error", sa.Text, nullable=True),
            sa.Column("dead_at", sa.DateTime, nullable=False),
        )

    sub_cols = {c["name"] for c in insp.get_columns("subscriptions")}
    if "recipient_name" not in sub_cols:
        op.add_column("subscriptions", sa.Column("recipient_name", sa.String(120), nullable=False, server_default=""))
    if "recipient_whatsapp" not in sub_cols:
        op.add_column("subscriptions", sa.Column("recipient_whatsapp", sa.String(20), nullable=False, server_default=""))
    if "recipient_email" not in sub_cols:
        op.add_column("subscriptions", sa.Column("recipient_email", sa.String(120), nullable=True))

    if "site_profiles" not in tables:
        op.create_table(
            "site_profiles",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("subscription_id", sa.String(36), sa.ForeignKey("subscriptions.id"), nullable=False, unique=True),
            sa.Column("install_address_id", sa.String(36), sa.ForeignKey("customer_install_addresses.id"), nullable=True),
            sa.Column("latitude", sa.Numeric(10, 7), nullable=False),
            sa.Column("longitude", sa.Numeric(10, 7), nullable=False),
            sa.Column("ont_serial_number", sa.String(40), nullable=False),
            sa.Column("signal_dbm", sa.Numeric(5, 2), nullable=False),
            sa.Column("speedtest_mbps", sa.Numeric(6, 2), nullable=False),
            sa.Column("site_condition_notes", sa.Text, nullable=False),
            sa.Column("recorded_by", sa.String(20), nullable=False),
            sa.Column("recorded_at", sa.String(40), nullable=False),
        )

    if "technician_ratings" in tables:
        op.drop_table("technician_ratings")
    if "work_orders" in tables:
        op.drop_table("work_orders")
    if "tickets" in tables:
        op.drop_table("tickets")

    op.create_table(
        "tickets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ticket_code", sa.String(20), nullable=False, unique=True),
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("subscription_id", sa.String(36), sa.ForeignKey("subscriptions.id"), nullable=True),
        sa.Column("order_id", sa.String(36), sa.ForeignKey("orders.id"), nullable=True),
        sa.Column("install_address_id", sa.String(36), sa.ForeignKey("customer_install_addresses.id"), nullable=True),
        sa.Column("type", sa.String(20), nullable=False, server_default="COMPLAINT"),
        sa.Column("priority", sa.String(4), nullable=False, server_default="P3"),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="OPEN"),
        sa.Column("technician_employee_id", sa.String(20), nullable=True),
        sa.Column("materials_status", sa.String(24), nullable=False, server_default="NOT_REQUESTED"),
        sa.Column("stock_request_no", sa.String(32), nullable=True),
        sa.Column("required_items_json", sa.Text, nullable=False),
        sa.Column("issued_items_json", sa.Text, nullable=False),
        sa.Column("items_reported", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("photos_json", sa.Text, nullable=False),
        sa.Column("resolution_notes", sa.Text, nullable=True),
        sa.Column("assigned_by", sa.String(20), nullable=True),
        sa.Column("assigned_at", sa.DateTime, nullable=True),
        sa.Column("resolved_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_table(
        "technician_ratings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("tickets.id"), nullable=False, unique=True),
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("technician_employee_id", sa.String(20), nullable=False),
        sa.Column("rating_score", sa.Integer, nullable=False),
        sa.Column("rating_comment", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("technician_ratings")
    op.drop_table("tickets")
    op.drop_table("site_profiles")
    op.drop_column("subscriptions", "recipient_email")
    op.drop_column("subscriptions", "recipient_whatsapp")
    op.drop_column("subscriptions", "recipient_name")
    op.drop_table("dead_letter_events")
    op.drop_table("id_counters")
