"""Exercise the development middleware with pytest's guarded memory-only database."""
import asyncio
import re
import secrets
from dataclasses import fields
from datetime import timedelta, timezone

import httpx
import pytest
from sqlalchemy import event
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.main import create_app
from app.models import Session, utc_now
from app.services.diagnostics import CAPACITY, CsrfFailure, Revocation
from registration_demo import show_history

pytestmark = pytest.mark.anyio
ORIGIN = settings.auth_origin


@pytest.fixture
def dev(application, monkeypatch):
    # Only the app factory selects development middleware. Storage and mail stay in test mode.
    monkeypatch.setattr("app.main.settings", settings.model_copy(update={"app_env": "development"}))
    app = create_app()
    app.dependency_overrides.update(application.dependency_overrides)
    return app


@pytest.fixture
async def web(dev):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=dev), base_url=ORIGIN,
                                 headers={"Origin": ORIGIN}) as client:
        yield client


async def login(client, csrf, data):
    response = await client.post("/auth/login", headers=await csrf(client), json=data)
    assert response.status_code == 200
    return response


async def test_rotation_failed_logout_and_replay(dev, web, csrf, customer, sessions, capsys):
    history = dev.state.auth_history
    show_history(history)
    assert "No authentication requests" in capsys.readouterr().out
    data = customer()
    await login(web, csrf, data)
    old = await csrf(web)
    rotated = await web.post("/auth/reauthenticate", headers=old, json={"password": data["password"]})
    assert rotated.status_code == 200
    assert history.snapshot()[-1].revocations == ((Revocation.REAUTH, 1),)
    fresh = await csrf(web)
    rejected = await web.post("/auth/logout", headers=old)
    assert rejected.status_code == 403 and rejected.json() == {"message": "Request verification failed."}
    assert not rejected.cookies
    assert history.snapshot()[-1].csrf_failure == CsrfFailure.SIGNATURE_MISMATCH
    assert history.snapshot()[-1].revocations == ()
    with sessions() as db:
        assert db.query(Session).filter(Session.revoked_at.is_(None)).count() == 1
    assert (await web.get("/auth/me")).status_code == 200
    success = await web.post("/auth/logout", headers=fresh)
    assert success.status_code == 204
    with sessions() as db:
        before = sorted(row.revoked_at for row in db.query(Session))
        assert len(before) == 2 and all(before)
    replay = await web.post("/auth/logout", headers=fresh)
    assert replay.status_code == 403
    first, second = history.snapshot()[-2:]
    assert (first.operation, first.status, first.revocations) == ("logout", 204, ((Revocation.LOGOUT, 1),))
    assert (second.operation, second.status, second.revocations) == ("logout", 403, ())
    assert second.csrf_failure == CsrfFailure.COOKIE_MISSING
    assert first.request_id == success.headers["x-request-id"]
    assert second.request_id == replay.headers["x-request-id"] != first.request_id
    assert (await web.get("/auth/me")).status_code == 401
    assert (await web.post("/auth/logout", headers=await csrf(web))).status_code == 204
    assert not history.snapshot()[-1].revocations
    with sessions() as db:
        assert sorted(row.revoked_at for row in db.query(Session)) == before
    show_history(history)
    output = capsys.readouterr().out
    assert all(word in output for word in ("UTC", first.request_id, "current_device_logout", "204",
                                           "reauthentication", "403", "cookie_missing"))


async def test_switch_limit_relogin_and_logout_all(dev, web, csrf, customer):
    history = dev.state.auth_history
    a, b = customer(), customer("another@example.org")
    for _ in range(5):
        web.cookies.clear()
        await login(web, csrf, a)
        assert not history.snapshot()[-1].revocations
    web.cookies.clear()
    await login(web, csrf, b)
    await login(web, csrf, b)
    assert history.snapshot()[-1].revocations == ((Revocation.RELOGIN, 1),)
    await login(web, csrf, a)
    assert dict(history.snapshot()[-1].revocations) == {Revocation.SWITCH: 1, Revocation.LIMIT: 1}
    result = await web.post("/auth/logout-all", headers=await csrf(web))
    assert result.status_code == 204
    assert history.snapshot()[-1].revocations == ((Revocation.LOGOUT_ALL, 5),)


@pytest.mark.parametrize("operation", ["reauthenticate", "logout", "logout-all"])
async def test_failed_commit_records_no_revocation(dev, web, csrf, customer, sessions, operation):
    data = customer()
    await login(web, csrf, data)
    proof = await csrf(web)
    engine = sessions.kw["bind"]
    wrote = False

    def detect_update(conn, cursor, statement, params, context, many):
        nonlocal wrote
        if statement.upper().startswith("UPDATE SESSIONS"):
            wrote = True

    def fail_commit(conn):
        if wrote:
            assert not any(e.revocations for e in dev.state.auth_history.snapshot())
            raise SQLAlchemyError("synthetic commit failure")

    event.listen(engine, "after_cursor_execute", detect_update)
    event.listen(engine, "commit", fail_commit)
    try:
        payload = {"password": data["password"]} if operation == "reauthenticate" else None
        response = await web.post("/auth/" + operation, headers=proof, json=payload)
    finally:
        event.remove(engine, "commit", fail_commit)
        event.remove(engine, "after_cursor_execute", detect_update)
    assert wrote and response.status_code == 503 and not response.cookies
    row = dev.state.auth_history.snapshot()[-1]
    assert (row.operation, row.status, row.revocations) == (operation, 503, ())
    with sessions() as db:
        assert db.query(Session).one().revoked_at is None
    assert (await web.get("/auth/me")).status_code == 200


@pytest.mark.parametrize("failure", list(CsrfFailure), ids=lambda reason: reason.value)
async def test_csrf_classification(failure, dev, web, csrf, customer, monkeypatch, sessions):
    data = customer()
    headers = await csrf(web)
    proof = headers["X-CSRF-Token"]
    if failure == CsrfFailure.COOKIE_MISSING:
        web.cookies.clear()
    elif failure == CsrfFailure.COOKIE_INVALID:
        web.cookies.clear()
        web.cookies.set("kk_dev_preauth", "invalid")
    elif failure == CsrfFailure.SESSION_INVALID:
        web.cookies.clear()
        web.cookies.set("kk_dev_session", secrets.token_urlsafe(32))
    elif failure == CsrfFailure.HEADER_MISSING:
        headers = {}
    elif failure == CsrfFailure.HEADER_DUPLICATE:
        headers = list(headers.items()) * 2
    elif failure == CsrfFailure.FORMAT_INVALID:
        headers["X-CSRF-Token"] = '"' + proof + '"'
    elif failure == CsrfFailure.EXPIRED:
        future = utc_now() + timedelta(minutes=16)
        monkeypatch.setattr("app.services.login.utc_now", lambda: future)
    elif failure == CsrfFailure.ORIGIN_MISSING:
        del web.headers["Origin"]
    elif failure == CsrfFailure.ORIGIN_MISMATCH:
        headers["Origin"] = "https://other.invalid"
    elif failure == CsrfFailure.SIGNATURE_MISMATCH:
        headers["X-CSRF-Token"] = proof[:-1] + ("1" if proof.endswith("0") else "0")
    elif failure == CsrfFailure.CONTENT_TYPE:
        headers["Content-Type"] = "text/plain"
    elif failure == CsrfFailure.TRANSPORT:
        web.base_url = "http://other.invalid"
    response = await web.post("/auth/login", headers=headers, json=data)
    assert response.status_code == 403 and response.json() == {"message": "Request verification failed."}
    row = dev.state.auth_history.snapshot()[-1]
    assert row.csrf_failure is failure and row.status == 403 and not row.revocations
    assert failure.value not in str(response.headers)
    with sessions() as db:
        assert not db.query(Session).count()


async def test_registration_login_and_privacy(dev, web, csrf, sessions, capsys):
    history = dev.state.auth_history
    marker = secrets.token_hex(18)
    email = marker + "@example.org"
    password = secrets.token_urlsafe(24)
    web.headers["X-Request-ID"] = marker
    web.headers["User-Agent"] = marker
    payload = dict(first_name=marker, last_name=marker, email=email)
    result = await web.post("/auth/register", json=payload)
    reference = dict(email=email, registration_id=result.json()["registration_id"])
    code = re.search(r"\b[0-9]{6}\b", dev.state.mailer.take().body).group()
    await web.post("/auth/resend-verification", json=reference)
    verified = await web.post("/auth/verify-email", json=reference | {"otp": code})
    grant = verified.json()["registration_token"]
    await web.post("/auth/complete-registration", json=reference | {
        "password": password, "confirm_password": password, "registration_token": grant,
    })
    proof = await csrf(web)
    preauth = web.cookies["kk_dev_preauth"]
    body = dict(email=email, password=password)
    await web.post("/auth/login", headers=proof, json=body | {"extra": marker})
    await web.post("/auth/login", headers=proof, json=body)
    token = web.cookies["kk_dev_session"]
    await web.get("/auth/me")
    with sessions() as db:
        session = db.query(Session).one()
        digest = session.token_digest
        account_id = str(session.user_id)
        session_id = str(session.id)
        encoded = session.user.password_hash
    events = history.snapshot()
    assert [(e.operation, e.status) for e in events] == [
        ("register", 202), ("resend-verification", 202), ("verify-email", 200),
        ("complete-registration", 200), ("csrf", 200), ("login", 422), ("login", 200), ("me", 200),
    ]
    assert {f.name for f in fields(events[0])} == {
        "operation", "timestamp", "status", "request_id", "csrf_failure", "revocations",
    }
    assert all(e.timestamp.tzinfo == timezone.utc and re.fullmatch("[0-9a-f]{16}", e.request_id)
               and e.csrf_failure is None and not e.revocations for e in events)
    show_history(history)
    output = capsys.readouterr().out
    captured = repr(events) + output
    for secret in (marker, email, password, reference["registration_id"], grant,
                   preauth, token, proof["X-CSRF-Token"], digest.hex(), repr(digest), encoded,
                   account_id, session_id, settings.otp_hmac_secret.get_secret_value(),
                   settings.csrf_hmac_secret.get_secret_value(), settings.session_hmac_secret.get_secret_value()):
        if secret in captured:
            pytest.fail("Sensitive field in authentication diagnostics")
    # Avoid accidental matches against microseconds and random IDs.
    if code in output.split() or any(code in e.operation for e in events):
        pytest.fail("Verification code in authentication diagnostics")


async def test_bounded_isolated_history(dev, web, capsys):
    ids = []
    for _ in range(CAPACITY + 2):
        response = await web.get("/auth/csrf")
        ids.append(response.headers["x-request-id"])
    assert len(set(ids)) == len(ids)
    assert (await web.get("/auth/history")).status_code == 404
    await web.get("/health")
    history = dev.state.auth_history
    assert [row.request_id for row in history.snapshot()] == ids[-CAPACITY:]
    show_history(history)
    output = capsys.readouterr().out
    assert ids[-21] not in output and ids[-20] in output and ids[-1] in output
    assert not create_app().state.auth_history.snapshot()


async def test_concurrent_requests_have_independent_events(web, dev):
    results = await asyncio.gather(*(
        web.post("/auth/logout", headers={"Origin": "null"} if n % 2 else {})
        for n in range(20)
    ))
    by_id = {row.request_id: row for row in dev.state.auth_history.snapshot()}
    assert len(by_id) == len(results)
    for n, response in enumerate(results):
        row = by_id[response.headers["x-request-id"]]
        expected = CsrfFailure.ORIGIN_MISMATCH if n % 2 else CsrfFailure.HEADER_MISSING
        assert row.csrf_failure is expected


async def test_production_no_history_or_header(application, monkeypatch):
    origin = "https://example.org"
    config = settings.model_copy(update=dict(app_env="production", frontend_origin=origin, auth_origin=origin))
    monkeypatch.setattr("app.main.settings", config)
    prod = create_app()
    prod.dependency_overrides.update(application.dependency_overrides)
    assert not hasattr(prod.state, "auth_history") and not hasattr(application.state, "auth_history")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=prod), base_url=origin,
                                 headers={"Origin": origin}) as client:
        success = await client.get("/auth/csrf")
        failure = await client.post("/auth/logout")
        assert success.status_code == 200 and failure.status_code == 403
        assert failure.json() == {"message": "Request verification failed."}
        assert all("x-request-id" not in resp.headers for resp in (success, failure))
        assert (await client.get("/auth/history")).status_code == 404


async def test_rate_limits_record_only_status(dev, web, csrf, customer):
    data = customer()
    proof = await csrf(web)
    for _ in range(5):
        wrong = data | {"password": secrets.token_urlsafe(24)}
        assert (await web.post("/auth/login", headers=proof, json=wrong)).status_code == 401
    result = await web.post("/auth/login", headers=proof, json=data)
    assert result.status_code == 429 and "retry-after" in result.headers
    events = dev.state.auth_history.snapshot()
    assert [row.status for row in events] == [200, 401, 401, 401, 401, 401, 429]
    assert all(not row.revocations and row.csrf_failure is None for row in events)


async def test_unhandled_error_history_omits_exception_text(dev, monkeypatch):
    marker = secrets.token_hex(24)

    def fail(*args):
        raise RuntimeError(marker)

    monkeypatch.setattr("app.services.csrf.Browser.issue", fail)
    transport = httpx.ASGITransport(app=dev, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client:
        assert (await client.get("/auth/csrf")).status_code == 500
    events = dev.state.auth_history.snapshot()
    assert len(events) == 1 and events[0].status == 500
    assert marker not in repr(events)
