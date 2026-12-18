from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, FetchedValue, ForeignKey,
    ForeignKeyConstraint, Index, Integer, LargeBinary, Numeric, String, Text,
    UniqueConstraint, Uuid, text,
)
from sqlalchemy.orm import deferred, relationship
from sqlalchemy.types import TypeDecorator

from app.database import Base


def utc_now():
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """SQLite stores naive UTC. Reject ambiguous input and return aware UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("A timezone-aware timestamp is required")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value is not None else None


class Created:
    created_at = Column(UTCDateTime, nullable=False, default=utc_now)


class Tracked(Created):
    updated_at = Column(UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now)


class User(Tracked, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'active', 'disabled')", name="ck_user_status"),
        CheckConstraint("length(trim(email)) BETWEEN 1 AND 254 AND "
                        "length(trim(email_normalized)) BETWEEN 1 AND 254",
                        name="ck_user_email_length"),
        CheckConstraint("status != 'active' OR (email_verified_at IS NOT NULL "
                        "AND password_hash IS NOT NULL)", name="ck_user_activation"),
        CheckConstraint("password_hash IS NULL OR (email_verified_at IS NOT NULL "
                        "AND password_hash GLOB '$argon2id$v=19$m=*,t=*,p=*$?*$?*')",
                        name="ck_user_verified_hash"),
    )

    id = Column(Uuid, primary_key=True, default=uuid4)
    email = Column(String(254, collation="NOCASE"), nullable=False, unique=True)
    email_normalized = Column(String(254, collation="NOCASE"), nullable=False, unique=True)
    status = Column(String(16), nullable=False, server_default="pending")
    email_verified_at = Column(UTCDateTime)
    password_hash = deferred(Column(Text))
    password_changed_at = Column(UTCDateTime)
    last_login_at = Column(UTCDateTime)

    profile = relationship("UserProfile", back_populates="user", uselist=False, passive_deletes="all")
    expenses = relationship("Expense", back_populates="user", passive_deletes="all")
    sessions = relationship("Session", back_populates="user", passive_deletes="all")
    challenges = relationship("EmailChallenge", back_populates="user", passive_deletes="all")


class UserProfile(Tracked, Base):
    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint("length(trim(first_name)) BETWEEN 1 AND 80 AND "
                        "length(trim(last_name)) BETWEEN 1 AND 80", name="ck_profile_names"),
        CheckConstraint("gender IN ('Female', 'Male', 'Non-binary', 'Other', 'Prefer not to say')",
                        name="ck_profile_gender"),
    )

    user_id = Column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    first_name = Column(String(80), nullable=False)
    last_name = Column(String(80), nullable=False)
    date_of_birth = Column(Date)
    gender = Column(String(30))
    user = relationship("User", back_populates="profile")
    photo = relationship("ProfilePhoto", back_populates="profile", uselist=False, passive_deletes="all")


class ProfilePhoto(Tracked, Base):
    __tablename__ = "profile_photos"
    __table_args__ = (
        CheckConstraint("size_bytes BETWEEN 1 AND 5242880", name="ck_photo_size"),
        CheckConstraint("content_type IN ('image/jpeg', 'image/png', 'image/webp')",
                        name="ck_photo_type"),
    )

    user_id = Column(Uuid, ForeignKey("user_profiles.user_id", ondelete="CASCADE"), primary_key=True)
    storage_key = Column(String(255), nullable=False, unique=True)
    content_type = Column(String(32), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    profile = relationship("UserProfile", back_populates="photo")


def digest_constraint(column, name):
    return CheckConstraint(
        f"typeof({column}) = 'blob' AND length({column}) = 32", name=name
    )


class Session(Created, Base):
    __tablename__ = "sessions"
    __table_args__ = (
        digest_constraint("token_digest", "ck_session_digest"),
        CheckConstraint("expires_at > created_at AND idle_expires_at > created_at "
                        "AND idle_expires_at <= expires_at", name="ck_session_expiration"),
        Index("ix_sessions_user_revoked", "user_id", "revoked_at"),
    )

    id = Column(Uuid, primary_key=True, default=uuid4)
    user_id = Column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_digest = Column(LargeBinary(32), nullable=False, unique=True)
    last_seen_at = Column(UTCDateTime, nullable=False, default=utc_now)
    expires_at = Column(UTCDateTime, nullable=False, index=True)
    idle_expires_at = Column(UTCDateTime, nullable=False)
    revoked_at = Column(UTCDateTime)
    user_agent = Column(String(512))
    user = relationship("User", back_populates="sessions")


class EmailChallenge(Created, Base):
    __tablename__ = "email_challenges"
    __table_args__ = (
        digest_constraint("code_digest", "ck_challenge_digest"),
        CheckConstraint("purpose IN ('registration', 'password_reset', 'email_change')",
                        name="ck_challenge_purpose"),
        CheckConstraint("attempt_count BETWEEN 0 AND 5", name="ck_challenge_attempts"),
        CheckConstraint("expires_at > last_sent_at AND "
                        "unixepoch(expires_at) - unixepoch(last_sent_at) <= 300",
                        name="ck_challenge_expiration"),
        CheckConstraint("unixepoch(resend_available_at) - unixepoch(last_sent_at) >= 60",
                        name="ck_challenge_cooldown"),
        CheckConstraint("consumed_at IS NULL OR (invalidated_at IS NULL AND "
                        "consumed_at >= last_sent_at AND consumed_at < expires_at "
                        "AND attempt_count < 5)", name="ck_challenge_consumption"),
        UniqueConstraint("id", "user_id", "purpose", "consumed_at", name="uq_challenge_binding"),
        Index("ix_challenge_user_purpose", "user_id", "purpose"),
        Index("uq_open_challenge", "user_id", "purpose", unique=True,
              sqlite_where=text("consumed_at IS NULL AND invalidated_at IS NULL")),
    )

    id = Column(Uuid, primary_key=True, default=uuid4)
    user_id = Column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    purpose = Column(String(24), nullable=False)
    target_email_normalized = Column(String(254), nullable=False)
    # A keyed digest of the code and challenge context. The key stays outside SQLite.
    code_digest = Column(LargeBinary(32), nullable=False)
    last_sent_at = Column(UTCDateTime, nullable=False)
    resend_available_at = Column(UTCDateTime, nullable=False)
    expires_at = Column(UTCDateTime, nullable=False, index=True)
    attempt_count = Column(Integer, nullable=False, server_default="0")
    consumed_at = Column(UTCDateTime)
    invalidated_at = Column(UTCDateTime)
    user = relationship("User", back_populates="challenges")
    reset_token = relationship("PasswordResetToken", back_populates="challenge",
                               uselist=False, passive_deletes="all")


class PasswordResetToken(Created, Base):
    __tablename__ = "password_reset_tokens"
    __table_args__ = (
        digest_constraint("token_digest", "ck_reset_digest"),
        CheckConstraint("purpose = 'password_reset'", name="ck_reset_purpose"),
        ForeignKeyConstraint(
            ["challenge_id", "user_id", "purpose", "verified_at"],
            ["email_challenges.id", "email_challenges.user_id",
             "email_challenges.purpose", "email_challenges.consumed_at"],
            name="fk_reset_challenge_owner", ondelete="CASCADE",
        ),
        CheckConstraint("created_at >= verified_at AND expires_at > created_at AND "
                        "unixepoch(expires_at) - unixepoch(created_at) <= 600",
                        name="ck_reset_expiration"),
        CheckConstraint("used_at IS NULL OR (revoked_at IS NULL AND "
                        "used_at >= created_at AND used_at < expires_at)", name="ck_reset_use"),
    )

    id = Column(Uuid, primary_key=True, default=uuid4)
    user_id = Column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    challenge_id = Column(Uuid, nullable=False, unique=True)
    # The composite FK requires a consumed reset challenge belonging to this user.
    verified_at = Column(UTCDateTime, nullable=False)
    purpose = Column(String(24), nullable=False, server_default="password_reset")
    token_digest = Column(LargeBinary(32), nullable=False, unique=True)
    expires_at = Column(UTCDateTime, nullable=False, index=True)
    used_at = Column(UTCDateTime)
    revoked_at = Column(UTCDateTime)
    challenge = relationship("EmailChallenge", back_populates="reset_token")


class Expense(Base):

    __tablename__ = "expenses"
    __table_args__ = (
        Index("ix_expenses_user_created", "user_id", "created_at"),
        Index("ix_expenses_user_category", "user_id", "category"),
    )

    # Phase 1 installations do not have this column yet. Defer reads and omit
    # unset owners from INSERT/RETURNING until the database has been migrated.
    __mapper_args__ = {"eager_defaults": False}
    user_id = deferred(Column(
        Uuid, ForeignKey("users.id"),
        nullable=True, server_default=FetchedValue(),
    ))
    user = relationship("User", back_populates="expenses")

    # Unique ID for every expense
    id = Column(Integer, primary_key=True, index=True)

    # Expense description
    description = Column(String(200), nullable=False)

    # Expense category
    category = Column(String(50), nullable=False)
    category_detail = Column(String(100), nullable=True)

    # Amount before VAT
    net_amount = Column(Numeric(10, 2), nullable=False)

    # VAT percentage
    vat_rate = Column(Numeric(5, 4), nullable=False)

    # VAT amount
    vat_amount = Column(Numeric(10, 2), nullable=False)
    # Whether the VAT amount is known
    vat_known = Column(Boolean, nullable=False, default=True)

    # Amount including VAT
    gross_amount = Column(Numeric(10, 2), nullable=False)

    # Date and time when the expense was created
    created_at = Column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=True,  # Existing SQLite schema permits legacy rows without a timestamp.
    )


class PendingRegistration(Created, Base):
    """One attempt per user. Only a verified attempt can carry a password setup grant."""

    __tablename__ = "pending_registrations"
    __table_args__ = (
        CheckConstraint("authorization_digest IS NULL OR "
                        "(typeof(authorization_digest) = 'blob' AND length(authorization_digest) = 32)",
                        name="ck_registration_digest"),
        CheckConstraint("expires_at > created_at", name="ck_registration_expiration"),
    )

    user_id = Column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    registration_id = Column(Uuid, nullable=False, unique=True)
    authorization_digest = Column(LargeBinary(32), unique=True)
    expires_at = Column(UTCDateTime, nullable=False, index=True)


class RegistrationRateEvent(Created, Base):
    """Rolling counters keyed by a domain-separated digest of IP or email."""

    __tablename__ = "registration_rate_events"
    __table_args__ = (
        digest_constraint("bucket", "ck_registration_bucket"),
        Index("ix_registration_bucket_time", "bucket", "created_at"),
        Index("ix_registration_event_time", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    bucket = Column(LargeBinary(32), nullable=False)
