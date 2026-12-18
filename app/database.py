from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, settings


def create_db_engine(config: Settings):
    url = config.sqlite_url()
    # FastAPI worker threads must share the same in-memory database during a test.
    options = {"poolclass": StaticPool} if url.database == ":memory:" else {}
    db_engine = create_engine(url, connect_args={"check_same_thread": False}, **options)

    @event.listens_for(db_engine, "connect")
    def enable_foreign_keys(connection, _record):
        # SQLite ignores this pragma inside an open transaction.
        previous = connection.autocommit
        connection.autocommit = True
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            if connection.execute("PRAGMA foreign_keys").fetchone() != (1,):
                raise RuntimeError("SQLite foreign key enforcement is required")
        finally:
            connection.autocommit = previous

    return db_engine


# Keep the existing engine and Base imports available to the standalone scripts.
engine = create_db_engine(settings)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    with SessionLocal() as db:
        yield db
