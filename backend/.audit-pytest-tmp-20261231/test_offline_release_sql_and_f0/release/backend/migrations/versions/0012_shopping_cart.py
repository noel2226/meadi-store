"""Persistent customer shopping carts."""
from alembic import op
import sqlalchemy as sa

revision = "0012_shopping_cart"
down_revision = "0011_delivery_management"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("shopping_cart",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customer.account_id", ondelete="CASCADE"), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="UGX"),
        sa.Column("last_merge_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("customer_id", name="uq_shopping_cart_customer"),
        sa.CheckConstraint("currency IN ('UGX','USD')", name="ck_shopping_cart_currency"))
    op.create_index("ix_shopping_cart_customer_id", "shopping_cart", ["customer_id"], unique=False)
    op.create_table("shopping_cart_item",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cart_id", sa.Integer(), sa.ForeignKey("shopping_cart.id", ondelete="CASCADE"), nullable=False),
        sa.Column("book_id", sa.Integer(), sa.ForeignKey("book.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("cart_id", "book_id", name="uq_shopping_cart_item_book"),
        sa.CheckConstraint("quantity > 0", name="ck_shopping_cart_item_quantity"))
    op.create_index("ix_shopping_cart_item_cart_id", "shopping_cart_item", ["cart_id"])
    op.create_index("ix_shopping_cart_item_book_id", "shopping_cart_item", ["book_id"])


def downgrade():
    op.drop_index("ix_shopping_cart_item_book_id", table_name="shopping_cart_item")
    op.drop_index("ix_shopping_cart_item_cart_id", table_name="shopping_cart_item")
    op.drop_table("shopping_cart_item")
    op.drop_index("ix_shopping_cart_customer_id", table_name="shopping_cart")
    op.drop_table("shopping_cart")
