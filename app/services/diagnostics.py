"""Private, per-application authentication history for local development."""
from collections import Counter, deque
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from threading import Lock
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Never use a request path, supplied request ID or exception text as a history label.
_OPERATIONS = {
    ("POST", "/auth/register"): "register",
    ("POST", "/auth/resend-verification"): "resend-verification",
    ("POST", "/auth/verify-email"): "verify-email",
    ("POST", "/auth/complete-registration"): "complete-registration",
    ("GET", "/auth/csrf"): "csrf",
    ("POST", "/auth/login"): "login",
    ("GET", "/auth/me"): "me",
    ("POST", "/auth/reauthenticate"): "reauthenticate",
    ("POST", "/auth/logout"): "logout",
    ("POST", "/auth/logout-all"): "logout-all",
}
CAPACITY = 100


class CsrfFailure(StrEnum):
    COOKIE_MISSING = "cookie_missing"
    COOKIE_INVALID = "cookie_invalid"
    SESSION_INVALID = "session_invalid"
    HEADER_MISSING = "header_missing"
    HEADER_DUPLICATE = "header_duplicate"
    FORMAT_INVALID = "format_invalid"
    EXPIRED = "expired"
    ORIGIN_MISSING = "origin_missing"
    ORIGIN_MISMATCH = "origin_mismatch"
    SIGNATURE_MISMATCH = "signature_mismatch"
    CONTENT_TYPE = "content_type"
    TRANSPORT = "transport"


class Revocation(StrEnum):
    LOGOUT = "current_device_logout"
    LOGOUT_ALL = "logout_all"
    REAUTH = "reauthentication"
    SWITCH = "account_switch"
    RELOGIN = "same_account_login"
    LIMIT = "session_limit"


@dataclass(frozen=True, slots=True)
class Event:
    timestamp: datetime
    request_id: str
    operation: str
    status: int
    csrf_failure: CsrfFailure | None
    revocations: tuple[tuple[Revocation, int], ...]


class History:
    def __init__(self):
        self._entries: deque[Event] = deque(maxlen=CAPACITY)
        self._lock = Lock()

    def append(self, event: Event):
        with self._lock:
            self._entries.append(event)

    def snapshot(self) -> tuple[Event, ...]:
        with self._lock:
            return tuple(self._entries)


@dataclass(slots=True)
class _Outcome:
    csrf_failure: CsrfFailure | None = None
    revocations: tuple[tuple[Revocation, int], ...] = ()


# FastAPI propagates this request context to its synchronous worker threads.
_current: ContextVar[_Outcome | None] = ContextVar("auth_outcome", default=None)


def csrf_failed(reason: CsrfFailure):
    outcome = _current.get()
    if outcome is not None:
        outcome.csrf_failure = reason


@contextmanager
def revocation_summary():
    """Enter before the write context so rollback or a failed commit discards counts."""
    outcome = _current.get()
    if outcome is None:
        yield None
        return
    changes = Counter()
    yield changes
    outcome.revocations = tuple(changes.items())


class AuthenticationDiagnostics:
    """Installed only in development. Observe the response status without reading bodies."""

    def __init__(self, app: ASGIApp, history: History):
        self.app = app
        self.history = history

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        operation = _OPERATIONS.get((scope.get("method"), scope.get("path")))
        if scope["type"] != "http" or operation is None:
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex[:16]
        outcome = _Outcome()
        marker = _current.set(outcome)

        started = False

        def record(status: int):
            self.history.append(Event(datetime.now(timezone.utc), request_id, operation,
                                      status, outcome.csrf_failure, outcome.revocations))

        async def observe(message: Message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
                record(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, observe)
        except Exception:
            # Starlette's outer error middleware handles failures before response start.
            # Never keep exception details or count a background failure as another request.
            if not started:
                record(500)
            raise
        finally:
            _current.reset(marker)
