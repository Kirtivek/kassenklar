import httpx
import pytest
from alembic.config import Config
from sqlalchemy.orm import sessionmaker

from app.core.config import PROJECT_ROOT, settings
from app.database import Base, create_db_engine, get_db
from app.main import create_app


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def sessions():
    if settings.app_env != "test":
        pytest.fail("Test configuration was not loaded")
    engine = create_db_engine(settings)
    try:
        if engine.url.database != ":memory:":
            pytest.fail("Refusing to initialize a file-backed test database")
        Base.metadata.create_all(engine)
        yield sessionmaker(bind=engine, autoflush=False)
    finally:
        engine.dispose()


@pytest.fixture
def application(sessions):
    app = create_app()

    def test_db():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    return app


@pytest.fixture
async def client(application):
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as test_client:
        yield test_client


@pytest.fixture
def migration():
    engine = create_db_engine(settings)
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    try:
        with engine.connect() as connection:
            config.attributes["connection"] = connection
            yield config, connection
    finally:
        engine.dispose()
