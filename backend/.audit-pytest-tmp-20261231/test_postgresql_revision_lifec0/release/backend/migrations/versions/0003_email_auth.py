"""Associate email addresses with accounts and support password recovery."""

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0003_email_auth"
down_revision = "0002_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing usernames, hashes, roles, IDs and sessions keep their values.
    with op.batch_alter_table("meadi_account") as table:
        table.add_column(sa.Column("email", sa.String(254), nullable=True))
        table.create_unique_constraint("uq_meadi_account_email", ["email"])
        table.alter_column("username", existing_type=sa.String(64), nullable=True)
    op.create_table(
        "password_reset",
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_delivery_at", sa.DateTime(timezone=True)),
        sa.Column("delivery_attempts", sa.Integer(), nullable=False),
        sa.Column("code_digest", sa.String(64)),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
    )
    op.create_index("ix_password_reset_next_delivery_at", "password_reset", ["next_delivery_at"])
    op.create_table(
        "reset_rate_limit",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("hits", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_reset_rate_limit_expires_at", "reset_rate_limit", ["expires_at"])


def downgrade() -> None:
    in_use = """
        EXISTS (SELECT 1 FROM meadi_account WHERE email IS NOT NULL OR username IS NULL)
        OR EXISTS (SELECT 1 FROM password_reset) OR EXISTS (SELECT 1 FROM reset_rate_limit)
    """
    if context.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE meadi_account, password_reset, reset_rate_limit IN ACCESS EXCLUSIVE MODE")
        op.execute(f"""DO $$ BEGIN IF {in_use} THEN
            RAISE EXCEPTION 'Rollback refused: email or recovery data exists';
        END IF; END $$""")
    elif op.get_bind().execute(sa.text(f"SELECT {in_use}")).scalar_one():
        raise CommandError("Rollback refused: email or recovery data exists")
    op.drop_table("reset_rate_limit")
    op.drop_table("password_reset")
    with op.batch_alter_table("meadi_account") as table:
        table.alter_column("username", existing_type=sa.String(64), nullable=False)
        table.drop_constraint("uq_meadi_account_email", type_="unique")
        table.drop_column("email")
