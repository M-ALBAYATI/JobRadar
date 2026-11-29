import pytest
from sqlalchemy.orm import Session

from jobwatch.config import get_settings
from jobwatch.connectors.base import CrawlContext
from jobwatch.core.polite_client import PoliteClient
from jobwatch.db.engine import make_engine
from jobwatch.db.fts import ensure_fts
from jobwatch.db.models import Base


@pytest.fixture
def engine(tmp_path):
    eng = make_engine(tmp_path / "test.db")
    Base.metadata.create_all(eng)
    ensure_fts(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture
async def ctx():
    async with PoliteClient(get_settings(), default_rate=100.0) as client:
        yield CrawlContext(client=client, settings=get_settings())
