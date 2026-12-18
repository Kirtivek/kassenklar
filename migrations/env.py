"""Online migrations for isolated SQLite databases only."""

from pathlib import Path

from alembic import context
from alembic.util import CommandError

from app.core.config import PROJECT_ROOT, settings
from app.database import create_db_engine
from app.models import Base, UTCDateTime


def render_item(kind, obj, autogen_context):
    # Revisions must not depend on the current application's Python type adapter.
    if kind == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime()"
    return False


def migrate(connection):
    if connection.dialect.name != "sqlite":
        raise CommandError("Only SQLite migrations are supported")
    if connection.in_transaction():
        raise CommandError("Supply a connection outside a transaction")

    # Explicit BEGIN ensures SQLite DDL and the version marker roll back together.
    with connection.begin():
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        if connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() != 1:
            raise CommandError("SQLite foreign keys must be enabled")
        context.configure(
            connection=connection, target_metadata=Base.metadata,
            transactional_ddl=True, render_item=render_item,
        )
        context.run_migrations()
        if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
            raise CommandError("Foreign key validation failed")


def run():
    if context.is_offline_mode():
        raise CommandError("Schema and ownership checks require a live isolated database")

    supplied = context.config.attributes.get("connection")
    if supplied is not None:
        if supplied.engine.url.database != ":memory:":
            raise CommandError("Only in-memory test connections can be injected")
        migrate(supplied)
        return

    database = settings.sqlite_url().database
    original = PROJECT_ROOT / "kassenklar.db"
    if database != ":memory:":
        target = Path(database).resolve()
        if target == original.resolve() or (
            original.exists() and target.exists() and target.samefile(original)
        ):
            raise CommandError("Refusing to migrate the original kassenklar.db. Use a copy.")

    engine = create_db_engine(settings)
    try:
        with engine.connect() as connection:
            migrate(connection)
    finally:
        engine.dispose()


run()
