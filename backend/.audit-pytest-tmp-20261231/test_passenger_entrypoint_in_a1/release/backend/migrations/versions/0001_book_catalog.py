"""Create the bilingual book catalog."""

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0001_book_catalog"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not context.is_offline_mode() and sa.inspect(op.get_bind()).has_table("book"):
        raise CommandError("The book table already exists without this baseline. Review its schema before adopting it.")
    op.create_table(
        "book",
        sa.Column("slug", sa.String(191), nullable=False),
        sa.Column("title_en", sa.String(255), nullable=False),
        sa.Column("title_ti", sa.String(255), nullable=False),
        sa.Column("author_en", sa.String(255), nullable=False),
        sa.Column("author_ti", sa.String(255), nullable=False),
        sa.Column("description_en", sa.Text(), nullable=False),
        sa.Column("description_ti", sa.Text(), nullable=False),
        sa.Column("book_format", sa.Enum("physical", "ebook", name="book_format", native_enum=False,
                                         create_constraint=True), nullable=False),
        sa.Column("pages", sa.Integer()),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("price_ugx", sa.Numeric(12, 2), nullable=False),
        sa.Column("price_usd", sa.Numeric(12, 2), nullable=False),
        sa.Column("stock_quantity", sa.Integer(), nullable=False),
        sa.Column("cover_image_url", sa.String(2048)),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("slug", name="uq_book_slug"),
    )


def downgrade() -> None:
    # A rollback may remove an empty catalog, but must never destroy saved books.
    if context.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE book IN ACCESS EXCLUSIVE MODE")
        op.execute("""
            DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM book) THEN
                    RAISE EXCEPTION 'Rollback refused: the book table contains data';
                END IF;
            END $$;
        """)
    elif op.get_bind().execute(sa.text("SELECT 1 FROM book LIMIT 1")).first():
        raise CommandError("Rollback refused: the book table contains data")
    op.drop_table("book")
