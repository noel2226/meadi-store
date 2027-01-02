"""Track stock changes without losing existing book quantities."""

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0005_inventory"
down_revision = "0004_email_verification"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "book",
        sa.Column("low_stock_threshold", sa.Integer(), nullable=False, server_default="5"),
    )
    if context.get_context().dialect.name == "postgresql":
        op.create_check_constraint("ck_book_stock_nonnegative", "book", "stock_quantity >= 0")
        op.create_check_constraint("ck_book_threshold_nonnegative", "book", "low_stock_threshold >= 0")

    op.create_table(
        "stock_movement",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("book_id", sa.Integer(), sa.ForeignKey("book.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("admin_id", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="RESTRICT")),
        sa.Column("previous_quantity", sa.Integer(), nullable=False),
        sa.Column("change_quantity", sa.Integer(), nullable=False),
        sa.Column("new_quantity", sa.Integer(), nullable=False),
        sa.Column("movement_type", sa.String(8), nullable=False),
        sa.Column("reason", sa.String(100), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("previous_quantity >= 0", name="ck_stock_movement_previous_nonnegative"),
        sa.CheckConstraint("new_quantity >= 0", name="ck_stock_movement_new_nonnegative"),
        sa.CheckConstraint(
            "new_quantity = previous_quantity + change_quantity", name="ck_stock_movement_quantity_balance"
        ),
        sa.CheckConstraint(
            "movement_type IN ('initial', 'increase', 'decrease', 'set')", name="ck_stock_movement_type"
        ),
    )
    op.create_index("ix_stock_movement_book_id", "stock_movement", ["book_id"])
    op.create_index("ix_stock_movement_admin_id", "stock_movement", ["admin_id"])

    # Existing catalogs retain their quantities and get a clearly attributed
    # baseline. The administrator is unknown for rows created before this ledger.
    op.execute("""
        INSERT INTO stock_movement
            (book_id, admin_id, previous_quantity, change_quantity, new_quantity,
             movement_type, reason, created_at)
        SELECT id, NULL, 0, stock_quantity, stock_quantity,
               'initial', 'Inventory baseline', CURRENT_TIMESTAMP
        FROM book
    """)


def downgrade() -> None:
    if context.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE book, stock_movement IN ACCESS EXCLUSIVE MODE")
        op.execute("""
            DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM stock_movement) THEN
                    RAISE EXCEPTION 'Rollback refused: inventory history contains data';
                END IF;
            END $$;
        """)
    elif op.get_bind().execute(sa.text("SELECT 1 FROM stock_movement LIMIT 1")).first():
        raise CommandError("Rollback refused: inventory history contains data")

    op.drop_table("stock_movement")
    if context.get_context().dialect.name == "postgresql":
        op.drop_constraint("ck_book_stock_nonnegative", "book", type_="check")
        op.drop_constraint("ck_book_threshold_nonnegative", "book", type_="check")
    op.drop_column("book", "low_stock_threshold")
