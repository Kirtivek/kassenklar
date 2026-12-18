"""Retire pre-verification passwords. Old attempts must restart."""

import sqlalchemy as sa
from alembic import op
from alembic.util import CommandError

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    # A legacy attempt cannot authorize password setup. Invalidate its OTP too.
    op.execute("""
        UPDATE email_challenges SET invalidated_at = CURRENT_TIMESTAMP
        WHERE purpose = 'registration' AND consumed_at IS NULL AND invalidated_at IS NULL
    """)
    op.execute("DELETE FROM pending_registrations")
    with op.batch_alter_table("pending_registrations", recreate="always") as batch:
        batch.drop_constraint("ck_registration_hash", type_="check")
        batch.drop_column("candidate_hash")
        batch.add_column(sa.Column("authorization_digest", sa.LargeBinary(32)))
        batch.create_unique_constraint("uq_registration_digest", ["authorization_digest"])
        batch.create_check_constraint(
            "ck_registration_digest",
            "authorization_digest IS NULL OR "
            "(typeof(authorization_digest) = 'blob' AND length(authorization_digest) = 32)",
        )


def downgrade():
    if op.get_bind().exec_driver_sql("SELECT 1 FROM pending_registrations LIMIT 1").first():
        raise CommandError("Rollback would discard pending registrations")
    with op.batch_alter_table("pending_registrations", recreate="always") as batch:
        batch.drop_constraint("ck_registration_digest", type_="check")
        batch.drop_constraint("uq_registration_digest", type_="unique")
        batch.drop_column("authorization_digest")
        batch.add_column(sa.Column("candidate_hash", sa.Text(), nullable=False))
        batch.create_check_constraint(
            "ck_registration_hash", "candidate_hash GLOB '$argon2id$v=19$m=*,t=*,p=*$?*$?*'"
        )
