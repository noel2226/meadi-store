"""Mark migrated accounts whose original registration date is unavailable."""

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0008_customer_registration_dates"
down_revision = "0007_customer_management"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Profiles made by 0007 belong to accounts that predate this feature.
    # Their original registration date was never stored.
    op.add_column("customer", sa.Column("registration_date_known", sa.Boolean(),
                                         nullable=False, server_default=sa.false()))


def downgrade() -> None:
    if context.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE customer IN ACCESS EXCLUSIVE MODE")
        op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM customer) THEN
            RAISE EXCEPTION 'Rollback refused: customer registration data exists';
            END IF; END $$""")
    elif op.get_bind().execute(sa.text("SELECT 1 FROM customer LIMIT 1")).first():
        raise CommandError("Rollback refused: customer registration data exists")
    op.drop_column("customer", "registration_date_known")
