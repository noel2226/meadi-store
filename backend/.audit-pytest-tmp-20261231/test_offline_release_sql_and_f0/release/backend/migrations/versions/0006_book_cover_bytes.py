"""Create PostgreSQL-backed storage for book covers without removing old files."""

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0006_book_cover_bytes"
down_revision = "0005_inventory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "book_cover",
        sa.Column("filename", sa.String(37), primary_key=True),
        sa.Column("book_id", sa.Integer(), sa.ForeignKey("book.id", ondelete="RESTRICT")),
        sa.Column("mime_type", sa.String(10), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("image_data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("book_id", name="uq_book_cover_book_id"),
    )


def downgrade() -> None:
    if context.is_offline_mode():
        raise CommandError("Book-cover storage cannot be downgraded offline without risking image loss.")
    if op.get_bind().execute(sa.text("SELECT 1 FROM book_cover LIMIT 1")).first():
        raise CommandError("Rollback refused: book cover images contain data")
    op.drop_table("book_cover")
