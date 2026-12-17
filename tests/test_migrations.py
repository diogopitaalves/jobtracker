from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from app.database import run_migrations


def test_migrations_match_the_models(tmp_path: Path):
    """Applying every migration to an empty database must give exactly the models' schema.

    Fails if someone changes a model and forgets to create a migration.
    """
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{tmp_path / 'test.db'}")

    command.upgrade(config, "head")
    command.check(config)  # raises if the models and the database differ


def test_run_migrations_creates_the_tables(tmp_path: Path):
    url = f"sqlite:///{tmp_path / 'test.db'}"

    run_migrations(url)

    tables = set(inspect(create_engine(url)).get_table_names())
    assert {"application", "analysis", "alembic_version"} <= tables
