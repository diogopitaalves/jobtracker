from pathlib import Path

from alembic import command
from alembic.config import Config


def test_migrations_match_the_models(tmp_path: Path):
    """Applying every migration to an empty database must give exactly the models' schema.

    Fails if someone changes a model and forgets to create a migration.
    """
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{tmp_path / 'test.db'}")

    command.upgrade(config, "head")
    command.check(config)  # raises if the models and the database differ
