"""Create all tables directly (dev convenience). For production use Alembic.

    python -m app.init_db
"""
from app.core.database import Base, engine
from app.models import db_models  # noqa: F401  (registers tables)


def main() -> None:
    Base.metadata.create_all(bind=engine)
    print("Tables created.")


if __name__ == "__main__":
    main()
