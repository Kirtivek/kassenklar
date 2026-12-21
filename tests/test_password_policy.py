import secrets

import pytest
from argon2 import PasswordHasher

from app.services import passwords
from app.services.security import Unavailable


@pytest.mark.parametrize("value", [
    "1111222233334444", "1234567891011121314", "12345678987654321",
    "123456789012345", "9876543210987654", "Password123456789!",
    "ABcd" * 5, "abc123" * 3, "This is my password", "KassenKlar2026!",
    "correct horse battery staple", "qwertyuiopasdfghjkl", "0123456789012345",
])
def test_predictable(value):
    assert passwords.predictable(value)


def test_policy_is_for_creation_only():
    old = "0123456789" * 2
    assert passwords.verify_password(passwords.hash_password(old), old) == (True, None)
    for value in ("!@#$^%&*()-+=:;?", "91820475638105942", "oak forest flutes glow", "étude 遠い 春 willow tea"):
        assert not passwords.predictable(value)
    encoded = passwords.hash_password(" é" * 10)
    assert passwords.verify_password(encoded, " e\u0301" * 10)[0]
    assert not passwords.verify_password(encoded, (" é" * 10).strip())[0]


def test_upgrade_and_failure():
    value = secrets.token_urlsafe(24)
    old = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(value)
    ok, upgraded = passwords.verify_password(old, value)
    assert ok and passwords.verify_password(upgraded, value) == (True, None)
    for invalid in (None, "malformed", old.replace("8192", "999999999")):
        assert not passwords.verify_password(invalid, value)[0]


def test_capacity_is_shared(monkeypatch):
    from threading import BoundedSemaphore
    monkeypatch.setattr(passwords, "_slots", BoundedSemaphore(0))
    with pytest.raises(Unavailable):
        passwords.hash_password("unused")
    with pytest.raises(Unavailable):
        passwords.verify_password(None, "unused")


@pytest.mark.parametrize("environment, minimum", [
    ("development", 8), ("test", 8), ("production", 15),
])
def test_new_password_boundaries(monkeypatch, environment, minimum):
    monkeypatch.setattr(passwords, "settings", passwords.settings.model_copy(update={"app_env": environment}))
    assert passwords.minimum_length() == minimum
    # Use a non-periodic synthetic string so length is the only rejection criterion.
    sample = "".join(chr(0x4E00 + i) for i in range(129))
    for length in (minimum - 1, 129):
        with pytest.raises(ValueError) as error:
            passwords.validate_new_password(sample[:length])
        assert str(error.value) == f"Use {minimum}–128 characters."
    for length in (minimum, 128):
        assert len(passwords.validate_new_password(sample[:length])) == length


def test_local_creation_and_nfc_length(monkeypatch):
    monkeypatch.setattr(passwords, "settings", passwords.settings.model_copy(update={"app_env": "development"}))
    for candidate in ("91820475", "flintoak", "!@#$^%&*", "a grove!", "e\u0301tudes風雪"):
        normalized = passwords.validate_new_password(candidate)
        assert len(normalized) == 8
    # Two code points collapse into one before applying the length boundary.
    with pytest.raises(ValueError):
        passwords.validate_new_password("e\u0301tudes風")


def test_padded_walks_and_repeated_runs():
    for walk in ("12345678", "98765432", "1234567890", "01234567890123", "12121212"):
        for padding in ("0" * 8, "7" * 8, walk[-1] * 8):
            for choice in (walk + padding, padding + walk, padding + walk + padding):
                with pytest.raises(passwords.PredictablePassword):
                    passwords.validate_new_password(choice)
    for choice in ("11111222", "99998888", "1234" + "0" * 4, "００１２３４５６", "١٢٣٤٥٦٧٨"):
        assert passwords.predictable(choice)


def test_common_choices_and_whole_candidate_matching():
    for choice in ("pAsSwOrD", "pass-word!!", "abcd1234", "1q2w3e4r", "qwerty12",
                   "KassenKlar" + "0" * 6, "abcabcab", "!" * 8, "a" * 7 + "b", "1234-5678"):
        assert passwords.predictable(choice)
    for choice in ("a password manager can store this", "marble 12345678 orchard", "91820475638105942"):
        assert passwords.validate_new_password(choice) == choice


def test_production_login_keeps_older_credentials(monkeypatch):
    from app.auth_schemas import Credential

    monkeypatch.setattr(passwords, "settings", passwords.settings.model_copy(update={"app_env": "production"}))
    for old in ("91820475", "123456789" + "0" * 8):
        encoded = passwords.hash_password(old)
        with pytest.raises(ValueError):
            passwords.validate_new_password(old)
        submitted = Credential(password=old).password.get_secret_value()
        assert passwords.verify_password(encoded, submitted)[0]
