from collections.abc import Generator
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlmodel import Session, create_engine

from app.config import DATABASE_URL

# SQLite only allows the thread that created a connection to use it.
# FastAPI may handle a request across threads, so we turn that check off.
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)


ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


def run_migrations(url: str | None = None) -> None:
    """Bring the database schema up to date, like running `alembic upgrade head`.

    Unlike create_all(), this also changes tables that already exist,
    without losing their data. `url` lets tests use another database.
    """
    config = Config(str(ALEMBIC_INI))
    if url is not None:
        config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")


def get_session() -> Generator[Session, None, None]:
    """Yield one database session per request and close it afterwards."""
    with Session(engine) as session:
        yield session
