"""Account architecture

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14 20:16:41.402386

"""
from typing import Sequence, Union

from alembic import op
from alembic.util import CommandError
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('users',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('email', sa.String(length=254, collation='NOCASE'), nullable=False),
        sa.Column('email_normalized', sa.String(length=254, collation='NOCASE'), nullable=False),
        sa.Column('status', sa.String(length=16), server_default='pending', nullable=False),
        sa.Column('email_verified_at', sa.DateTime(), nullable=True),
        sa.Column('password_hash', sa.Text(), nullable=True),
        sa.Column('password_changed_at', sa.DateTime(), nullable=True),
        sa.Column('last_login_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("password_hash IS NULL OR (email_verified_at IS NOT NULL AND password_hash GLOB '$argon2id$v=19$m=*,t=*,p=*$?*$?*')", name='ck_user_verified_hash'),
        sa.CheckConstraint("status != 'active' OR (email_verified_at IS NOT NULL AND password_hash IS NOT NULL)", name='ck_user_activation'),
        sa.CheckConstraint("status IN ('pending', 'active', 'disabled')", name='ck_user_status'),
        sa.CheckConstraint('length(trim(email)) BETWEEN 1 AND 254 AND length(trim(email_normalized)) BETWEEN 1 AND 254', name='ck_user_email_length'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email'),
        sa.UniqueConstraint('email_normalized')
    )
    op.create_table('email_challenges',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('purpose', sa.String(length=24), nullable=False),
        sa.Column('target_email_normalized', sa.String(length=254), nullable=False),
        sa.Column('code_digest', sa.LargeBinary(length=32), nullable=False),
        sa.Column('last_sent_at', sa.DateTime(), nullable=False),
        sa.Column('resend_available_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('attempt_count', sa.Integer(), server_default='0', nullable=False),
        sa.Column('consumed_at', sa.DateTime(), nullable=True),
        sa.Column('invalidated_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("purpose IN ('registration', 'password_reset', 'email_change')", name='ck_challenge_purpose'),
        sa.CheckConstraint("typeof(code_digest) = 'blob' AND length(code_digest) = 32", name='ck_challenge_digest'),
        sa.CheckConstraint('attempt_count BETWEEN 0 AND 5', name='ck_challenge_attempts'),
        sa.CheckConstraint('consumed_at IS NULL OR (invalidated_at IS NULL AND consumed_at >= last_sent_at AND consumed_at < expires_at AND attempt_count < 5)', name='ck_challenge_consumption'),
        sa.CheckConstraint('expires_at > last_sent_at AND unixepoch(expires_at) - unixepoch(last_sent_at) <= 300', name='ck_challenge_expiration'),
        sa.CheckConstraint('unixepoch(resend_available_at) - unixepoch(last_sent_at) >= 60', name='ck_challenge_cooldown'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'user_id', 'purpose', 'consumed_at', name='uq_challenge_binding')
    )
    op.create_index('ix_challenge_user_purpose', 'email_challenges', ['user_id', 'purpose'], unique=False)
    op.create_index(op.f('ix_email_challenges_expires_at'), 'email_challenges', ['expires_at'], unique=False)
    op.create_index('uq_open_challenge', 'email_challenges', ['user_id', 'purpose'], unique=True, sqlite_where=sa.text('consumed_at IS NULL AND invalidated_at IS NULL'))
    op.create_table('sessions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('token_digest', sa.LargeBinary(length=32), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('idle_expires_at', sa.DateTime(), nullable=False),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.Column('user_agent', sa.String(length=512), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("typeof(token_digest) = 'blob' AND length(token_digest) = 32", name='ck_session_digest'),
        sa.CheckConstraint('expires_at > created_at AND idle_expires_at > created_at AND idle_expires_at <= expires_at', name='ck_session_expiration'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_digest')
    )
    op.create_index(op.f('ix_sessions_expires_at'), 'sessions', ['expires_at'], unique=False)
    op.create_index('ix_sessions_user_revoked', 'sessions', ['user_id', 'revoked_at'], unique=False)
    op.create_table('user_profiles',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('first_name', sa.String(length=80), nullable=False),
        sa.Column('last_name', sa.String(length=80), nullable=False),
        sa.Column('date_of_birth', sa.Date(), nullable=True),
        sa.Column('gender', sa.String(length=30), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("gender IN ('Female', 'Male', 'Non-binary', 'Other', 'Prefer not to say')", name='ck_profile_gender'),
        sa.CheckConstraint('length(trim(first_name)) BETWEEN 1 AND 80 AND length(trim(last_name)) BETWEEN 1 AND 80', name='ck_profile_names'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('password_reset_tokens',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('challenge_id', sa.Uuid(), nullable=False),
        sa.Column('verified_at', sa.DateTime(), nullable=False),
        sa.Column('purpose', sa.String(length=24), server_default='password_reset', nullable=False),
        sa.Column('token_digest', sa.LargeBinary(length=32), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('used_at', sa.DateTime(), nullable=True),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("purpose = 'password_reset'", name='ck_reset_purpose'),
        sa.CheckConstraint("typeof(token_digest) = 'blob' AND length(token_digest) = 32", name='ck_reset_digest'),
        sa.CheckConstraint('created_at >= verified_at AND expires_at > created_at AND unixepoch(expires_at) - unixepoch(created_at) <= 600', name='ck_reset_expiration'),
        sa.CheckConstraint('used_at IS NULL OR (revoked_at IS NULL AND used_at >= created_at AND used_at < expires_at)', name='ck_reset_use'),
        sa.ForeignKeyConstraint(['challenge_id', 'user_id', 'purpose', 'verified_at'], ['email_challenges.id', 'email_challenges.user_id', 'email_challenges.purpose', 'email_challenges.consumed_at'], name='fk_reset_challenge_owner', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('challenge_id'),
        sa.UniqueConstraint('token_digest')
    )
    op.create_index(op.f('ix_password_reset_tokens_expires_at'), 'password_reset_tokens', ['expires_at'], unique=False)
    op.create_index(op.f('ix_password_reset_tokens_user_id'), 'password_reset_tokens', ['user_id'], unique=False)
    op.create_table('profile_photos',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('storage_key', sa.String(length=255), nullable=False),
        sa.Column('content_type', sa.String(length=32), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("content_type IN ('image/jpeg', 'image/png', 'image/webp')", name='ck_photo_type'),
        sa.CheckConstraint('size_bytes BETWEEN 1 AND 5242880', name='ck_photo_size'),
        sa.ForeignKeyConstraint(['user_id'], ['user_profiles.user_id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id'),
        sa.UniqueConstraint('storage_key')
    )
    # SQLite supports an inline nullable reference without rebuilding expenses.
    op.execute("ALTER TABLE expenses ADD COLUMN user_id CHAR(32) "
               "REFERENCES users(id)")
    op.create_index("ix_expenses_user_category", "expenses", ["user_id", "category"])
    op.create_index("ix_expenses_user_created", "expenses", ["user_id", "created_at"])


def downgrade() -> None:
    db = op.get_bind()
    if db.exec_driver_sql("SELECT 1 FROM users LIMIT 1").first() or db.exec_driver_sql(
        "SELECT 1 FROM expenses WHERE user_id IS NOT NULL LIMIT 1"
    ).first():
        raise CommandError("Rollback would discard accounts or ownership. Restore a reviewed backup.")

    op.drop_index("ix_expenses_user_created", table_name="expenses")
    op.drop_index("ix_expenses_user_category", table_name="expenses")
    op.drop_column("expenses", "user_id")
    for table in (
        "profile_photos", "password_reset_tokens", "user_profiles",
        "sessions", "email_challenges", "users",
    ):
        op.drop_table(table)
