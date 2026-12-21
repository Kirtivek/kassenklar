from datetime import timedelta

import httpx
import pytest

from app.models import Session, User, utc_now
from app.services import sessions as service

pytestmark = pytest.mark.anyio
COOKIE = "kk_dev_session"


async def login(client, csrf, data):
    response = await client.post("/auth/login", headers=await csrf(client), json=data)
    assert response.status_code == 200
    return client.cookies[COOKIE]


async def test_logout_and_replay(browser, csrf, customer, sessions):
    assert (await browser.get("/auth/me")).status_code == 401
    token = await login(browser, csrf, customer())
    result = await browser.get("/auth/me")
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    with sessions() as db:
        assert result.json() == dict(id=str(db.query(User).one().id), first_name="Alex", last_name="Taylor",
                                     email="alex@example.org", email_verified=True)
    old = await csrf(browser)
    result = await browser.post("/auth/logout", headers=old)
    assert result.status_code == 204 and not result.content
    assert COOKIE not in browser.cookies
    assert (await browser.get("/auth/me")).status_code == 401
    assert (await browser.post("/auth/logout", headers=old)).status_code == 403
    assert (await browser.post("/auth/logout", headers=await csrf(browser))).status_code == 204
    assert (await browser.post("/auth/logout-all", headers=await csrf(browser))).status_code == 401
    assert (await browser.get("/auth/me", headers={"Cookie": f"{COOKIE}={token}"})).status_code == 401
    with sessions() as db:
        assert db.query(Session).one().revoked_at


async def test_multiple_customers(browser, csrf, customer, application, sessions):
    data = customer()
    other = customer("another@example.org")
    origin = str(browser.base_url).rstrip("/")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application),
                                 base_url=origin, headers={"Origin": origin}) as second:
        await login(browser, csrf, data)
        await login(second, csrf, data)
        proof = await csrf(browser)
        assert (await second.post("/auth/logout", headers=proof)).status_code == 403
        assert (await browser.post("/auth/logout", headers=proof)).status_code == 204
        assert (await second.get("/auth/me")).status_code == 200
        await login(browser, csrf, other)
        browser.cookies.clear()  # a third, independent browser
        await login(browser, csrf, data)
        assert (await browser.post("/auth/logout-all", headers=await csrf(browser))).status_code == 204
        assert (await second.get("/auth/me")).status_code == 401
        assert (await browser.get("/auth/me")).status_code == 401
    with sessions() as db:
        active = db.query(Session).filter(Session.revoked_at.is_(None)).one()
        assert active.user.email == other["email"]


async def test_reauthentication(browser, csrf, customer, sessions, monkeypatch):
    data = customer()
    token = await login(browser, csrf, data)
    with sessions() as db:
        row = db.query(Session).one()
        deadline = row.expires_at
        now = row.created_at + service.RECENT
    for module in ("app.routers.sessions", "app.services.login"):
        monkeypatch.setattr(module + ".utc_now", lambda: now)
    proof = await csrf(browser)
    assert (await browser.post("/auth/logout-all", headers=proof)).status_code == 403
    bad = await browser.post("/auth/reauthenticate", headers=proof, json={"password": "invalid"})
    assert bad.status_code == 401 and browser.cookies[COOKIE] == token
    good = await browser.post("/auth/reauthenticate", headers=proof, json={"password": data["password"]})
    assert good.status_code == 200 and browser.cookies[COOKIE] != token
    with sessions() as db:
        current = db.query(Session).filter(Session.revoked_at.is_(None)).one()
        assert current.expires_at == deadline and current.created_at == now
        assert db.query(Session).filter(Session.revoked_at.is_not(None)).count() == 1
    assert (await browser.post("/auth/logout-all", headers=proof)).status_code == 403
    assert (await browser.post("/auth/logout-all", headers=await csrf(browser))).status_code == 204


@pytest.mark.parametrize("reason", ["disabled", "password", "idle"])
async def test_ineligible_session(browser, csrf, customer, sessions, reason, monkeypatch):
    await login(browser, csrf, customer())
    if reason == "idle":
        future = utc_now() + timedelta(minutes=31)
        monkeypatch.setattr("app.routers.sessions.utc_now", lambda: future)
    else:
        with sessions.begin() as db:
            user = db.query(User).one()
            if reason == "password":
                user.password_changed_at = utc_now() + timedelta(seconds=1)
            else:
                user.status = "disabled"
    assert (await browser.get("/auth/me")).status_code == 401
    proof = await csrf(browser)
    assert COOKIE not in browser.cookies
    assert (await browser.post("/auth/logout", headers=proof)).status_code == 204
