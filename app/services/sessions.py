"""Server-side sessions. All changes run in a caller-owned short write transaction."""
import hmac
import re
import secrets
from collections import Counter
from datetime import timedelta

from sqlalchemy import delete, or_, select, update

from app.models import Session, User
from app.services.diagnostics import Revocation

IDLE = timedelta(minutes=30)
ABSOLUTE = timedelta(hours=12)
ACTIVITY_INTERVAL = timedelta(seconds=60)
RECENT = timedelta(minutes=15)
RETENTION = timedelta(days=7)
MAX_ACTIVE = 5
OPAQUE = re.compile(r"[A-Za-z0-9_-]{43}")


class AuthenticationRequired(Exception):
    pass


class ReauthenticationRequired(Exception):
    pass


def digest(key, token):
    return hmac.digest(key, b"session\0" + token.encode("ascii"), "sha256")


def live(now):
    return (Session.revoked_at.is_(None), Session.expires_at > now, Session.idle_expires_at > now)


def lookup(db, key, token, now):
    if not token or not OPAQUE.fullmatch(token):
        return None
    return db.scalar(select(Session).join(User).where(
        Session.token_digest == digest(key, token), *live(now),
        User.status == "active", User.email_verified_at.is_not(None), User.password_hash.is_not(None),
        or_(User.password_changed_at.is_(None), User.password_changed_at <= Session.created_at),
    ))


def touch(session, now):
    if now - session.last_seen_at >= ACTIVITY_INTERVAL:
        session.last_seen_at = now
        session.idle_expires_at = min(now + IDLE, session.expires_at)


def revoke_all(db, user_id, now):
    result = db.execute(update(Session).where(
        Session.user_id == user_id, Session.revoked_at.is_(None)
    ).values(revoked_at=now))
    return result.rowcount


def cleanup(db, now):
    db.execute(delete(Session).where(or_(
        Session.revoked_at <= now - RETENTION,
        (Session.revoked_at.is_(None) & (Session.expires_at <= now - RETENTION)),
    )))


def issue(db, key, user_id, now, previous=None, *, reauth=False,
          changes: Counter[Revocation] | None = None):
    """Replace the presenting browser's session only on a successful authentication."""
    deadline = now + ABSOLUTE
    if reauth:
        if not previous or previous.user_id != user_id:
            raise AuthenticationRequired
        deadline = previous.expires_at
    if previous:
        if (previous.revoked_at or now >= previous.idle_expires_at or now >= previous.expires_at):
            raise AuthenticationRequired
        if changes is not None:
            if reauth:
                changes[Revocation.REAUTH] += 1
            elif previous.user_id == user_id:
                changes[Revocation.RELOGIN] += 1
            else:
                changes[Revocation.SWITCH] += 1
        previous.revoked_at = now
        db.flush()
    cleanup(db, now)
    # Reserve one place for this login. SQLite serializes the count and insertion.
    excess = db.scalars(select(Session).where(
        Session.user_id == user_id, *live(now)
    ).order_by(Session.created_at.desc(), Session.id.desc()).offset(MAX_ACTIVE - 1))
    for other in excess:
        other.revoked_at = now
        if changes is not None:
            changes[Revocation.LIMIT] += 1
    token = secrets.token_urlsafe(32)
    db.add(Session(user_id=user_id, token_digest=digest(key, token), created_at=now,
                   last_seen_at=now, idle_expires_at=min(now + IDLE, deadline), expires_at=deadline))
    return token
