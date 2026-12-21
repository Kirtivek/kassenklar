from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Response

from app.core.config import settings
from app.main import create_app
from app.models import utc_now
from app.services.csrf import Browser, Forbidden

pytestmark = pytest.mark.anyio
ORIGIN = "http://127.0.0.1:8001"


async def test_bootstrap(application):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url=ORIGIN) as c:
        result = await c.get("/auth/csrf")
        assert result.status_code == 200 and result.json()["expires_in"] == 900
        assert result.headers["cache-control"] == "no-store"
        cookie = result.headers["set-cookie"]
        assert "kk_dev_preauth=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
        assert "Max-Age=900" in cookie and "Domain" not in cookie
        assert c.cookies["kk_dev_preauth"] not in result.text
        for headers in ({"Origin": "null"}, {"Origin": "https://evil.test"}, {"Sec-Fetch-Site": "cross-site"}):
            assert (await c.get("/auth/csrf", headers=headers)).status_code == 403


async def test_proof_binding_and_expiry():
    now = utc_now()
    browser = Browser(b"a"*32, b"b"*32, "127.0.0.1", False, "s", "p", None, "A"*43)
    session = SimpleNamespace(token_digest=b"c"*32)
    other = SimpleNamespace(token_digest=b"d"*32)
    proof = browser.issue(Response(), None, now)
    bound = browser.issue(Response(), session, now)
    browser.verify(bound, session, now)
    browser.verify(proof, None, now)
    for value, row in ((bound, None), (proof, session), (bound, other), (bound + "x", session)):
        with pytest.raises(Forbidden):
            browser.verify(value, row, now)
    with pytest.raises(Forbidden):
        browser.verify(proof, None, now + timedelta(minutes=15))


async def test_transport_boundaries(application, monkeypatch):
    for base, ip in (("http://server.test", "127.0.0.1"), (ORIGIN, "192.0.2.1")):
        transport = httpx.ASGITransport(app=application, client=(ip, 1234))
        async with httpx.AsyncClient(transport=transport, base_url=base) as c:
            assert (await c.get("/auth/csrf")).status_code == 403
    prod = settings.model_copy(update=dict(app_env="production", auth_origin="https://example.org",
                                           frontend_origin="https://example.org"))
    monkeypatch.setattr("app.main.settings", prod)
    production = create_app()
    production.dependency_overrides.update(application.dependency_overrides)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=production), base_url=ORIGIN) as c:
        assert (await c.get("/auth/csrf")).status_code == 403
        response = await c.get("https://example.org/auth/csrf")
        assert response.status_code == 200
        cookie = response.headers["set-cookie"]
        assert "__Host-kk_preauth=" in cookie and "Secure" in cookie and "Domain" not in cookie
