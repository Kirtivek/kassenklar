"""Install database safeguards before pytest imports any project test modules."""

import sqlite3
import sqlite3.dbapi2
import sys
import secrets

import pytest


def isolate_database():
    if "app.database" in sys.modules or "app.core.config" in sys.modules:
        raise pytest.UsageError("Start pytest in a fresh process before importing app.database")

    guard = pytest.MonkeyPatch()
    guard.setenv("APP_ENV", "test")
    guard.setenv("DATABASE_URL", "sqlite:///:memory:")
    guard.setenv("FRONTEND_ORIGIN", "http://localhost:5173")
    guard.setenv("EMAIL_PROVIDER", "memory")
    guard.setenv("AUTH_ORIGIN", "http://127.0.0.1:8001")
    for purpose in ("OTP", "SESSION", "CSRF"):
        guard.setenv(f"{purpose}_HMAC_SECRET", secrets.token_hex(32))
    for key in ("SMTP_HOST", "SMTP_PORT", "SMTP_TLS", "SMTP_USERNAME", "SMTP_PASSWORD", "EMAIL_FROM"):
        guard.delenv(key, raising=False)

    connect = sqlite3.dbapi2.connect

    def memory_only(database, *args, **kwargs):
        if database != ":memory:":
            raise RuntimeError("Tests may only open in-memory SQLite databases")
        return connect(database, *args, **kwargs)

    # Cover both direct SQLite calls and SQLAlchemy's DB-API driver.
    guard.setattr(sqlite3, "connect", memory_only)
    guard.setattr(sqlite3.dbapi2, "connect", memory_only)
    return guard


# Child conftest modules can be imported before pytest_configure runs.
_guard = isolate_database()


def pytest_configure(config):
    config.add_cleanup(_guard.undo)
