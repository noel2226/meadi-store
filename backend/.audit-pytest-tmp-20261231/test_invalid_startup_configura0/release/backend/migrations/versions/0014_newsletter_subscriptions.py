"""Add voluntary newsletter subscribers and preserved status history."""
from alembic import op
import sqlalchemy as sa

revision = "0014_newsletter_subscriptions"
down_revision = "0013_checkout_support"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "newsletter_subscriber",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("confirmation_token_hash", sa.String(length=64), nullable=True),
        sa.Column("confirmation_nonce", sa.String(length=64), nullable=True),
        sa.Column("confirmation_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unsubscribe_token_hash", sa.String(length=64), nullable=True),
        sa.Column("unsubscribe_nonce", sa.String(length=64), nullable=True),
        sa.Column("unsubscribed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmation_delivery_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmation_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivery_attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('pending','subscribed','unsubscribed')", name="ck_newsletter_subscriber_status"),
        sa.CheckConstraint("delivery_attempts >= 0", name="ck_newsletter_delivery_attempts"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_newsletter_subscriber_email"),
        sa.UniqueConstraint("confirmation_token_hash", name="uq_newsletter_confirmation_hash"),
        sa.UniqueConstraint("unsubscribe_token_hash", name="uq_newsletter_unsubscribe_hash"),
    )
    op.create_index("ix_newsletter_subscriber_status", "newsletter_subscriber", ["status"])
    op.create_index("ix_newsletter_subscriber_created_at", "newsletter_subscriber", ["created_at"])
    op.create_index("ix_newsletter_subscriber_confirmation_delivery_due_at", "newsletter_subscriber", ["confirmation_delivery_due_at"])
    op.create_index("ix_newsletter_subscriber_status_created", "newsletter_subscriber", ["status", "created_at"])
    op.create_table(
        "newsletter_subscription_event",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("subscriber_id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("event_type IN ('pending','subscribed','unsubscribed')", name="ck_newsletter_event_type"),
        sa.ForeignKeyConstraint(["subscriber_id"], ["newsletter_subscriber.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_newsletter_subscription_event_subscriber_id", "newsletter_subscription_event", ["subscriber_id"])
    op.create_index("ix_newsletter_subscription_event_created_at", "newsletter_subscription_event", ["created_at"])
    op.create_index("ix_newsletter_event_subscriber_created", "newsletter_subscription_event", ["subscriber_id", "created_at"])


def downgrade():
    op.drop_index("ix_newsletter_event_subscriber_created", table_name="newsletter_subscription_event")
    op.drop_index("ix_newsletter_subscription_event_created_at", table_name="newsletter_subscription_event")
    op.drop_index("ix_newsletter_subscription_event_subscriber_id", table_name="newsletter_subscription_event")
    op.drop_table("newsletter_subscription_event")
    op.drop_index("ix_newsletter_subscriber_status_created", table_name="newsletter_subscriber")
    op.drop_index("ix_newsletter_subscriber_confirmation_delivery_due_at", table_name="newsletter_subscriber")
    op.drop_index("ix_newsletter_subscriber_created_at", table_name="newsletter_subscriber")
    op.drop_index("ix_newsletter_subscriber_status", table_name="newsletter_subscriber")
    op.drop_table("newsletter_subscriber")
