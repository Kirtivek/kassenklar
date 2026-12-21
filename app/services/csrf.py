"""Signed, expiring CSRF proofs bound to a pre-login cookie or a live session digest."""
import hmac
import re
import secrets
from dataclasses import dataclass
from ipaddress import ip_address

from fastapi import Request

from app.core.config import Settings
from app.services.diagnostics import CsrfFailure
from app.services.security import Unavailable
from app.services.sessions import OPAQUE, lookup

LIFETIME = 900
_PATTERN = re.compile(r"([0-9]{1,12})\.([0-9a-f]{32})\.([0-9a-f]{64})")


class Forbidden(Exception):
    def __init__(self, reason: CsrfFailure):
        super().__init__()
        self.reason = reason


def _loopback(host):
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


@dataclass(frozen=True, repr=False)
class Browser:
    key: bytes
    csrf_key: bytes
    ip: str
    secure: bool
    session_name: str
    preauth_name: str
    token: str | None
    preauth: str | None

    @classmethod
    def from_request(cls, request: Request):
        config: Settings = request.app.state.session_settings
        prod = config.app_env == "production"
        secure = request.url.scheme == "https"
        ip = request.client.host if request.client else "unknown"
        if not secure and (prod or not _loopback(request.url.hostname) or not _loopback(ip)):
            raise Forbidden(CsrfFailure.TRANSPORT)
        if prod and not all(s.startswith("https://") for s in (config.auth_origin, config.frontend_origin)):
            raise Unavailable
        origins = request.headers.getlist("origin")
        allowed = {config.auth_origin, config.frontend_origin}
        if origins:
            if len(origins) != 1 or origins[0] not in allowed:
                raise Forbidden(CsrfFailure.ORIGIN_MISMATCH)
        elif request.method != "GET" or request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
            raise Forbidden(CsrfFailure.ORIGIN_MISSING)
        if request.method != "GET":
            proofs = request.headers.getlist("x-csrf-token")
            if not proofs:
                raise Forbidden(CsrfFailure.HEADER_MISSING)
            if len(proofs) != 1:
                raise Forbidden(CsrfFailure.HEADER_DUPLICATE)
            media = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if media and media != "application/json":
                raise Forbidden(CsrfFailure.CONTENT_TYPE)
        if not config.session_hmac_secret or not config.csrf_hmac_secret:
            raise Unavailable
        key = bytes.fromhex(config.session_hmac_secret.get_secret_value())
        csrf_key = bytes.fromhex(config.csrf_hmac_secret.get_secret_value())
        if key == csrf_key or (config.otp_hmac_secret and
                               bytes.fromhex(config.otp_hmac_secret.get_secret_value()) in (key, csrf_key)):
            raise Unavailable
        session, preauth = request.app.state.cookie_names
        return cls(key, csrf_key, ip, secure, session, preauth,
                   request.cookies.get(session), request.cookies.get(preauth))

    def current(self, db, now):
        return lookup(db, self.key, self.token, now)

    def set_cookie(self, response, name, value, max_age=None):
        response.set_cookie(name, value, max_age=max_age, path="/", httponly=True,
                            secure=self.secure, samesite="lax")

    def clear(self, response, name):
        response.delete_cookie(name, path="/", httponly=True, secure=self.secure, samesite="lax")

    def authenticated(self, response, token):
        self.clear(response, self.preauth_name)
        self.set_cookie(response, self.session_name, token)

    def _sign(self, payload, session, preauth):
        if session:
            binding = b"session\0" + session.token_digest
        elif preauth and OPAQUE.fullmatch(preauth):
            binding = b"preauth\0" + preauth.encode("ascii")
        elif preauth:
            raise Forbidden(CsrfFailure.COOKIE_INVALID)
        elif self.token:
            raise Forbidden(CsrfFailure.SESSION_INVALID)
        else:
            raise Forbidden(CsrfFailure.COOKIE_MISSING)
        return hmac.digest(self.csrf_key, binding + b"\0" + payload.encode("ascii"), "sha256").hex()

    def issue(self, response, session, now):
        identifier = self.preauth
        if not session:
            if not identifier or not OPAQUE.fullmatch(identifier):
                identifier = secrets.token_urlsafe(32)
            self.set_cookie(response, self.preauth_name, identifier, LIFETIME)
            if self.token:
                self.clear(response, self.session_name)
        payload = f"{int(now.timestamp()) + LIFETIME}.{secrets.token_hex(16)}"
        return payload + "." + self._sign(payload, session, identifier)

    def verify(self, proof, session, now):
        match = _PATTERN.fullmatch(proof or "")
        if not match:
            raise Forbidden(CsrfFailure.FORMAT_INVALID)
        if int(match[1]) <= now.timestamp():
            raise Forbidden(CsrfFailure.EXPIRED)
        expected = self._sign(f"{match[1]}.{match[2]}", session, self.preauth)
        if not hmac.compare_digest(expected, match[3]):
            raise Forbidden(CsrfFailure.SIGNATURE_MISMATCH)
