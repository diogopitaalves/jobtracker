from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.database import get_session
from app.main import app


@pytest.fixture
def session() -> Generator[Session, None, None]:
    """A fresh, empty in-memory database for each test."""
    engine = create_engine(
        "sqlite://",  # no file path = in-memory database
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # reuse one connection so the in-memory data survives
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def client(session: Session) -> Generator[TestClient, None, None]:
    """An HTTP client for the app that uses the test database."""
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()
