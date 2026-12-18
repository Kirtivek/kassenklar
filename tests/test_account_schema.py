"""Storage contracts only. These fixtures never issue real credentials."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.orm import Session as OrmSession

from app.models import EmailChallenge, Expense, PasswordResetToken, ProfilePhoto, Session, User, UserProfile

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
MINUTE = timedelta(minutes=1)
DIGEST = bytes(range(32))
# A PHC-shaped test fixture, not a credential or a hashing implementation.
HASH = "$argon2id$v=19$m=19456,t=2,p=1$c3ludGhldGlj$c3ludGhldGlj"


@pytest.fixture
def db(migration):
    config, conn = migration
    command.upgrade(config, "head")
    with OrmSession(conn) as session:
        yield session


@pytest.fixture
def user(db):
    account = User(email="Test@example.org", email_normalized="test@example.org")
    db.add(account)
    db.commit()
    return account


def rejected(db, record):
    with pytest.raises(sa.exc.IntegrityError), db.begin_nested():
        db.add(record)
        db.flush()


def test_registration_state_and_unique_emails(db, user):
    assert user.status == "pending" and user.password_hash is None
    rejected(db, User(email="other@example.org", email_normalized=user.email_normalized))
    rejected(db, User(email="TEST@example.org", email_normalized="other@example.org"))
    for extra in (
        {"status": "active"},
        {"status": "unknown"},
        {"password_hash": HASH},
        {"email_verified_at": NOW, "password_hash": "invalid-format"},
    ):
        rejected(db, User(email="new@example.org", email_normalized="new@example.org", **extra))
    user.email_verified_at = NOW
    user.password_hash = HASH
    user.status = "active"
    db.commit()
    assert user.password_hash == HASH


def test_profile_and_photo(db, user):
    rejected(db, UserProfile(user_id=user.id, first_name="A", last_name="B", gender="invalid"))
    user.profile = UserProfile(first_name="Alex", last_name="Test")
    db.commit()
    assert user.profile.date_of_birth is None and user.profile.gender is None
    with pytest.raises(sa.exc.IntegrityError), db.begin_nested():
        db.execute(sa.insert(UserProfile).values(user_id=user.id, first_name="A", last_name="B"))
    rejected(db, ProfilePhoto(user_id=user.id, storage_key="a", content_type="image/jpeg", size_bytes=0))
    rejected(db, ProfilePhoto(user_id=user.id, storage_key="a", content_type="text/html", size_bytes=50))
    user.profile.photo = ProfilePhoto(storage_key="a", content_type="image/jpeg", size_bytes=50)
    db.commit()
    assert user.profile.photo.storage_key == "a"
    db.delete(user)
    db.commit()
    assert db.query(UserProfile).count() == db.query(ProfilePhoto).count() == 0


def test_expense_owner_fk_and_no_cascade(db, user):
    data = dict(description="Example", category="Other", net_amount=1, gross_amount=1,
                vat_amount=0, vat_rate=0, vat_known=False)
    rejected(db, Expense(user_id=uuid4(), **data))
    expense = Expense(user=user, **data)
    db.add(expense)
    db.commit()
    assert user.expenses == [expense]
    with pytest.raises(sa.exc.IntegrityError):
        db.delete(user)
        db.commit()
    db.rollback()
    assert expense.user_id == user.id


def test_session_digest_and_expiration(db, user):
    values = dict(user_id=user.id, token_digest=DIGEST, created_at=NOW,
                  expires_at=NOW + 60 * MINUTE, idle_expires_at=NOW + 30 * MINUTE)
    for extra in ({"token_digest": b"short"}, {"idle_expires_at": NOW + 61 * MINUTE},
                  {"expires_at": NOW}):
        rejected(db, Session(**(values | extra)))
    db.add(Session(**values))
    db.commit()
    assert len(user.sessions) == 1
    rejected(db, Session(**values))


def test_timestamps_are_utc(db, user):
    user.last_login_at = NOW.astimezone(timezone(timedelta(hours=5, minutes=30)))
    db.commit()
    assert user.last_login_at == NOW
    assert user.last_login_at.tzinfo == user.created_at.tzinfo == timezone.utc
    user.last_login_at = NOW.replace(tzinfo=None)
    with pytest.raises(sa.exc.StatementError, match="timezone-aware"):
        db.flush()


def challenge(user, **overrides):
    data = dict(user_id=user.id, target_email_normalized=user.email_normalized,
                purpose="password_reset", code_digest=DIGEST, created_at=NOW,
                last_sent_at=NOW, resend_available_at=NOW + MINUTE, expires_at=NOW + 5 * MINUTE)
    return EmailChallenge(**(data | overrides))


@pytest.mark.parametrize("extra", [
    {"code_digest": b"short"}, {"purpose": "other"}, {"attempt_count": -1},
    {"attempt_count": 6}, {"resend_available_at": NOW + timedelta(seconds=59)},
    {"expires_at": NOW + timedelta(seconds=301)}, {"expires_at": NOW},
    {"consumed_at": NOW + 5 * MINUTE}, {"attempt_count": 5, "consumed_at": NOW},
    {"invalidated_at": NOW, "consumed_at": NOW},
])
def test_challenge_constraints(db, user, extra):
    rejected(db, challenge(user, **extra))


def test_one_open_challenge_per_user_and_purpose(db, user):
    first = challenge(user)
    db.add_all([first, challenge(user, purpose="registration")])
    db.commit()
    rejected(db, challenge(user))
    first.invalidated_at = NOW + MINUTE
    db.flush()
    db.add(challenge(user, created_at=NOW + MINUTE, last_sent_at=NOW + MINUTE,
                     resend_available_at=NOW + 2 * MINUTE))
    db.commit()
    assert len(user.challenges) == 3


def test_reset_binding_expiration_and_single_use(db, user):
    other = User(email="other@example.org", email_normalized="other@example.org")
    reset = challenge(user)
    registration = challenge(user, purpose="registration", consumed_at=NOW)
    db.add_all([other, reset, registration])
    db.commit()
    values = dict(user_id=user.id, challenge_id=reset.id, token_digest=DIGEST,
                  verified_at=NOW, created_at=NOW, expires_at=NOW + 10 * MINUTE)
    rejected(db, PasswordResetToken(**values))  # Not yet verified.
    reset.consumed_at = NOW
    db.commit()
    for extra in (
        {"user_id": other.id}, {"challenge_id": registration.id}, {"token_digest": b"short"},
        {"expires_at": NOW + 11 * MINUTE}, {"used_at": NOW + 10 * MINUTE},
        {"used_at": NOW, "revoked_at": NOW},
    ):
        rejected(db, PasswordResetToken(**(values | extra)))
    db.add(PasswordResetToken(**values))
    db.commit()
    assert reset.reset_token.user_id == user.id
    rejected(db, PasswordResetToken(**(values | {"token_digest": bytes(32)})))
    # An atomic conditional update must win only once, even on a retry.
    use = sa.update(PasswordResetToken).where(
        PasswordResetToken.token_digest == DIGEST, PasswordResetToken.used_at.is_(None),
        PasswordResetToken.revoked_at.is_(None), PasswordResetToken.expires_at > NOW,
    ).values(used_at=NOW)
    assert db.execute(use).rowcount == 1
    assert db.execute(use).rowcount == 0
