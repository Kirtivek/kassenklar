"""Exercise the actual Alembic revisions without allowing file-backed test connections."""

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.util import CommandError
from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT, Settings
from app.models import Base, User
from app.routers.expenses import add_expense, get_expenses
from app.schemas import Expense


def test_upgrade_downgrade_and_model_parity(migration):
    config, conn = migration
    command.upgrade(config, "0001")
    with conn.begin():
        conn.exec_driver_sql(
            """INSERT INTO expenses VALUES
            (7, 'Synthetic', 'Other', 100, 0.19, 19, 119, '2022-01-02 08:04:03', 'Test', 1),
            (12, 'Synthetic', 'Health', 5.42, 0, 0, 5.42, NULL, NULL, 0)"""
        )
        original = conn.exec_driver_sql("SELECT * FROM expenses ORDER BY id").all()
    for _ in range(2):
        command.upgrade(config, "head")
        command.check(config)
        with conn.begin():
            assert set(sa.inspect(conn).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
            assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
            assert conn.exec_driver_sql("SELECT * FROM expenses ORDER BY id").all() == [
                (*row, None) for row in original
            ]
        command.downgrade(config, "0001")
        with conn.begin():
            assert conn.exec_driver_sql("SELECT * FROM expenses ORDER BY id").all() == original
            assert set(sa.inspect(conn).get_table_names()) == {"expenses", "alembic_version"}


def test_legacy_api_still_works_before_migration(migration):
    config, conn = migration
    command.upgrade(config, "0001")
    with Session(conn) as db:
        data = Expense(description="Synthetic", category="Other", total_amount=8)
        result = add_expense(data, db)
        assert get_expenses(db=db)[0]["id"] == result["id"]


def test_rollback_refuses_account_loss(migration):
    config, conn = migration
    command.upgrade(config, "head")
    with Session(conn) as db:
        db.add(User(email="test@example.org", email_normalized="test@example.org"))
        db.commit()
    with pytest.raises(CommandError, match="discard accounts"):
        command.downgrade(config, "0001")
    assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == "0004"
    assert conn.exec_driver_sql("SELECT COUNT(*) FROM users").scalar_one() == 1


def test_failed_upgrade_rolls_back_ddl(migration):
    config, conn = migration
    command.upgrade(config, "0001")
    with conn.begin():
        # Force failure late in the upgrade, after creating the new tables.
        conn.exec_driver_sql("CREATE INDEX ix_expenses_user_created ON expenses(id)")
    with pytest.raises(sa.exc.OperationalError, match="already exists"):
        command.upgrade(config, "head")
    assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == "0001"
    assert set(sa.inspect(conn).get_table_names()) == {"expenses", "alembic_version"}
    assert "user_id" not in {c["name"] for c in sa.inspect(conn).get_columns("expenses")}


def test_reject_incomplete_legacy_schema(migration):
    config, conn = migration
    with conn.begin():
        conn.exec_driver_sql("CREATE TABLE expenses (id INTEGER PRIMARY KEY)")
    with pytest.raises(CommandError, match="Unexpected legacy"):
        command.upgrade(config, "head")
    assert sa.inspect(conn).get_table_names() == ["expenses"]


def test_foreign_keys_on_every_new_connection(migration):
    _, conn = migration
    assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
    conn.rollback()
    conn.invalidate()
    assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1


@pytest.mark.parametrize("filename", ["kassenklar.db", "alias.db", "link.db"])
def test_original_path_guard(tmp_path, monkeypatch, filename):
    # Exercise refusal before opening SQLite, using only fake paths and bytes.
    original = tmp_path / "kassenklar.db"
    original.write_bytes(b"untouched")
    (tmp_path / "alias.db").symlink_to(original)
    (tmp_path / "link.db").hardlink_to(original)
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    monkeypatch.setattr("app.core.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.core.config.settings", Settings(database_url=f"sqlite:///{filename}"))
    with pytest.raises(CommandError, match="Refusing to migrate"):
        command.upgrade(config, "head")
    assert original.read_bytes() == b"untouched"


@pytest.mark.parametrize("legacy", [True, False])
def test_initializer_does_not_create_partial_schema(migration, monkeypatch, legacy):
    import runpy

    config, conn = migration
    if legacy:
        command.upgrade(config, "0001")
    monkeypatch.setattr("app.database.engine", conn.engine)
    runpy.run_path(str(PROJECT_ROOT / "__init__db.py"))
    expected = {"expenses"} if legacy else set(Base.metadata.tables)
    assert set(sa.inspect(conn).get_table_names()) == expected | {"alembic_version"}
    version = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
    assert version == ("0001" if legacy else "0004")


def test_pending_registration_prevents_downgrade(migration):
    from datetime import timedelta
    from uuid import uuid4

    from app.models import PendingRegistration, utc_now

    config, conn = migration
    command.upgrade(config, "0002")
    command.upgrade(config, "head")
    with Session(conn) as db:
        user = User(email="test@example.org", email_normalized="test@example.org")
        db.add(user)
        db.flush()
        db.add(PendingRegistration(
            user_id=user.id, registration_id=uuid4(), expires_at=utc_now() + timedelta(hours=1),
        ))
        db.commit()
    with pytest.raises(CommandError, match="pending registrations"):
        command.downgrade(config, "0002")
    assert conn.exec_driver_sql("SELECT COUNT(*) FROM pending_registrations").scalar_one() == 1


def test_verification_first_upgrade_retires_old_attempts_only(migration):
    from datetime import timedelta
    from uuid import uuid4

    from app.models import EmailChallenge, utc_now

    config, conn = migration
    command.upgrade(config, "0003")
    now = utc_now()
    fixture_hash = "$argon2id$v=19$m=19456,t=2,p=1$c3ludGhldGlj$c3ludGhldGlj"
    with Session(conn) as db:
        user = User(email="pending@example.org", email_normalized="pending@example.org")
        active = User(email="active@example.org", email_normalized="active@example.org",
                      status="active", email_verified_at=now, password_hash=fixture_hash)
        db.add_all([user, active])
        db.flush()
        db.execute(sa.text("""
            INSERT INTO pending_registrations
                (user_id, registration_id, candidate_hash, created_at, expires_at)
            VALUES (:owner, :attempt, :candidate, :created, :expires)
        """), dict(owner=user.id.hex, attempt=uuid4().hex, candidate=fixture_hash,
                   created=now.isoformat(), expires=(now + timedelta(hours=1)).isoformat()))
        for purpose, account in [("registration", user), ("password_reset", active)]:
            db.add(EmailChallenge(
                user_id=account.id, purpose=purpose, target_email_normalized=account.email,
                code_digest=bytes(32), last_sent_at=now, resend_available_at=now + timedelta(minutes=1),
                expires_at=now + timedelta(minutes=5),
            ))
        db.commit()

    command.upgrade(config, "head")
    command.check(config)
    with conn.begin():
        columns = {c["name"] for c in sa.inspect(conn).get_columns("pending_registrations")}
        assert "candidate_hash" not in columns and "authorization_digest" in columns
        assert conn.exec_driver_sql("SELECT count(*) FROM pending_registrations").scalar_one() == 0
        assert conn.exec_driver_sql(
            "SELECT purpose FROM email_challenges WHERE invalidated_at IS NOT NULL"
        ).scalars().all() == ["registration"]
        assert conn.exec_driver_sql("SELECT status, password_hash FROM users ORDER BY status").all() == [
            ("active", fixture_hash), ("pending", None)
        ]
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    command.downgrade(config, "0003")
    with conn.begin():
        assert "candidate_hash" in {c["name"] for c in sa.inspect(conn).get_columns("pending_registrations")}
        assert conn.exec_driver_sql("SELECT count(*) FROM users").scalar_one() == 2
