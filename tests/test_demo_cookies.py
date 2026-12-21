"""One HTTPX cookie jar shared across independent, in-memory loopback backends."""
import secrets

import httpx
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, settings
from app.database import Base, create_db_engine, get_db
from app.main import create_app
from app.models import User, utc_now
from app.services.passwords import hash_password


def origin(port):
    return f"http://127.0.0.1:{port}"


def test_demo_names_require_explicit_local_startup():
    local = Settings(auth_origin=origin(8001), frontend_origin=origin(8001))
    # Merely serving a normal backend on the same port must not activate demo cookies.
    assert local.cookie_names() == ("kk_dev_session", "kk_dev_preauth")
    assert local.cookie_names(demo_port=8001) == ("kk_demo_8001_session", "kk_demo_8001_preauth")
    production = Settings(app_env="production", auth_origin=origin(8001), frontend_origin=origin(8001))
    assert production.cookie_names() == ("__Host-kk_session", "__Host-kk_preauth")
    for invalid in (production, local.model_copy(update={"email_provider": "smtp"}),
                    local.model_copy(update={"frontend_origin": "https://example.org"}),
                    local.model_copy(update={"auth_origin": "https://example.org"})):
        with pytest.raises(ValueError):
            invalid.cookie_names(demo_port=8001)
    for wrong_port in (0, 65536, 8002, "8001"):
        with pytest.raises(ValueError):
            local.cookie_names(demo_port=wrong_port)


def make_backend(monkeypatch, port, account, engine):
    config = Settings(
        app_env="development", database_url="sqlite:///:memory:",
        auth_origin=origin(port), frontend_origin=origin(port),
        session_hmac_secret=secrets.token_hex(32), csrf_hmac_secret=secrets.token_hex(32),
        otp_hmac_secret=secrets.token_hex(32),
    )
    with monkeypatch.context() as patch:
        patch.setattr("app.main.settings", config)
        app = create_app(demo_port=port if port != 8000 else None)

    assert engine.url.database == ":memory:"
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    with factory.begin() as db:
        db.add(User(email=account["email"], email_normalized=account["email"],
                    status="active", email_verified_at=utc_now(),
                    password_hash=hash_password(account["password"])))

    def database():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = database
    return app


@pytest.fixture
async def shared_browser(monkeypatch):
    # Use the same synthetic sign-in details, but separate keys, users and databases.
    account = {"email": "demo@example.org", "password": secrets.token_urlsafe(24)}
    engines = {port: create_db_engine(settings) for port in (8000, 8001, 8002)}
    try:
        apps = {port: make_backend(monkeypatch, port, account, engine) for port, engine in engines.items()}

        async def dispatch(scope, receive, send):
            await apps[scope["server"][1]](scope, receive, send)

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=dispatch)) as browser:
            yield browser, account
    finally:
        for engine in engines.values():
            engine.dispose()


async def proof(browser, port):
    result = await browser.get(origin(port) + "/auth/csrf")
    assert result.status_code == 200
    return result.json()["csrf_token"]


async def submit(browser, port, operation, token, body=None):
    return await browser.post(origin(port) + "/auth/" + operation, json=body,
                              headers={"Origin": origin(port), "X-CSRF-Token": token})


@pytest.mark.anyio
async def test_shared_jar_prelogin_and_login_isolation(shared_browser):
    browser, account = shared_browser
    names = {8000: "kk_dev", 8001: "kk_demo_8001", 8002: "kk_demo_8002"}
    proofs = {port: await proof(browser, port) for port in names}
    assert set(browser.cookies) == {prefix + "_preauth" for prefix in names.values()}
    # A correct target Origin isolates proof validation from Origin rejection.
    assert (await submit(browser, 8002, "login", proofs[8001], account)).status_code == 403
    for port, prefix in names.items():
        before = dict(browser.cookies)
        result = await submit(browser, port, "login", proofs[port], account)
        assert result.status_code == 200
        assert prefix + "_session" in browser.cookies and prefix + "_preauth" not in browser.cookies
        for other, value in before.items():
            if other != prefix + "_preauth":
                assert secrets.compare_digest(browser.cookies[other], value)
    users = set()
    for port in names:
        result = await browser.get(origin(port) + "/auth/me")
        assert result.status_code == 200
        users.add(result.json()["id"])
    assert len(users) == len(names)


@pytest.mark.anyio
async def test_rotation_and_both_logout_modes_leave_other_demo_signed_in(shared_browser):
    browser, account = shared_browser
    for port in (8001, 8002):
        result = await submit(browser, port, "login", await proof(browser, port), account)
        assert result.status_code == 200

    first, second = "kk_demo_8001_session", "kk_demo_8002_session"
    original = browser.cookies[first]
    independent = browser.cookies[second]
    other_proof = await proof(browser, 8002)
    result = await submit(browser, 8001, "reauthenticate", await proof(browser, 8001),
                          {"password": account["password"]})
    assert result.status_code == 200
    assert not secrets.compare_digest(browser.cookies[first], original)
    assert secrets.compare_digest(browser.cookies[second], independent)
    assert (await submit(browser, 8001, "logout", other_proof)).status_code == 403
    assert (await browser.get(origin(8001) + "/auth/me")).status_code == 200

    for operation in ("logout", "logout-all"):
        result = await submit(browser, 8001, operation, await proof(browser, 8001))
        assert result.status_code == 204
        assert first not in browser.cookies
        assert secrets.compare_digest(browser.cookies[second], independent)
        assert (await browser.get(origin(8001) + "/auth/me")).status_code == 401
        assert (await browser.get(origin(8002) + "/auth/me")).status_code == 200
        if operation == "logout":
            result = await submit(browser, 8001, "login", await proof(browser, 8001), account)
            assert result.status_code == 200

    # Even the second demo's original, unused proof is still valid.
    assert (await submit(browser, 8002, "logout", other_proof)).status_code == 204
