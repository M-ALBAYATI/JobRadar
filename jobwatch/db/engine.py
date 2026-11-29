from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine

from jobwatch.config import get_settings


def make_engine(db_path: Path) -> Engine:
    engine = create_engine(f"sqlite:///{Path(db_path).as_posix()}")

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = make_engine(get_settings().db_path)
    return _engine
