"""Add email verification for customer registration."""

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0004_email_verification"
down_revision = "0003_email_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "meadi_account",
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # Attest the rows the code paths prove were operator-created: username
    # bearing accounts predate public registration, and admin rows can only
    # come from the operator CLI. Publicly registered customers stay
    # unverified until the owner of the mailbox confirms the address and
    # sets a password.
    op.execute(
        "UPDATE meadi_account SET email_verified = true "
        "WHERE email IS NOT NULL AND (username IS NOT NULL OR role = 'admin')"
    )
    op.create_table(
        "email_verification",
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_delivery_at", sa.DateTime(timezone=True)),
        sa.Column("delivery_attempts", sa.Integer(), nullable=False),
        sa.Column("code_digest", sa.String(64)),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
    )
    op.create_index("ix_email_verification_next_delivery_at", "email_verification", ["next_delivery_at"])


def downgrade() -> None:
    in_use = """
        EXISTS (SELECT 1 FROM email_verification)
        OR EXISTS (SELECT 1 FROM meadi_account WHERE email_verified)
    """
    if context.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE meadi_account, email_verification IN ACCESS EXCLUSIVE MODE")
        op.execute(f"""DO $$ BEGIN IF {in_use} THEN
            RAISE EXCEPTION 'Rollback refused: email verification data exists';
        END IF; END $$""")
    elif op.get_bind().execute(sa.text(f"SELECT {in_use}")).scalar_one():
        raise CommandError("Rollback refused: email verification data exists")
    op.drop_table("email_verification")
    op.drop_column("meadi_account", "email_verified")
