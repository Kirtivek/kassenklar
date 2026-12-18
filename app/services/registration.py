"""Registration only. SQLite write transactions serialize issuance and consumption."""

import hmac
import secrets
from contextlib import contextmanager
from datetime import timedelta
from threading import BoundedSemaphore
from uuid import UUID, uuid4

from argon2 import PasswordHasher, Type
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models import (
    EmailChallenge, PendingRegistration, RegistrationRateEvent, User, UserProfile, utc_now,
)
from app.registration_schemas import CompleteRegistration, Register, RegistrationReference, VerifyEmail
from app.services.email import Message

CODE_LIFETIME = timedelta(minutes=5)
COOLDOWN = timedelta(seconds=60)
REGISTRATION_LIFETIME = timedelta(hours=24)
AUTHORIZATION_LIFETIME = timedelta(minutes=10)
COMPLETE_IP_LIMIT = 30
RATE_WINDOW = timedelta(hours=1)
SEND_IP_LIMIT = 20
SEND_ACCOUNT_LIMIT = 5
VERIFY_IP_LIMIT = 60
VERIFY_ACCOUNT_LIMIT = 15
MAX_ATTEMPTS = 5

_hasher = PasswordHasher(type=Type.ID, memory_cost=19456, time_cost=2, parallelism=1)
_hash_slots = BoundedSemaphore(4)


class RequestLimited(Exception):
    pass


@contextmanager
def _write(db: Session):
    with db.begin():
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        yield utc_now()


def _charge(db, bucket, limit, now):
    count = db.scalar(select(func.count()).select_from(RegistrationRateEvent).where(
        RegistrationRateEvent.bucket == bucket,
        RegistrationRateEvent.created_at > now - RATE_WINDOW,
    ))
    if count >= limit:
        return False
    db.add(RegistrationRateEvent(bucket=bucket, created_at=now))
    return True


def _open_challenge(db, user_id):
    return db.scalar(select(EmailChallenge).where(
        EmailChallenge.user_id == user_id,
        EmailChallenge.purpose == "registration",
        EmailChallenge.consumed_at.is_(None),
        EmailChallenge.invalidated_at.is_(None),
    ))


class RegistrationService:
    def __init__(self, db: Session, key: bytes, ip: str):
        self.db = db
        self.key = key
        self.ip = ip

    def _digest(self, purpose, value):
        return hmac.digest(self.key, f"{purpose}\0{value}".encode(), "sha256")

    def _code_digest(self, challenge_id, code):
        return self._digest(f"registration:{challenge_id}", code)

    def _authorization_digest(self, data: RegistrationReference, user_id: UUID, token: str):
        return self._digest(f"registration-authorization:{user_id}:{data.registration_id}",
                            f"{data.identity}\0{token}")

    def _limit_ip(self, operation, limit):
        with _write(self.db) as now:
            self.db.execute(delete(RegistrationRateEvent).where(
                RegistrationRateEvent.created_at <= now - RATE_WINDOW
            ))
            expired = PendingRegistration.expires_at <= now
            # A verified but unfinished attempt must verify again after its grant expires.
            self.db.execute(update(User).where(
                User.status == "pending", User.password_hash.is_(None),
                User.email_verified_at.is_not(None),
                User.id.in_(select(PendingRegistration.user_id).where(expired)),
            ).values(email_verified_at=None))
            self.db.execute(delete(PendingRegistration).where(expired))
            if not _charge(self.db, self._digest(operation, self.ip), limit, now):
                raise RequestLimited

    def issue(self, data: Register | RegistrationReference) -> tuple[UUID, Message | None]:
        self._limit_ip("send-ip", SEND_IP_LIMIT)
        registering = isinstance(data, Register)
        registration_id = uuid4() if registering else data.registration_id

        # A fresh, indistinguishable reference is returned for suppressed registrations.
        suppressed = (registration_id, None)
        with _write(self.db) as now:
            user = self.db.scalar(select(User).where(User.email_normalized == data.identity))
            if user and (user.status != "pending" or user.email_verified_at is not None):
                return suppressed
            pending = self.db.get(PendingRegistration, user.id) if user else None
            previous = _open_challenge(self.db, user.id) if user else None
            if pending and pending.authorization_digest is not None:
                return suppressed
            if registering:
                if previous and now < previous.expires_at:
                    return suppressed
            elif not pending or pending.registration_id != registration_id or now >= pending.expires_at:
                return suppressed
            if previous and now < previous.resend_available_at:
                return suppressed
            if not _charge(self.db, self._digest("send-account", data.identity), SEND_ACCOUNT_LIMIT, now):
                return suppressed

            if registering:
                if user is None:
                    user = User(email=data.email, email_normalized=data.identity, created_at=now)
                    self.db.add(user)
                    self.db.flush()
                else:
                    # The prior unverified attempt expired. Bind the new attempt's destination.
                    user.email = data.email
                if pending is None:
                    pending = PendingRegistration(user_id=user.id)
                    self.db.add(pending)
                pending.registration_id = registration_id
                pending.created_at = now
                pending.expires_at = now + REGISTRATION_LIFETIME
                if user.profile is None:
                    user.profile = UserProfile()
                user.profile.first_name = data.first_name
                user.profile.last_name = data.last_name

            if previous:
                previous.invalidated_at = now
                self.db.flush()  # Release the partial unique index before replacing the code.

            code = f"{secrets.randbelow(1_000_000):06d}"
            while previous and hmac.compare_digest(previous.code_digest, self._code_digest(previous.id, code)):
                code = f"{secrets.randbelow(1_000_000):06d}"
            challenge_id = uuid4()
            self.db.add(EmailChallenge(
                id=challenge_id, user_id=user.id, purpose="registration",
                target_email_normalized=data.identity, created_at=now,
                code_digest=self._code_digest(challenge_id, code),
                last_sent_at=now, resend_available_at=now + COOLDOWN,
                expires_at=now + CODE_LIFETIME,
            ))
            return registration_id, Message(
                user.email, "Verify your KassenKlar email",
                f"Your KassenKlar registration code is {code}. It expires in five minutes. "
                "Only enter it in the registration you started. Never share it.",
            )

    def verify(self, data: VerifyEmail) -> str | None:
        self._limit_ip("verify-ip", VERIFY_IP_LIMIT)
        with _write(self.db) as now:
            user = self.db.scalar(select(User).join(PendingRegistration).where(
                User.email_normalized == data.identity,
                User.status == "pending", User.email_verified_at.is_(None),
                PendingRegistration.registration_id == data.registration_id,
                PendingRegistration.expires_at > now,
                PendingRegistration.authorization_digest.is_(None),
            ))
            if user is None:
                return None
            challenge = _open_challenge(self.db, user.id)
            if (not challenge or challenge.expires_at <= now
                    or challenge.target_email_normalized != data.identity
                    or challenge.attempt_count >= MAX_ATTEMPTS):
                return None
            if not _charge(self.db, self._digest("verify-account", data.identity), VERIFY_ACCOUNT_LIMIT, now):
                return None
            digest = self._code_digest(challenge.id, data.otp.get_secret_value())
            if not hmac.compare_digest(challenge.code_digest, digest):
                challenge.attempt_count += 1
                return None

            pending = self.db.get(PendingRegistration, user.id)
            challenge.consumed_at = now
            user.email_verified_at = now
            token = secrets.token_urlsafe(32)
            pending.authorization_digest = self._authorization_digest(data, user.id, token)
            pending.expires_at = now + AUTHORIZATION_LIFETIME
            return token

    def _authorized(self, data: CompleteRegistration, now):
        match = self.db.execute(select(User, PendingRegistration).join(PendingRegistration).where(
            User.email_normalized == data.identity, User.status == "pending",
            User.email_verified_at.is_not(None), User.password_hash.is_(None),
            PendingRegistration.registration_id == data.registration_id,
            PendingRegistration.expires_at > now,
            PendingRegistration.authorization_digest.is_not(None),
        )).one_or_none()
        if match is None:
            return None
        user, pending = match
        digest = self._authorization_digest(data, user.id, data.registration_token.get_secret_value())
        return match if hmac.compare_digest(pending.authorization_digest, digest) else None

    def complete(self, data: CompleteRegistration) -> bool:
        self._limit_ip("complete-ip", COMPLETE_IP_LIMIT)
        # Reject invalid grants before Argon2. Never hold the write lock while hashing.
        with self.db.begin():
            if self._authorized(data, utc_now()) is None:
                return False
        with _hash_slots:
            password_hash = _hasher.hash(data.password.get_secret_value())

        # Another request may have used the grant, or it may have expired during hashing.
        with _write(self.db) as now:
            match = self._authorized(data, now)
            if match is None:
                return False
            user, pending = match
            user.password_hash = password_hash
            user.password_changed_at = now
            user.status = "active"
            self.db.delete(pending)
            return True
