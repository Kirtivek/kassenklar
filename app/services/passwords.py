"""One normalization and bounded Argon2id implementation for all credential flows."""
import re
import secrets
import unicodedata
from contextlib import contextmanager
from itertools import groupby
from pathlib import Path
from threading import BoundedSemaphore

from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import HashingError, InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import settings
from app.services.security import Unavailable

MAX_LENGTH = 128


_hasher = PasswordHasher(type=Type.ID, memory_cost=19456, time_cost=2, parallelism=1)
_slots = BoundedSemaphore(4)
_dummy = _hasher.hash(secrets.token_urlsafe(32))
_blocklist = Path(__file__).with_name("password_blocklist.txt")
_stems = frozenset(
    "".join(line.split()) for line in _blocklist.read_text(encoding="utf-8").splitlines()
    if line and not line.startswith("#")
)
_sequences = ("0123456789", "abcdefghijklmnopqrstuvwxyz", "qwertyuiopasdfghjklzxcvbnm",
              "qwertzuiopasdfghjklyxcvbnm", "azertyuiopqsdfghjklmwxcvbn",
              "1234567890qwertyuiopasdfghjklzxcvbnm", "1qaz2wsx3edc4rfv5tgb6yhn7ujm8ik9ol0p",
              "1q2w3e4r5t6y7u8i9o0p", "qazwsxedcrfvtgbyhnujmikolp", "1357902468",
              "012345678987654321", "".join(str(i) for i in range(100)))
_digit_runs = tuple("".join(str(i) * count for i in range(10)) for count in range(2, 9))
_walks = tuple(direction * (MAX_LENGTH // len(seq) + 2)
               for seq in _sequences + _digit_runs for direction in (seq, seq[::-1]))


class PredictablePassword(ValueError):
    """A creation-only rejection, safe to translate to a public error."""


def minimum_length() -> int:
    # The isolated launcher runs in development. Tests use the same local policy.
    return 8 if settings.app_env in ("development", "test") else 15


def length_message() -> str:
    return f"Use {minimum_length()}–{MAX_LENGTH} characters."


def validate_new_password(value: str) -> str:
    """Check password creation or replacement, returning the exact NFC value to hash."""
    password = normalize(value)
    if not minimum_length() <= len(password) <= MAX_LENGTH:
        raise ValueError(length_message())
    if predictable(password):
        raise PredictablePassword("Choose a more unique passphrase")
    return password


def normalize(value: str) -> str:
    return unicodedata.normalize("NFC", value)


def _pattern(candidate: str) -> bool:
    # Include incomplete final repetitions and sequences that wrap around.
    size = len(candidate)
    return (any(candidate[n:] == candidate[:-n] for n in range(1, size // 2 + 1))
            or any(candidate in walk for walk in _walks))


def _padded_sequence(digits: str) -> bool:
    # Repeated runs can extend the last digit of a walk or add unrelated padding.
    runs = ["".join(group) for _, group in groupby(digits)]
    if len(runs) <= 2:
        return True
    if len(runs) == len(digits):
        return False
    if _pattern("".join(run[0] for run in runs)):
        return True
    starts = (0, len(runs[0])) if len(runs[0]) > 1 else (0,)
    stops = (len(digits), -len(runs[-1])) if len(runs[-1]) > 1 else (len(digits),)
    for start in starts:
        for stop in stops:
            middle = digits[start:stop]
            if len(middle) <= 2 or _pattern(middle):
                return True
    return False


def predictable(value: str) -> bool:
    # Only for new passwords. Never trim, case-fold or strip the secret used by Argon2.
    text = "".join(unicodedata.normalize("NFKC", value).casefold().split())
    if sum(1 for _ in groupby(text)) <= 2:
        return True
    # Compare complete choices, including common number/punctuation padding.
    core = re.sub(r"^[^\w]+|[^\w]+$", "", text)
    stem = re.sub(r"^[\d\W_]+|[\d\W_]+$", "", text)
    compact = "".join(char for char in text if char.isalnum())
    if len(compact) >= 6 and compact.isdecimal():
        compact = "".join(str(unicodedata.decimal(char)) for char in compact)
        if _padded_sequence(compact):
            return True
    if {text, core, stem, compact, re.sub(r"^\d+|\d+$", "", compact)} & _stems:
        return True
    return any(len(candidate) >= 6 and _pattern(candidate)
               for candidate in {text, core, stem, compact})


@contextmanager
def _capacity():
    if not _slots.acquire(timeout=0.25):
        raise Unavailable
    try:
        yield
    except HashingError:
        raise Unavailable from None
    finally:
        _slots.release()


def hash_password(value: str) -> str:
    with _capacity():
        return _hasher.hash(normalize(value))


def verify_password(encoded: str | None, value: str) -> tuple[bool, str | None]:
    """Return a possible upgrade only on a match. Missing/ineligible users do dummy work."""
    with _capacity():
        value = normalize(value)
        try:
            if encoded:
                params = extract_parameters(encoded)
                if (params.type != Type.ID or params.version != 19 or params.memory_cost > 65536
                        or params.time_cost > 6 or params.parallelism > 4):
                    encoded = None
            _hasher.verify(encoded or _dummy, value)
        except VerifyMismatchError:
            return False, None
        except (InvalidHashError, VerificationError, ValueError, OverflowError):
            return False, None
        if not encoded:
            return False, None
        upgrade = (_hasher.check_needs_rehash(encoded) and params.memory_cost <= _hasher.memory_cost
                   and params.time_cost <= _hasher.time_cost and params.parallelism <= _hasher.parallelism)
        return True, _hasher.hash(value) if upgrade else None
