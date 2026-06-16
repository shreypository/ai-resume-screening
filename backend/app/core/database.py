"""SQLAlchemy engine, session, and Base."""
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

_settings = get_settings()
engine = create_engine(
    _settings.database_url, pool_pre_ping=True, echo=_settings.sql_echo
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_db_connection() -> None:
    """Verify connectivity by executing a trivial query.

    Raises if the database is unreachable or the query fails.
    """
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
