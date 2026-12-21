import secrets

import pytest

from app.models import RegistrationRateEvent, Session, User
from app.services import passwords, sessions as service
from app.core.config import settings

pytestmark = pytest.mark.anyio
LOGIN = "/auth/login"


async def test_login(browser, csrf, customer, sessions, caplog):
    data = customer("Alex@example.org")
    headers = await csrf(browser)
    result = await browser.post(LOGIN, headers=headers, json=data | {"email": " ALEX@EXAMPLE.ORG "})
    assert result.status_code == 200 and result.json() == {"message": "Login successful."}
    token = browser.cookies["kk_dev_session"]
    assert "kk_dev_preauth" not in browser.cookies
    assert "HttpOnly" in result.headers["set-cookie"] and "SameSite=lax" in result.headers["set-cookie"]
    assert result.headers["cache-control"] == "no-store"
    for secret in [token, data["password"], headers["X-CSRF-Token"]]:
        assert secret not in result.text + caplog.text
    with sessions() as db:
        row = db.query(Session).one()
        assert row.token_digest == service.digest(bytes.fromhex(settings.session_hmac_secret.get_secret_value()), token)
        assert row.user.last_login_at == row.created_at
        assert db.query(RegistrationRateEvent).count() == 1
    assert (await browser.post(LOGIN, headers=headers, json=data)).status_code == 403


async def test_indistinguishable_failures(browser, csrf, customer, sessions, monkeypatch):
    attempted = []
    original = passwords.verify_password

    def verify(encoded, value):
        attempted.append(encoded is None)
        return original(encoded, value)

    monkeypatch.setattr(passwords, "verify_password", verify)
    active = customer()
    wrong = secrets.token_urlsafe(18)
    headers = await csrf(browser)
    for data in [active | {"password": wrong}, active | {"email": "missing@example.org"},
                 customer("pending@example.org", "pending"), customer("disabled@example.org", "disabled")]:
        result = await browser.post(LOGIN, json=data, headers=headers)
        assert result.status_code == 401 and result.json() == {"message": "Invalid email address or password."}
        assert not result.cookies
    assert attempted == [False, True, True, True]
    with sessions() as db:
        assert db.query(Session).count() == 0
        assert all(u.last_login_at is None for u in db.query(User))


async def test_switch_is_atomic(browser, customer, csrf, sessions):
    first, second = customer(), customer("other@example.org")
    assert (await browser.post(LOGIN, headers=await csrf(browser), json=first)).status_code == 200
    before = browser.cookies["kk_dev_session"]
    headers = await csrf(browser)
    bad = second | {"password": first["password"]}
    assert (await browser.post(LOGIN, headers=headers, json=bad)).status_code == 401
    assert browser.cookies["kk_dev_session"] == before
    assert (await browser.post(LOGIN, headers=headers, json=second)).status_code == 200
    assert browser.cookies["kk_dev_session"] != before
    with sessions() as db:
        active = db.query(Session).filter(Session.revoked_at.is_(None)).one()
        assert active.user.email == second["email"]
        assert db.query(Session).count() == 2


async def test_limits(browser, csrf, customer, sessions):
    data = customer()
    headers = await csrf(browser)
    for i in range(5):
        bad = data | {"password": secrets.token_urlsafe(24)}
        assert (await browser.post(LOGIN, headers=headers, json=bad)).status_code == 401
    result = await browser.post(LOGIN, headers=headers, json=data)
    assert result.status_code == 429 and 0 < int(result.headers["retry-after"]) <= 900
    with sessions() as db:
        assert db.query(Session).count() == 0


async def test_status_rechecked(browser, csrf, customer, sessions, monkeypatch):
    data = customer()

    def disable(encoded, value):
        with sessions.begin() as db:
            db.query(User).one().status = "disabled"
        return True, None

    monkeypatch.setattr(passwords, "verify_password", disable)
    result = await browser.post(LOGIN, headers=await csrf(browser), json=data)
    assert result.status_code == 401 and not result.cookies
