"""Stage candidate password hashes separately and persist registration limits."""

import sqlalchemy as sa
from alembic import op
from alembic.util import CommandError

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pending_registrations",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("registration_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("candidate_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("candidate_hash GLOB '$argon2id$v=19$m=*,t=*,p=*$?*$?*'",
                           name="ck_registration_hash"),
        sa.CheckConstraint("expires_at > created_at", name="ck_registration_expiration"),
    )
    op.create_index("ix_pending_registrations_expires_at", "pending_registrations", ["expires_at"])
    op.create_table(
        "registration_rate_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bucket", sa.LargeBinary(32), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("typeof(bucket) = 'blob' AND length(bucket) = 32",
                           name="ck_registration_bucket"),
    )
    op.create_index("ix_registration_bucket_time", "registration_rate_events", ["bucket", "created_at"])
    op.create_index("ix_registration_event_time", "registration_rate_events", ["created_at"])


def downgrade():
    if op.get_bind().exec_driver_sql("SELECT 1 FROM pending_registrations LIMIT 1").first():
        raise CommandError("Rollback would discard pending registrations")
    op.drop_table("registration_rate_events")
    op.drop_table("pending_registrations")
