import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

import pytest
from fastapi import Response
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool

from app.database import Base
from app.models import RegistrationRateEvent, utc_now
from app.services import login, passwords, rate_limits
from app.services.csrf import Browser
from app.services.security import write


def test_ip_windows_and_release(sessions):
    key, now = secrets.token_bytes(32), utc_now()
    with sessions.begin() as db:
        for i in range(100):
            time = now + timedelta(minutes=(i // 25) * 15)
            retry, slots = rate_limits.reserve(db, key, "192.0.2.1", "same", time)
            assert not retry
            rate_limits.release(db, slots)
        assert rate_limits.reserve(db, key, "192.0.2.1", "same", time)[0] == 900
        assert not rate_limits.reserve(db, key, "192.0.2.1", "same", now + timedelta(hours=1))[0]


def test_short_ip_window(sessions):
    key, now = secrets.token_bytes(32), utc_now()
    with sessions.begin() as db:
        for i in range(30):
            assert not rate_limits.reserve(db, key, "192.0.2.1", str(i), now)[0]
        assert rate_limits.reserve(db, key, "192.0.2.1", "new", now)[0] == 900
        assert not rate_limits.reserve(db, key, "192.0.2.2", "new", now)[0]
        assert all(len(e.bucket) == 32 for e in db.query(RegistrationRateEvent))


@pytest.mark.parametrize("reauth", [True, False])
def test_account_across_ips(sessions, reauth):
    key, now = secrets.token_bytes(32), utc_now()
    with sessions.begin() as db:
        for i in range(5):
            assert not rate_limits.reserve(db, key, str(i), "customer", now, reauth=reauth)[0]
        assert rate_limits.reserve(db, key, "other", "customer", now, reauth=reauth)[0] == 900
        assert not rate_limits.reserve(db, key, "other", "customer", now, reauth=not reauth)[0]
        later = now + timedelta(minutes=15)
        assert not rate_limits.reserve(db, key, "other", "customer", later, reauth=reauth)[0]


def test_parallel_inflight_reservations(monkeypatch):
    # Queue access to one in-memory SQLite connection while password work runs concurrently.
    engine = create_engine("sqlite:///:memory:", poolclass=QueuePool, pool_size=1,
                           max_overflow=0, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    browser = Browser(secrets.token_bytes(32), secrets.token_bytes(32), "127.0.0.1",
                      False, "s", "p", None, secrets.token_urlsafe(32))
    proof = browser.issue(Response(), None, utc_now())
    entered, finish = Event(), Event()

    def slow_check(encoded, password):
        entered.set()
        assert finish.wait(5)
        return False, None

    def attempt():
        with factory() as db:
            with pytest.raises(login.InvalidCredentials):
                login.authenticate(db, browser, proof, "unused", "test@example.org")

    monkeypatch.setattr(passwords, "verify_password", slow_check)
    try:
        with factory() as db, write(db) as now:
            for _ in range(4):
                rate_limits.reserve(db, browser.key, browser.ip, "test@example.org", now)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(attempt)
            try:
                assert entered.wait(5)
                with factory() as db, pytest.raises(rate_limits.RequestLimited):
                    login.authenticate(db, browser, proof, "unused", "test@example.org")
            finally:
                finish.set()
            future.result()
    finally:
        engine.dispose()
