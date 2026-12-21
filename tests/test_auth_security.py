import secrets
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import PROJECT_ROOT, settings
from app.main import create_app
from app.models import Session, User
from app.services import passwords, sessions as service
from app.services.security import Unavailable, require_isolated_database

pytestmark = pytest.mark.anyio
LOGIN = "/auth/login"


async def test_production_cookies_and_https(monkeypatch, application, customer, csrf):
    prod = settings.model_copy(update=dict(app_env="production", frontend_origin="https://example.org",
                                           auth_origin="https://example.org"))
    monkeypatch.setattr("app.main.settings", prod)
    app = create_app()
    app.dependency_overrides.update(application.dependency_overrides)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=prod.auth_origin,
                                 headers={"Origin": prod.auth_origin}) as client:
        assert (await client.get("http://example.org/health")).status_code == 403
        result = await client.post(LOGIN, headers=await csrf(client), json=customer())
        assert result.status_code == 200
        cookie = next(c for c in result.headers.get_list("set-cookie") if c.startswith("__Host-kk_session="))
        assert all(flag in cookie for flag in ("Secure", "HttpOnly", "SameSite=lax", "Path=/"))
        assert "Domain" not in cookie and "Max-Age" not in cookie
        assert (await client.get("/auth/me")).status_code == 200


async def test_swagger_and_mutation_protection(browser, customer, csrf):
    paths = (await browser.get("/openapi.json")).json()["paths"]
    data = customer()
    for path in (LOGIN, "/auth/logout", "/auth/logout-all", "/auth/reauthenticate"):
        assert any(p["in"] == "header" and p["name"].lower() == "x-csrf-token"
                   for p in paths[path]["post"]["parameters"])
        body = data if path == LOGIN else {"password": data["password"]} if path.endswith("reauthenticate") else None
        assert (await browser.post(path, json=body)).status_code == 403
    proof = await csrf(browser)
    for origin in ("null", "https://evil.test", "http://127.0.0.1:8001.evil.test"):
        assert (await browser.post(LOGIN, headers=proof | {"Origin": origin}, json=data)).status_code == 403
    assert (await browser.post(LOGIN, headers=proof | {"Content-Type": "text/plain"}, content="{}")).status_code == 403
    del browser.headers["Origin"]
    assert (await browser.post(LOGIN, headers=proof, json=data)).status_code == 403


async def test_invalid_proof_and_credentials_are_redacted(browser, customer, csrf, caplog):
    data = customer()
    proof = await csrf(browser)
    preauth = browser.cookies["kk_dev_preauth"]
    malformed = proof["X-CSRF-Token"] + "x"
    rejected = await browser.post(LOGIN, headers={"X-CSRF-Token": malformed}, json=data)
    invalid = await browser.post(LOGIN, headers=proof, json=data | {"token": malformed})
    browser.cookies.clear()
    missing = await browser.post(LOGIN, headers=proof, json=data)
    assert [r.status_code for r in (rejected, invalid, missing)] == [403, 422, 403]
    for response in (rejected, invalid, missing):
        assert response.headers["cache-control"] == "no-store"
        for secret in (data["password"], proof["X-CSRF-Token"], preauth):
            assert secret not in response.text + caplog.text


async def test_key_guard_and_database_aliases(application, browser, tmp_path):
    for key in (None, settings.csrf_hmac_secret, settings.otp_hmac_secret):
        application.state.session_settings = settings.model_copy(update={"session_hmac_secret": key})
        assert (await browser.get("/auth/csrf")).status_code == 503
    alias = tmp_path / "alias.db"
    original = PROJECT_ROOT / "kassenklar.db"
    alias.symlink_to(original)
    for path in (original, alias):
        engine = SimpleNamespace(url=SimpleNamespace(database=str(path)))
        db = SimpleNamespace(get_bind=lambda: SimpleNamespace(engine=engine))
        with pytest.raises(Unavailable):
            require_isolated_database(db)


async def test_write_failures_rollback(browser, csrf, customer, sessions, monkeypatch):
    data = customer()
    issue = service.issue

    def fail(*args, **kwargs):
        issue(*args, **kwargs)
        raise SQLAlchemyError("simulated storage error")

    with monkeypatch.context() as patch:
        patch.setattr(service, "issue", fail)
        response = await browser.post(LOGIN, headers=await csrf(browser), json=data)
        assert response.status_code == 503 and not response.cookies and "storage" not in response.text
    with sessions() as db:
        assert not db.query(Session).count() and db.query(User).one().last_login_at is None
    assert (await browser.post(LOGIN, headers=await csrf(browser), json=data)).status_code == 200

    def deny(*args):
        raise SQLAlchemyError("simulated storage error")

    monkeypatch.setattr(service, "revoke_all", deny)
    result = await browser.post("/auth/logout-all", headers=await csrf(browser))
    assert result.status_code == 503 and not result.cookies
    assert (await browser.get("/auth/me")).status_code == 200


async def test_legacy_password_and_expenses(browser, csrf, customer, sessions):
    data = customer(password="1234567890" * 2)
    with sessions.begin() as db:
        db.execute(text("""INSERT INTO expenses
            (id, description, category, category_detail, net_amount, vat_rate, vat_amount, vat_known, gross_amount, created_at)
            VALUES (17, 'Example', 'Other', 'Test', 100, 0.19, 19, 1, 119, '2024-01-01 10:11:12'),
                   (18, 'Test', 'Health', NULL, 11.23, 0, 0, 0, 11.23, NULL)"""))
        before = db.execute(text("SELECT * FROM expenses ORDER BY id")).all()
    for path in ("/auth/logout", "/auth/logout-all"):
        assert (await browser.post(LOGIN, headers=await csrf(browser), json=data)).status_code == 200
        assert (await browser.get("/auth/me")).status_code == 200
        result = await browser.post("/auth/reauthenticate", headers=await csrf(browser),
                                    json={"password": data["password"]})
        assert result.status_code == 200
        assert (await browser.post(path, headers=await csrf(browser))).status_code == 204
    with sessions() as db:
        assert db.execute(text("SELECT * FROM expenses ORDER BY id")).all() == before


async def test_credential_rotation_during_login(browser, csrf, customer, sessions, monkeypatch):
    data = customer()

    def change(encoded, value):
        with sessions.begin() as db:
            db.query(User).one().password_hash = passwords.hash_password(secrets.token_urlsafe(24))
        return True, None

    monkeypatch.setattr(passwords, "verify_password", change)
    response = await browser.post(LOGIN, headers=await csrf(browser), json=data)
    assert response.status_code == 401 and not response.cookies
