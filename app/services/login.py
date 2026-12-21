"""Credential verification across two short SQLite transactions."""
from sqlalchemy import select

from app.models import User, utc_now
from app.services import passwords, rate_limits, sessions
from app.services.csrf import Browser
from app.services.diagnostics import revocation_summary
from app.services.security import write


class InvalidCredentials(Exception):
    pass


def _snapshot(db, identity):
    # A scalar tuple avoids stale ORM attributes after releasing the write lock.
    return db.execute(select(User.id, User.password_hash, User.password_changed_at).where(
        User.email_normalized == identity, User.status == "active",
        User.email_verified_at.is_not(None), User.password_hash.is_not(None),
    )).one_or_none()


def authenticate(db, client: Browser, proof: str, password: str, identity: str | None = None) -> str:
    reauth = identity is None
    with write(db, utc_now) as now:
        current = client.current(db, now)
        if reauth:
            if current is None:
                raise sessions.AuthenticationRequired
            identity = current.user.email_normalized
        client.verify(proof, current, now)
        bucket_id = str(current.user_id) if reauth else identity
        retry, slots = rate_limits.reserve(db, client.key, client.ip, bucket_id, now, reauth=reauth)
        snapshot = _snapshot(db, identity) if not retry else None
    if retry:
        raise rate_limits.RequestLimited(retry)

    valid, upgrade = passwords.verify_password(snapshot.password_hash if snapshot else None, password)
    if not valid or not snapshot:
        raise InvalidCredentials

    # Re-check the CSRF binding and credentials after verification, including
    # account switches racing with another login, logout or password change.
    with revocation_summary() as changes, write(db, utc_now) as now:
        current = client.current(db, now)
        client.verify(proof, current, now)
        if _snapshot(db, identity) != snapshot:
            raise InvalidCredentials
        user = db.get(User, snapshot.id)
        if upgrade:
            user.password_hash = upgrade
        if not reauth:
            user.last_login_at = now
        rate_limits.release(db, slots)
        return sessions.issue(db, client.key, user.id, now, current, reauth=reauth, changes=changes)
