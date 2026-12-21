"""Shared authentication storage guards and SQLite transaction boundaries."""
from contextlib import contextmanager
from pathlib import Path

from app.core.config import PROJECT_ROOT
from app.models import utc_now


class Unavailable(Exception):
    pass


def require_isolated_database(db):
    database = db.get_bind().engine.url.database
    if database == ":memory:":
        return
    original = PROJECT_ROOT / "kassenklar.db"
    path = Path(database)
    if path.resolve() == original.resolve() or (
        path.exists() and original.exists() and path.samefile(original)
    ):
        raise Unavailable


@contextmanager
def write(db, clock=utc_now):
    with db.begin():
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        yield clock()
