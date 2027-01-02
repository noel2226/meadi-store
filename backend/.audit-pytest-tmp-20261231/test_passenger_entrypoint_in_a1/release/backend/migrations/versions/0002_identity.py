"""Add login accounts and revocable access sessions."""

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0002_identity"
down_revision = "0001_book_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meadi_account",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(8), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("username", name="uq_meadi_account_username"),
        sa.CheckConstraint("role IN ('customer', 'admin')", name="ck_meadi_account_role"),
    )
    op.create_table(
        "access_session",
        sa.Column("token_digest", sa.String(64), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_access_session_account_id", "access_session", ["account_id"])


def downgrade() -> None:
    if context.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE meadi_account, access_session IN ACCESS EXCLUSIVE MODE")
        op.execute("""
            DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM meadi_account) OR EXISTS (SELECT 1 FROM access_session) THEN
                    RAISE EXCEPTION 'Rollback refused: identity tables contain data';
                END IF;
            END $$;
        """)
    elif op.get_bind().execute(sa.text(
        "SELECT 1 FROM meadi_account UNION ALL SELECT 1 FROM access_session LIMIT 1"
    )).first():
        raise CommandError("Rollback refused: identity tables contain data")
    op.drop_table("access_session")
    op.drop_table("meadi_account")
