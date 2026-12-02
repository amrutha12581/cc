"""Fresh database fixtures shared by backend tests."""
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session

from app.models import Base


@pytest.fixture
def fresh_db(tmp_path) -> Iterator[Engine]:
    """Create an isolated, empty SQLite database for one test."""
    database_path = tmp_path / "fresh-test.db"
    engine = create_engine(f"sqlite:///{database_path}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(connection, _record) -> None:  # type: ignore[no-untyped-def]
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def db_session(fresh_db: Engine) -> Iterator[Session]:
    """Yield a session connected to that test's fresh database."""
    with Session(fresh_db) as session:
        yield session
        session.rollback()
