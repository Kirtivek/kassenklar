import sqlite3

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine

from app.core.config import PROJECT_ROOT, Settings, load_settings
from app.database import engine


def test_database_settings(monkeypatch):
    assert Settings().sqlite_url().database == str(PROJECT_ROOT / "kassenklar.db")
    assert engine.url.database == ":memory:"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///anything.db")
    assert load_settings().sqlite_url().database == ":memory:"
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA database_list").one()[2] == ""


def test_file_connections_are_blocked(tmp_path):
    path = tmp_path / "forbidden.db"
    with pytest.raises(RuntimeError, match="in-memory"):
        sqlite3.connect(path)
    with pytest.raises(RuntimeError, match="in-memory"):
        create_engine(f"sqlite:///{path}").connect()
    assert not path.exists()


def test_frontend_origin(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://example.test/")
    assert load_settings().frontend_origin == "https://example.test"
    with pytest.raises(ValidationError):
        Settings(frontend_origin="https://example.test/path")


def test_env_file_and_shell_precedence(tmp_path, monkeypatch):
    monkeypatch.setattr("app.core.config.PROJECT_ROOT", tmp_path)
    (tmp_path / ".env").write_text(
        "DATABASE_URL=sqlite:///sample.db\nFRONTEND_ORIGIN=https://example.test\n"
    )
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("DATABASE_URL")
    config = load_settings()
    assert config.sqlite_url().database == str(tmp_path / "sample.db")
    assert config.frontend_origin == "http://localhost:5173"


@pytest.mark.anyio
async def test_existing_api_contract(client):
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert {path: set(methods) for path, methods in paths.items()} == {
        "/": {"get"},
        "/health": {"get"},
        "/auth/me": {"get"},
        "/auth/reauthenticate": {"post"},
        "/auth/logout": {"post"},
        "/auth/logout-all": {"post"},
        "/auth/login": {"post"},
        "/auth/csrf": {"get"},
        "/auth/register": {"post"},
        "/auth/complete-registration": {"post"},
        "/auth/verify-email": {"post"},
        "/auth/resend-verification": {"post"},
        "/expenses": {"get", "post"},
        "/expenses/{expense_id}": {"put", "delete"},
        "/analytics/summary": {"get"},
        "/analytics/monthly-spending": {"get"},
        "/analytics/category-spending": {"get"},
    }


@pytest.mark.anyio
async def test_public_routes_and_cors(client):
    assert (await client.get("/")).json()["status"] == "Application is running"
    assert (await client.get("/health")).json() == {"status": "healthy"}
    origin = "http://localhost:5173"
    response = await client.options("/expenses", headers={
        "Origin": origin, "Access-Control-Request-Method": "POST",
    })
    assert response.headers["access-control-allow-origin"] == origin
    assert response.headers["access-control-allow-credentials"] == "true"
    assert "access-control-allow-origin" not in (await client.get(
        "/health", headers={"Origin": "https://other.example"}
    )).headers
