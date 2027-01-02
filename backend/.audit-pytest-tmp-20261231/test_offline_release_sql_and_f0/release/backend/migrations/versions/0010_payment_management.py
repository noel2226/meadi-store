"""Manual payment methods, attempts, refunds and status audit history."""

import json

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0010_payment_management"
down_revision = "0009_order_management"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("payment_method",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("method_type", sa.String(20), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("public_metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("code", name="uq_payment_method_code"),
        sa.CheckConstraint("method_type IN ('mobile_money','card','bank_transfer','cash_on_delivery')", name="ck_payment_method_type"),
        sa.CheckConstraint("display_order >= 0", name="ck_payment_method_display_order"),
    )
    op.create_table("payment",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reference", sa.String(40), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("order_record.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("method_id", sa.Integer(), sa.ForeignKey("payment_method.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("provider_transaction_reference", sa.String(120)),
        sa.Column("notes", sa.Text()),
        sa.Column("verification_notes", sa.Text()),
        sa.Column("recorded_by", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="RESTRICT")),
        sa.Column("verified_by", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="RESTRICT")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("reference", name="uq_payment_reference"),
        sa.UniqueConstraint("method_id", "provider_transaction_reference", name="uq_payment_method_transaction"),
        sa.CheckConstraint("amount > 0", name="ck_payment_amount_positive"),
        sa.CheckConstraint("currency IN ('UGX','USD')", name="ck_payment_currency"),
        sa.CheckConstraint("status IN ('pending','processing','paid','failed','cancelled','refunded','partially_refunded')", name="ck_payment_status"),
        sa.CheckConstraint("source IN ('manual','gateway')", name="ck_payment_source"),
    )
    for column in ("order_id", "method_id", "status", "created_at"):
        op.create_index(f"ix_payment_{column}", "payment", [column])
    op.create_table("payment_refund",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payment.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reference", sa.String(40), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("provider_refund_reference", sa.String(120)),
        sa.Column("verification_notes", sa.Text()),
        sa.Column("recorded_by", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("verified_by", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="RESTRICT")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("reference", name="uq_payment_refund_reference"),
        sa.CheckConstraint("amount > 0", name="ck_payment_refund_amount_positive"),
        sa.CheckConstraint("currency IN ('UGX','USD')", name="ck_payment_refund_currency"),
        sa.CheckConstraint("status IN ('pending','completed','failed','cancelled')", name="ck_payment_refund_status"),
    )
    for column in ("payment_id", "status", "created_at"):
        op.create_index(f"ix_payment_refund_{column}", "payment_refund", [column])
    op.create_table("payment_status_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payment.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("previous_status", sa.String(20)),
        sa.Column("new_status", sa.String(20), nullable=False),
        sa.Column("changed_by", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("new_status IN ('pending','processing','paid','failed','cancelled','refunded','partially_refunded')", name="ck_payment_history_new_status"),
    )
    op.create_index("ix_payment_status_history_payment_id", "payment_status_history", ["payment_id"])
    op.create_index("ix_payment_status_history_created_at", "payment_status_history", ["created_at"])

    # Literal JSON text keeps the migration executable in both online and
    # offline (--sql) modes; no credentials or runtime values are interpolated.
    op.execute("""INSERT INTO payment_method
        (code, name, provider, method_type, description, is_enabled,
         display_order, public_metadata, created_at, updated_at) VALUES
        ('mtn_mobile_money', 'MTN Mobile Money', 'mtn', 'mobile_money', NULL, true, 1, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
        ('airtel_money', 'Airtel Money', 'airtel', 'mobile_money', NULL, true, 2, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
        ('visa', 'Visa', 'unconfigured', 'card', NULL, true, 3, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
        ('mastercard', 'Mastercard', 'unconfigured', 'card', NULL, true, 4, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
        ('bank_transfer', 'Bank Transfer', 'manual', 'bank_transfer', NULL, true, 5, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
        ('cash_on_delivery', 'Cash on Delivery', 'manual', 'cash_on_delivery', NULL, true, 6, '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)""")


def downgrade() -> None:
    # Payment methods are seeded data and can later be edited. Refuse to erase
    # any history or configuration silently during a rollback.
    if context.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE payment_status_history, payment_refund, payment, payment_method IN ACCESS EXCLUSIVE MODE")
    for table in ("payment_status_history", "payment_refund", "payment"):
        if op.get_bind().execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first():
            raise CommandError("Rollback refused: payment history contains data")
    expected = {
        "mtn_mobile_money": ("MTN Mobile Money", "mtn", "mobile_money", 1),
        "airtel_money": ("Airtel Money", "airtel", "mobile_money", 2),
        "visa": ("Visa", "unconfigured", "card", 3),
        "mastercard": ("Mastercard", "unconfigured", "card", 4),
        "bank_transfer": ("Bank Transfer", "manual", "bank_transfer", 5),
        "cash_on_delivery": ("Cash on Delivery", "manual", "cash_on_delivery", 6),
    }
    rows = op.get_bind().execute(sa.text("""SELECT code, name, provider, method_type,
        description, is_enabled, display_order, public_metadata FROM payment_method""")).mappings().all()
    for row in rows:
        metadata = row["public_metadata"]
        if isinstance(metadata, str):
            metadata = json.loads(metadata)
        if (row["code"] not in expected or
                (row["name"], row["provider"], row["method_type"], row["display_order"]) != expected[row["code"]] or
                row["description"] is not None or not row["is_enabled"] or metadata != {}):
            raise CommandError("Rollback refused: payment method configuration has been changed")
    op.execute("DELETE FROM payment_method")
    for table in ("payment_status_history", "payment_refund", "payment", "payment_method"):
        op.drop_table(table)
