"""Customer profiles and addresses for existing and future customer accounts."""

from alembic import context, op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0007_customer_management"
down_revision = "0006_book_cover_bytes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("customer",
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("meadi_account.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("first_name", sa.String(100)), sa.Column("last_name", sa.String(100)),
        sa.Column("phone", sa.String(32)), sa.Column("status", sa.String(11), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('active', 'suspended', 'deactivated')", name="ck_customer_status"),
    )
    op.execute("""INSERT INTO customer (account_id, status, created_at, updated_at)
        SELECT id, CASE WHEN is_active THEN 'active' ELSE 'deactivated' END,
               CURRENT_TIMESTAMP, CURRENT_TIMESTAMP FROM meadi_account WHERE role = 'customer'""")
    op.create_table("customer_address",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customer.account_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("recipient_name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(32), nullable=False),
        sa.Column("country", sa.String(100), nullable=False),
        sa.Column("region", sa.String(100), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("district", sa.String(100)),
        sa.Column("street_address", sa.String(255), nullable=False),
        sa.Column("postal_code", sa.String(32)),
        sa.Column("address_type", sa.String(5), nullable=False),
        sa.Column("is_default_shipping", sa.Boolean(), nullable=False),
        sa.Column("is_default_billing", sa.Boolean(), nullable=False),
        sa.CheckConstraint("address_type IN ('home', 'work', 'other')", name="ck_customer_address_type"),
    )
    op.create_index("ix_customer_address_customer_id", "customer_address", ["customer_id"])
    op.create_index("ix_customer_address_shipping_default", "customer_address", ["customer_id"], unique=True,
                    postgresql_where=sa.text("is_default_shipping"), sqlite_where=sa.text("is_default_shipping"))
    op.create_index("ix_customer_address_billing_default", "customer_address", ["customer_id"], unique=True,
                    postgresql_where=sa.text("is_default_billing"), sqlite_where=sa.text("is_default_billing"))


def downgrade() -> None:
    if context.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE customer, customer_address IN ACCESS EXCLUSIVE MODE")
        op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM customer)
            OR EXISTS (SELECT 1 FROM customer_address) THEN
            RAISE EXCEPTION 'Rollback refused: customer data exists'; END IF; END $$""")
    elif op.get_bind().execute(sa.text("SELECT 1 FROM customer LIMIT 1")).first() or \
            op.get_bind().execute(sa.text("SELECT 1 FROM customer_address LIMIT 1")).first():
        raise CommandError("Rollback refused: customer data exists")
    op.drop_table("customer_address")
    op.drop_table("customer")
