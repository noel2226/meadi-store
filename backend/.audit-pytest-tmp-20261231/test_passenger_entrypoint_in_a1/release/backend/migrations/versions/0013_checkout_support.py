"""Configured delivery pricing and customer checkout snapshots/idempotency."""
from alembic import op
import sqlalchemy as sa

revision = "0013_checkout_support"
down_revision = "0012_shopping_cart"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("delivery_provider", sa.Column("shipping_fee_ugx", sa.Numeric(14, 2), nullable=True))
    op.add_column("delivery_provider", sa.Column("shipping_fee_usd", sa.Numeric(14, 2), nullable=True))
    with op.batch_alter_table("delivery_provider") as batch:
        batch.create_check_constraint(
            "ck_delivery_provider_fees",
            "(shipping_fee_ugx IS NULL OR shipping_fee_ugx >= 0) AND (shipping_fee_usd IS NULL OR shipping_fee_usd >= 0)",
        )
    op.add_column("order_record", sa.Column("checkout_key", sa.String(64), nullable=True))
    with op.batch_alter_table("order_record") as batch:
        batch.create_unique_constraint("uq_order_customer_checkout_key", ["customer_id", "checkout_key"])
    op.add_column("order_item", sa.Column("book_cover_image_url", sa.String(2048), nullable=True))


def downgrade():
    op.drop_column("order_item", "book_cover_image_url")
    with op.batch_alter_table("order_record") as batch:
        batch.drop_constraint("uq_order_customer_checkout_key", type_="unique")
    op.drop_column("order_record", "checkout_key")
    with op.batch_alter_table("delivery_provider") as batch:
        batch.drop_constraint("ck_delivery_provider_fees", type_="check")
    op.drop_column("delivery_provider", "shipping_fee_usd")
    op.drop_column("delivery_provider", "shipping_fee_ugx")
