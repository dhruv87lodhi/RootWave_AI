import pytest

from app.db.database import Base, engine
import app.db.models  # noqa: F401  (registers the tables)


@pytest.fixture(scope="session", autouse=True)
def create_tables():
    Base.metadata.create_all(bind=engine)
    yield