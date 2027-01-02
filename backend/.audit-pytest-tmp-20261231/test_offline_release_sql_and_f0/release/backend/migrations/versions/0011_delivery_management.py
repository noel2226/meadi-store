"""Delivery providers, one delivery per order, and status history."""

import json

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0011_delivery_management"
down_revision = "0010_payment_management"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("delivery_provider",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("provider_type", sa.String(8), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("contact_phone", sa.String(32)),
        sa.Column("contact_email", sa.String(254)),
        sa.Column("website", sa.String(2048)),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("public_metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("code", name="uq_delivery_provider_code"),
        sa.CheckConstraint("provider_type IN ('local','internal','pickup','external')", name="ck_delivery_provider_type"),
        sa.CheckConstraint("display_order >= 0", name="ck_delivery_provider_order"),
    )
    op.create_table("delivery",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reference", sa.String(40), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("order_record.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("provider_id", sa.Integer(), sa.ForeignKey("delivery_provider.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("tracking_number", sa.String(120)),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("recipient_name", sa.String(200), nullable=False),
        sa.Column("recipient_phone", sa.String(32), nullable=False),
        sa.Column("address_snapshot", sa.JSON(), nullable=False),
        sa.Column("shipping_fee", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("estimated_delivery_date", sa.Date()),
        sa.Column("shipped_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("delivery_notes", sa.Text()),
        sa.Column("administrator_notes", sa.Text()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("reference", name="uq_delivery_reference"),
        sa.UniqueConstraint("order_id", name="uq_delivery_order"),
        sa.UniqueConstraint("provider_id", "tracking_number", name="uq_delivery_provider_tracking"),
        sa.CheckConstraint("status IN ('pending','preparing','ready_for_pickup','shipped','in_transit','out_for_delivery','delivered','failed','returned','cancelled')", name="ck_delivery_status"),
        sa.CheckConstraint("shipping_fee >= 0", name="ck_delivery_shipping_fee"),
        sa.CheckConstraint("currency IN ('UGX','USD')", name="ck_delivery_currency"),
        sa.CheckConstraint("delivered_at IS NULL OR shipped_at IS NOT NULL", name="ck_delivery_dates"),
    )
    for column in ("order_id", "provider_id", "status", "created_at"):
        op.create_index(f"ix_delivery_{column}", "delivery", [column])
    op.create_table("delivery_status_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("delivery_id", sa.Integer(), sa.ForeignKey("delivery.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("previous_status", sa.String(20)),
        sa.Column("new_status", sa.String(20), nullable=False),
        sa.Column("changed_by", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("new_status IN ('pending','preparing','ready_for_pickup','shipped','in_transit','out_for_delivery','delivered','failed','returned','cancelled')", name="ck_delivery_history_status"),
    )
    op.create_index("ix_delivery_status_history_delivery_id", "delivery_status_history", ["delivery_id"])
    op.create_index("ix_delivery_status_history_created_at", "delivery_status_history", ["created_at"])

    # A release may be retried; existing provider settings always win.
    op.execute("""INSERT INTO delivery_provider
        (code, name, provider_type, description, contact_phone, contact_email,
         website, is_enabled, display_order, public_metadata, created_at, updated_at) VALUES
        ('local_delivery', 'Local Delivery', 'local', NULL, NULL, NULL, NULL, true, 1, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
        ('meadi_delivery', 'Meadi Store Delivery', 'internal', NULL, NULL, NULL, NULL, true, 2, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
        ('customer_pickup', 'Customer Pickup', 'pickup', NULL, NULL, NULL, NULL, true, 3, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
        ('dhl', 'DHL', 'external', NULL, NULL, NULL, NULL, true, 4, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
        ('fedex', 'FedEx', 'external', NULL, NULL, NULL, NULL, true, 5, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        ON CONFLICT (code) DO NOTHING""")


def downgrade() -> None:
    if context.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE delivery_status_history, delivery, delivery_provider IN ACCESS EXCLUSIVE MODE")
    for table in ("delivery_status_history", "delivery"):
        if op.get_bind().execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first():
            raise CommandError("Rollback refused: delivery history contains data")
    expected = {
        "local_delivery": ("Local Delivery", "local", 1),
        "meadi_delivery": ("Meadi Store Delivery", "internal", 2),
        "customer_pickup": ("Customer Pickup", "pickup", 3),
        "dhl": ("DHL", "external", 4),
        "fedex": ("FedEx", "external", 5),
    }
    rows = op.get_bind().execute(sa.text("""SELECT code, name, provider_type, description,
        contact_phone, contact_email, website, is_enabled, display_order, public_metadata
        FROM delivery_provider""")).mappings().all()
    for row in rows:
        metadata = row["public_metadata"]
        if isinstance(metadata, str):
            metadata = json.loads(metadata)
        if (row["code"] not in expected or
                (row["name"], row["provider_type"], row["display_order"]) != expected[row["code"]] or
                any(row[key] is not None for key in ("description", "contact_phone", "contact_email", "website")) or
                not row["is_enabled"] or metadata != {}):
            raise CommandError("Rollback refused: delivery provider configuration has been changed")
    op.execute("DELETE FROM delivery_provider")
    op.drop_table("delivery_status_history")
    op.drop_table("delivery")
    op.drop_table("delivery_provider")
