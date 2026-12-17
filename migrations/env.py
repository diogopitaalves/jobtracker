"""Alembic environment: connects to the database and runs the migrations."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool
from sqlmodel import SQLModel

import app.models  # noqa: F401  (registers the tables in SQLModel.metadata)
from app.config import DATABASE_URL

config = context.config

if config.config_file_name is not None:
    # Keep the app's loggers (e.g. uvicorn) working when migrations run at startup
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# The models are the source of truth: autogenerate compares them with the database
target_metadata = SQLModel.metadata


def run_migrations() -> None:
    # Same DATABASE_URL as the app; tests can override it with sqlalchemy.url
    url = config.get_main_option("sqlalchemy.url") or DATABASE_URL
    engine = create_engine(url, poolclass=pool.NullPool)

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # SQLite cannot alter columns in place; batch mode recreates the table safely
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
