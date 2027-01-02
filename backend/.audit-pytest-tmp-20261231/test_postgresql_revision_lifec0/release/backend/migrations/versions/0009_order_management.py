"""Historical orders, item snapshots, and inventory state."""

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0009_order_management"
down_revision = "0008_customer_registration_dates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("order_record",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_number", sa.String(32), nullable=False),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customer.account_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("payment_status", sa.String(20), nullable=False),
        sa.Column("fulfillment_status", sa.String(20), nullable=False),
        sa.Column("inventory_deducted", sa.Boolean(), nullable=False),
        sa.Column("subtotal", sa.Numeric(14, 2), nullable=False),
        sa.Column("shipping_fee", sa.Numeric(14, 2), nullable=False),
        sa.Column("discount_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("customer_name", sa.String(254), nullable=False),
        sa.Column("customer_email", sa.String(254), nullable=False),
        sa.Column("customer_phone", sa.String(32)),
        sa.Column("shipping_address", sa.JSON(), nullable=False),
        sa.Column("billing_address", sa.JSON(), nullable=False),
        sa.Column("customer_notes", sa.Text()),
        sa.Column("administrator_notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("order_number", name="uq_order_record_number"),
        sa.CheckConstraint("status IN ('pending','confirmed','processing','ready_for_shipment','shipped','delivered','cancelled')", name="ck_order_status"),
        sa.CheckConstraint("payment_status IN ('unpaid','pending','paid','failed','refunded','partially_refunded')", name="ck_order_payment_status"),
        sa.CheckConstraint("fulfillment_status IN ('pending','processing','ready_for_shipment','shipped','delivered','cancelled')", name="ck_order_fulfillment_status"),
        sa.CheckConstraint("currency IN ('UGX','USD')", name="ck_order_currency"),
        sa.CheckConstraint("subtotal >= 0 AND shipping_fee >= 0 AND discount_amount >= 0 AND total_amount >= 0 AND discount_amount <= subtotal + shipping_fee", name="ck_order_amounts"),
        sa.CheckConstraint("total_amount = subtotal + shipping_fee - discount_amount", name="ck_order_total"),
    )
    for column in ("customer_id", "status", "payment_status", "created_at"):
        op.create_index(f"ix_order_record_{column}", "order_record", [column])
    op.create_table("order_item",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("order_record.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("book_id", sa.Integer(), sa.ForeignKey("book.id", ondelete="SET NULL")),
        sa.Column("book_title", sa.String(255), nullable=False),
        sa.Column("book_title_ti", sa.String(255), nullable=False),
        sa.Column("author", sa.String(255), nullable=False),
        sa.Column("author_ti", sa.String(255), nullable=False),
        sa.Column("book_format", sa.String(8), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("line_subtotal", sa.Numeric(14, 2), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_order_item_quantity"),
        sa.CheckConstraint("unit_price >= 0 AND line_subtotal >= 0", name="ck_order_item_amounts"),
        sa.CheckConstraint("line_subtotal = unit_price * quantity", name="ck_order_item_total"),
        sa.CheckConstraint("currency IN ('UGX','USD')", name="ck_order_item_currency"),
        sa.CheckConstraint("book_format IN ('physical','ebook')", name="ck_order_item_format"),
    )
    op.create_index("ix_order_item_order_id", "order_item", ["order_id"])
    op.create_index("ix_order_item_book_id", "order_item", ["book_id"])


def downgrade() -> None:
    if context.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE order_record, order_item IN ACCESS EXCLUSIVE MODE")
        op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM order_record) OR EXISTS (SELECT 1 FROM order_item)
            THEN RAISE EXCEPTION 'Rollback refused: order history exists'; END IF; END $$""")
    elif op.get_bind().execute(sa.text("SELECT 1 FROM order_record LIMIT 1")).first():
        raise CommandError("Rollback refused: order history exists")
    op.drop_table("order_item")
    op.drop_table("order_record")
