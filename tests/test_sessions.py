import secrets
from datetime import timedelta

import pytest

from app.models import Session, User, utc_now
from app.services import sessions as service


@pytest.fixture
def owner(sessions):
    from app.services.passwords import hash_password
    now = utc_now()
    with sessions.begin() as db:
        user = User(email="owner@example.org", email_normalized="owner@example.org",
                    password_hash=hash_password(secrets.token_urlsafe(20)), status="active",
                    email_verified_at=now, password_changed_at=now)
        db.add(user)
        db.flush()
        return user.id, now, secrets.token_bytes(32)


def test_lifecycle(sessions, owner):
    uid, start, key = owner
    with sessions.begin() as db:
        token = service.issue(db, key, uid, start)
    with sessions.begin() as db:
        row = service.lookup(db, key, token, start)
        assert row.token_digest == service.digest(key, token) and len(row.token_digest) == 32
        assert row.expires_at == start + timedelta(hours=12)
        assert row.idle_expires_at == start + timedelta(minutes=30)
        for invalid in ("", "é", "x" * 2048, secrets.token_urlsafe(32)):
            assert service.lookup(db, key, invalid, start) is None
        assert not service.lookup(db, secrets.token_bytes(32), token, start)
        service.touch(row, start + timedelta(seconds=59))
        assert row.last_seen_at == start
        service.touch(row, start + timedelta(seconds=60))
        assert row.last_seen_at == start + timedelta(minutes=1)
    with sessions.begin() as db:
        assert not service.lookup(db, key, token, start + timedelta(minutes=31))


def test_cap_revoke_and_cleanup(sessions, owner):
    uid, start, key = owner
    tokens = []
    for i in range(6):
        now = start + timedelta(seconds=i)
        with sessions.begin() as db:
            tokens.append(service.issue(db, key, uid, now))
    with sessions.begin() as db:
        assert not service.lookup(db, key, tokens[0], now)
        assert all(service.lookup(db, key, t, now) for t in tokens[1:])
        service.revoke_all(db, uid, now)
        assert not service.lookup(db, key, tokens[-1], now)
        service.cleanup(db, now + timedelta(days=6))
        assert db.query(Session).count() == 6
        service.cleanup(db, now + timedelta(days=7))
        assert db.query(Session).count() == 0


def test_reauth_does_not_extend_absolute_deadline(sessions, owner):
    uid, start, key = owner
    with sessions.begin() as db:
        token = service.issue(db, key, uid, start)
    for minutes in range(20, 720, 20):
        with sessions.begin() as db:
            now = start + timedelta(minutes=minutes)
            service.touch(service.lookup(db, key, token, now), now)
    with sessions.begin() as db:
        old = service.lookup(db, key, token, now)
        new = service.issue(db, key, uid, now, old, reauth=True)
    with sessions.begin() as db:
        assert not service.lookup(db, key, token, now)
        row = service.lookup(db, key, new, now)
        deadline = start + timedelta(hours=12)
        assert row.idle_expires_at == row.expires_at == deadline
        assert not service.lookup(db, key, new, deadline)
