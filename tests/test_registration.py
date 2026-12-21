import re
import secrets
from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from argon2 import PasswordHasher
from sqlalchemy import text

from app.models import EmailChallenge, PendingRegistration, Session, User, utc_now
from app.services import registration
from app.services.email import MemoryMailer

pytestmark = pytest.mark.anyio
REGISTER = "/auth/register"
RESEND = "/auth/resend-verification"
VERIFY = "/auth/verify-email"
COMPLETE = "/auth/complete-registration"


@pytest.fixture
def form():
    return dict(first_name=" Sam ", last_name="Example", email="Sam@EXAMPLE.org")


@pytest.fixture
def clock(monkeypatch):
    now = utc_now()
    monkeypatch.setattr(registration, "utc_now", lambda: now)

    def advance(seconds):
        nonlocal now
        now += timedelta(seconds=seconds)

    return advance


@pytest.fixture
def inbox(application):
    mailbox = application.state.mailer
    assert isinstance(mailbox, MemoryMailer)
    return mailbox


def read_code(inbox):
    message = inbox.take()
    assert message.recipient == "Sam@example.org"
    return re.search(r"\b[0-9]{6}\b", message.body).group()


async def start(client, form):
    response = await client.post(REGISTER, json=form)
    assert response.status_code == 202
    assert response.headers["cache-control"] == "no-store"
    assert set(response.json()) == {"message", "registration_id"}
    return dict(email=form["email"].lower(), registration_id=response.json()["registration_id"])


async def verify(client, reference, code):
    return await client.post(VERIFY, json={**reference, "otp": code})


def credentials(reference, token, password=None):
    password = password or secrets.token_urlsafe(24)
    return dict(**reference, registration_token=token, password=password, confirm_password=password)


async def authorize(client, ref, inbox):
    response = await verify(client, ref, read_code(inbox))
    assert response.status_code == 200
    return response.json()["registration_token"]


async def test_register_verify_hash_no_session_or_secret_leaks(client, sessions, form, inbox, caplog):
    reference = await start(client, form)
    code = read_code(inbox)
    with sessions() as db:
        user = db.query(User).one()
        assert user.email_normalized == reference["email"]
        assert user.status == "pending" and user.email_verified_at is None and user.password_hash is None
        assert user.profile.first_name == "Sam" and user.profile.last_name == "Example"
        assert user.profile.date_of_birth is user.profile.gender is user.profile.photo is None
        pending = db.query(PendingRegistration).one()
        assert pending.authorization_digest is None
        challenge = db.query(EmailChallenge).one()
        assert len(challenge.code_digest) == 32
        assert challenge.expires_at - challenge.last_sent_at == timedelta(minutes=5)
        assert challenge.resend_available_at - challenge.last_sent_at == timedelta(seconds=60)
        assert challenge.attempt_count == 0

    response = await verify(client, reference, code)
    assert response.status_code == 200 and not response.cookies
    assert code not in response.text and code not in caplog.text
    assert response.headers["cache-control"] == "no-store"
    token = response.json()["registration_token"]
    assert response.json()["expires_in"] == 600
    with sessions() as db:
        user = db.query(User).one()
        assert user.email_verified_at and user.status == "pending"
        assert user.password_hash is user.password_changed_at is None
        pending = db.query(PendingRegistration).one()
        assert len(pending.authorization_digest) == 32
        assert pending.expires_at == user.email_verified_at + timedelta(minutes=10)
        assert db.query(Session).count() == 0
    assert (await verify(client, reference, code)).status_code == 400
    data = credentials(reference, token)
    response = await client.post(COMPLETE, json=data)
    assert response.status_code == 200 and not response.cookies
    assert response.headers["cache-control"] == "no-store"
    retry = await client.post(COMPLETE, json=credentials(reference, token))
    assert retry.status_code == 400
    for secret in [token, data["password"]]:
        assert secret not in caplog.text + response.text + retry.text
    with sessions() as db:
        user = db.query(User).one()
        assert user.status == "active" and user.email_verified_at
        assert user.password_hash.startswith("$argon2id$")
        assert PasswordHasher().verify(user.password_hash, data["password"])
        assert db.query(PendingRegistration).count() == db.query(Session).count() == 0
        assert db.query(EmailChallenge).one().consumed_at
    assert (await verify(client, reference, code)).status_code == 400


@pytest.mark.parametrize("changes", [
    {"email": "not-an-email"}, {"email": "a@bad..com"}, {"email": "a@b"},
    {"password": secrets.token_urlsafe(24)}, {"confirm_password": secrets.token_urlsafe(24)}, {"first_name": " "}, {"last_name": "x" * 81},
    {"status": "active"},
])
async def test_invalid_registration_is_redacted(client, sessions, form, inbox, changes):
    data = form | changes
    response = await client.post(REGISTER, json=data)
    assert response.status_code == 422 and set(response.json()) == {"message"}
    assert data.get("password", "unused") not in response.text
    assert inbox.take() is None
    with sessions() as db:
        assert db.query(User).count() == 0


async def test_invalid_otp_is_redacted(client, form, inbox):
    ref = await start(client, form)
    code = read_code(inbox)
    for invalid in [code + "0", code[:5], "１２３４５６", int(code), "secret"]:
        response = await verify(client, ref, invalid)
        assert response.status_code == 422 and str(invalid) not in response.text


async def test_preregistration_cannot_set_or_replace_owners_password(client, form, inbox, sessions, clock):
    attacker_password = secrets.token_urlsafe(24)
    attempt = form | {"first_name": "Different"}
    denied = await client.post(REGISTER, json=attempt | {"password": attacker_password})
    assert denied.status_code == 422 and attacker_password not in denied.text
    ref = await start(client, attempt)
    code = read_code(inbox)
    fake = credentials(ref, secrets.token_urlsafe(32), attacker_password)
    assert (await client.post(COMPLETE, json=fake)).status_code == 400
    duplicate = await start(client, form)
    assert duplicate != ref and inbox.take() is None
    assert (await verify(client, duplicate, code)).status_code == 400
    clock(300)
    assert (await verify(client, ref, code)).status_code == 400

    owner = await start(client, form)
    new_code = read_code(inbox)
    assert (await verify(client, ref, new_code)).status_code == 400
    verified = await verify(client, owner, new_code)
    assert verified.status_code == 200
    token = verified.json()["registration_token"]
    assert (await client.post(COMPLETE, json=credentials(ref, token))).status_code == 400
    assert (await client.post(COMPLETE, json=fake)).status_code == 400
    await start(client, attempt)
    await client.post(RESEND, json=owner)
    assert inbox.take() is None
    data = credentials(owner, token)
    assert (await client.post(COMPLETE, json=data)).status_code == 200
    duplicate = await start(client, attempt)
    assert inbox.take() is None
    assert (await client.post(COMPLETE, json=credentials(owner, token, attacker_password))).status_code == 400
    with sessions() as db:
        user = db.query(User).one()
        assert user.profile.first_name == "Sam"
        assert PasswordHasher().verify(user.password_hash, data["password"])
    unknown = dict(email="unknown@example.org", registration_id=str(uuid4()))
    for path in [RESEND, VERIFY]:
        a = await client.post(path, json=duplicate if path == RESEND else duplicate | {"otp": code})
        b = await client.post(path, json=unknown if path == RESEND else unknown | {"otp": code})
        assert a.status_code == b.status_code
        assert a.json()["message"] == b.json()["message"]
    assert inbox.take() is None


async def test_original_initiator_has_no_grant_when_owner_verifies(client, form, inbox, sessions):
    ref = await start(client, form)
    owner_token = await authorize(client, ref, inbox)
    # The initiator knows the exact registration ID but cannot retrieve the owner's token.
    fake = credentials(ref, secrets.token_urlsafe(32))
    assert (await client.post(COMPLETE, json=fake)).status_code == 400
    await client.post(RESEND, json=ref)
    assert inbox.take() is None
    data = credentials(ref, owner_token)
    assert (await client.post(COMPLETE, json=data)).status_code == 200
    with sessions() as db:
        assert PasswordHasher().verify(db.query(User).one().password_hash, data["password"])


async def test_authorization_bound_to_email_and_attempt(client, form, inbox, sessions):
    a = await start(client, form)
    token_a = await authorize(client, a, inbox)
    b = await start(client, form | {"email": "second@example.org"})
    code = re.search(r"[0-9]{6}", inbox.take().body).group()
    token_b = (await verify(client, b, code)).json()["registration_token"]
    for wrong in [b, a | {"email": b["email"]}, a | {"registration_id": b["registration_id"]}]:
        assert (await client.post(COMPLETE, json=credentials(wrong, token_a))).status_code == 400
    with sessions() as db:
        assert all(u.password_hash is None for u in db.query(User))
    for ref, token in [(a, token_a), (b, token_b)]:
        assert (await client.post(COMPLETE, json=credentials(ref, token))).status_code == 200


async def test_authorization_expires_and_restart_requires_new_proof(client, form, inbox, clock, sessions):
    ref = await start(client, form)
    token = await authorize(client, ref, inbox)
    clock(600)
    assert (await client.post(COMPLETE, json=credentials(ref, token))).status_code == 400
    with sessions() as db:
        user = db.query(User).one()
        assert user.email_verified_at is user.password_hash is None
    current = await start(client, form)
    new = await authorize(client, current, inbox)
    assert (await client.post(COMPLETE, json=credentials(current, token))).status_code == 400
    clock(599)
    assert (await client.post(COMPLETE, json=credentials(current, new))).status_code == 200


async def test_hash_only_with_valid_authorization_and_recheck_after_hash(
    client, form, inbox, clock, sessions, monkeypatch
):
    hasher = Mock()
    monkeypatch.setattr("app.services.passwords._hasher", hasher)
    ref = await start(client, form)
    token = await authorize(client, ref, inbox)
    assert (await client.post(COMPLETE, json=credentials(ref, secrets.token_urlsafe(32)))).status_code == 400
    hasher.hash.assert_not_called()

    def slow_hash(value):
        clock(600)
        return PasswordHasher().hash(value)

    hasher.hash.side_effect = slow_hash
    assert (await client.post(COMPLETE, json=credentials(ref, token))).status_code == 400
    hasher.hash.assert_called_once()
    with sessions() as db:
        assert db.query(User).one().password_hash is None


@pytest.mark.parametrize("changes", [
    {"password": "1234567890" * 2}, {"password": "short"}, {"password": " " * 15}, {"password": "a" * 20},
    {"password": "a1" * 65}, {"confirm_password": secrets.token_urlsafe(24)},
    {"registration_token": "invalid"}, {"registration_token": None},
])
async def test_completion_validation_does_not_consume_or_echo(client, form, inbox, caplog, changes):
    ref = await start(client, form)
    data = credentials(ref, await authorize(client, ref, inbox))
    invalid = data | changes
    if "password" in changes:
        invalid["confirm_password"] = invalid["password"]
    response = await client.post(COMPLETE, json=invalid)
    assert response.status_code == 422 and set(response.json()) == {"message"}
    for key in ["password", "confirm_password", "registration_token"]:
        if invalid[key]:
            assert invalid[key] not in response.text + caplog.text
    assert (await client.post(COMPLETE, json=data)).status_code == 200


async def test_cooldown_replacement_and_leading_zero(client, form, clock, inbox, monkeypatch, sessions):
    numbers = iter([1, 1, 2])
    monkeypatch.setattr(registration.secrets, "randbelow", lambda _: next(numbers))
    ref = await start(client, form)
    old = read_code(inbox)
    assert old == "000001"
    clock(59)
    assert (await client.post(RESEND, json=ref)).status_code == 202
    assert inbox.take() is None
    clock(1)
    assert (await client.post(RESEND, json=ref)).status_code == 202
    code = read_code(inbox)
    assert code != old
    assert (await verify(client, ref, old)).status_code == 400
    assert (await verify(client, ref, code)).status_code == 200
    with sessions() as db:
        assert db.query(EmailChallenge).filter(EmailChallenge.invalidated_at.is_not(None)).count() == 1


async def test_attempt_limit_and_account_verify_limit(client, form, clock, inbox, sessions):
    ref = await start(client, form)
    for _ in range(3):
        code = read_code(inbox)
        wrong = f"{(int(code) + 1) % 1000000:06}"
        for _ in range(5):
            assert (await verify(client, ref, wrong)).status_code == 400
        assert (await verify(client, ref, code)).status_code == 400
        clock(60)
        await client.post(RESEND, json=ref)
    # The fourth challenge is fresh, but the account has exhausted its hourly budget.
    assert (await verify(client, ref, read_code(inbox))).status_code == 400
    with sessions() as db:
        assert db.query(User).one().status == "pending"
        assert db.query(EmailChallenge).filter_by(attempt_count=5).count() == 3


async def test_account_send_limit_and_recovery(client, form, inbox, clock):
    ref = await start(client, form)
    for _ in range(5):
        read_code(inbox)
        clock(60)
        assert (await client.post(RESEND, json=ref)).status_code == 202
    assert inbox.take() is None
    clock(3600)
    await client.post(RESEND, json=ref)
    assert (await verify(client, ref, read_code(inbox))).status_code == 200


@pytest.mark.parametrize("path", [RESEND, VERIFY, COMPLETE])
async def test_ip_limit_covers_multiple_addresses(client, path, clock, monkeypatch):
    monkeypatch.setattr(registration, "SEND_IP_LIMIT", 2)
    monkeypatch.setattr(registration, "VERIFY_IP_LIMIT", 2)
    monkeypatch.setattr(registration, "COMPLETE_IP_LIMIT", 2)
    for index, expected in enumerate([202 if path == RESEND else 400] * 2 + [429]):
        data = {"registration_id": str(uuid4()), "email": f"case{index}@example.org"}
        if path == VERIFY:
            data["otp"] = "000000"
        elif path == COMPLETE:
            data = credentials(data, secrets.token_urlsafe(32))
        response = await client.post(path, json=data, headers={"X-Forwarded-For": f"192.0.2.{index}"})
        assert response.status_code == expected
    clock(3600)
    assert (await client.post(path, json=data)).status_code != 429


async def test_delivery_failure_is_private_and_recoverable(client, form, clock, application, sessions, inbox, caplog):
    mailer = Mock()
    mailer.send.side_effect = RuntimeError("private SMTP details")
    application.state.mailer = mailer
    ref = await start(client, form)
    mailer.send.assert_called_once()
    assert "private SMTP details" not in caplog.text
    assert "delivery failed" in caplog.text
    with sessions() as db:
        assert db.query(User).one().email_verified_at is None
    application.state.mailer = inbox
    clock(60)
    await client.post(RESEND, json=ref)
    assert (await verify(client, ref, read_code(inbox))).status_code == 200


async def test_expenses_unchanged(client, sessions, form, inbox):
    with sessions.begin() as db:
        db.execute(text("""INSERT INTO expenses
            (id, description, category, net_amount, vat_rate, vat_amount, vat_known, gross_amount, created_at)
            VALUES (17, 'Example', 'Other', 100, 0.19, 19, 1, 119, '2024-01-01 10:11:12')"""))
        before = db.execute(text("SELECT * FROM expenses")).all()
    ref = await start(client, form)
    token = await authorize(client, ref, inbox)
    assert (await client.post(COMPLETE, json=credentials(ref, token))).status_code == 200
    with sessions() as db:
        assert db.execute(text("SELECT * FROM expenses")).all() == before


async def test_key_required_before_writing(client, sessions, form, inbox, monkeypatch):
    from app.core.config import Settings

    monkeypatch.setattr("app.routers.auth.settings", Settings(app_env="test"))
    assert (await client.post(REGISTER, json=form)).status_code == 503
    assert inbox.take() is None
    with sessions() as db:
        assert db.query(User).count() == 0


async def test_expired_pending_attempt_cannot_resend(client, form, clock, inbox, sessions):
    ref = await start(client, form)
    code = read_code(inbox)
    clock(24 * 3600)
    assert (await client.post(RESEND, json=ref)).status_code == 202
    assert inbox.take() is None
    assert (await verify(client, ref, code)).status_code == 400
    with sessions() as db:
        assert db.query(PendingRegistration).count() == 0
        assert db.query(User).one().password_hash is None


async def test_hmac_key_and_challenge_binding(client, form, sessions, inbox):
    from app.core.config import settings

    await start(client, form)
    code = read_code(inbox)
    with sessions() as db:
        challenge = db.query(EmailChallenge).one()
        key = bytes.fromhex(settings.otp_hmac_secret.get_secret_value())
        service = registration.RegistrationService(db, key, "test")
        wrong_key = registration.RegistrationService(db, secrets.token_bytes(32), "test")
        assert service._code_digest(challenge.id, code) == challenge.code_digest
        assert wrong_key._code_digest(challenge.id, code) != challenge.code_digest
        assert service._code_digest(uuid4(), code) != challenge.code_digest


async def test_password_cannot_be_submitted_via_resend_or_verification(client, form, inbox, caplog):
    ref = await start(client, form)
    code = read_code(inbox)
    password = secrets.token_urlsafe(24)
    for endpoint, body in [(RESEND, ref), (VERIFY, ref | {"otp": code})]:
        response = await client.post(endpoint, json=body | {"password": password})
        assert response.status_code == 422
        assert password not in response.text and code not in response.text
    assert (await verify(client, ref, code)).status_code == 200
    assert password not in caplog.text and code not in caplog.text


async def test_completion_requires_all_fields(client, form, inbox, sessions):
    ref = await start(client, form)
    data = credentials(ref, await authorize(client, ref, inbox))
    for missing in data:
        body = {k: v for k, v in data.items() if k != missing}
        response = await client.post(COMPLETE, json=body)
        assert response.status_code == 422
        assert set(response.json()) == {"message"}
    with sessions() as db:
        assert db.query(User).one().password_hash is None
    assert (await client.post(COMPLETE, json=data)).status_code == 200


async def test_registration_token_digest_binds_proof_to_attempt_and_user(client, form, inbox, sessions):
    from app.core.config import settings
    from app.registration_schemas import RegistrationReference

    ref = await start(client, form)
    token = await authorize(client, ref, inbox)
    with sessions() as db:
        pending = db.query(PendingRegistration).one()
        key = bytes.fromhex(settings.otp_hmac_secret.get_secret_value())
        service = registration.RegistrationService(db, key, "test")
        reference = RegistrationReference(**ref)
        digest = pending.authorization_digest
        assert service._authorization_digest(reference, pending.user_id, token) == digest
        assert service._authorization_digest(reference, uuid4(), token) != digest
        for changes in [{"email": "other@example.org"}, {"registration_id": str(uuid4())}]:
            other = RegistrationReference(**(ref | changes))
            assert service._authorization_digest(other, pending.user_id, token) != digest


async def test_verification_first_through_logout(browser, csrf, sessions, form, inbox):
    ref = await start(browser, form)
    grant = await authorize(browser, ref, inbox)
    data = credentials(ref, grant)
    login = dict(email=form["email"].lower(), password=data["password"])
    proof = await csrf(browser)
    # A verified email alone cannot start a session.
    assert (await browser.post("/auth/login", headers=proof, json=login)).status_code == 401
    assert (await browser.post(COMPLETE, json=data)).status_code == 200
    assert (await browser.get("/auth/me")).status_code == 401
    assert (await browser.post("/auth/login", headers=proof, json=login)).status_code == 200
    me = (await browser.get("/auth/me")).json()
    assert me["email"] == "Sam@example.org" and me["first_name"] == "Sam" and me["email_verified"]
    assert (await browser.post("/auth/logout", headers=await csrf(browser))).status_code == 204
    assert (await browser.get("/auth/me")).status_code == 401
    with sessions() as db:
        assert db.query(Session).one().revoked_at is not None
        assert not db.query(PendingRegistration).count()


@pytest.mark.parametrize("environment, minimum", [("development", 8), ("production", 15)])
async def test_environment_password_policy_at_completion(
    client, form, inbox, sessions, monkeypatch, caplog, environment, minimum
):
    from app.services import passwords

    # Only switch the policy. Keep the database, mailer and entire HTTP fixture in test mode.
    monkeypatch.setattr(passwords, "settings", passwords.settings.model_copy(update={"app_env": environment}))
    reference = await start(client, form)
    grant = await authorize(client, reference, inbox)
    candidate = "918204756381059"
    for rejected, expected in (
        (candidate[:minimum - 1], f"Use {minimum}–128 characters."),
        ("123456789" + "0" * 8, "too common or predictable"),
    ):
        result = await client.post(COMPLETE, json=credentials(reference, grant, rejected))
        assert result.status_code == 422 and expected in result.json()["message"]
        assert rejected not in result.text + caplog.text and grant not in result.text + caplog.text

    # Rejections leave the authorization available for the corrected submission.
    accepted = candidate[:minimum]
    result = await client.post(COMPLETE, json=credentials(reference, grant, accepted))
    assert result.status_code == 200 and not result.cookies
    assert accepted not in result.text + caplog.text
    with sessions() as db:
        user = db.query(User).one()
        assert user.status == "active" and user.password_hash.startswith("$argon2id$")
        assert PasswordHasher().verify(user.password_hash, accepted)
        assert not db.query(PendingRegistration).count() and not db.query(Session).count()
