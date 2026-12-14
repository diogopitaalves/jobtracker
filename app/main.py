from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from sqlmodel import Session, select

from app.database import create_db_and_tables, get_session
from app.models import (
    Application,
    ApplicationCreate,
    ApplicationPublic,
    ApplicationStatus,
    ApplicationUpdate,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Run setup code once when the app starts."""
    create_db_and_tables()
    yield


app = FastAPI(
    title="JobTracker",
    description="Track job applications and analyze job ads with an LLM.",
    version="0.1.0",
    lifespan=lifespan,
)

# Any endpoint that declares a parameter of this type gets a fresh session.
SessionDep = Annotated[Session, Depends(get_session)]


@app.get("/health")
def health() -> dict[str, str]:
    """Simple liveness check used to confirm the API is running."""
    return {"status": "healthy"}


@app.post("/applications", response_model=ApplicationPublic, status_code=201)
def create_application(application: ApplicationCreate, session: SessionDep):
    """Create a new job application."""
    db_application = Application.model_validate(application)
    session.add(db_application)
    session.commit()
    session.refresh(db_application)
    return db_application


@app.get("/applications", response_model=list[ApplicationPublic])
def list_applications(session: SessionDep, status: ApplicationStatus | None = None):
    """List job applications, optionally filtered by status."""
    statement = select(Application)
    if status is not None:
        statement = statement.where(Application.status == status)
    return session.exec(statement).all()


def get_application_or_404(session: Session, application_id: int) -> Application:
    """Fetch an application by id or stop the request with a 404 error."""
    application = session.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return application


@app.get("/applications/{application_id}", response_model=ApplicationPublic)
def read_application(application_id: int, session: SessionDep):
    """Get a single job application by id."""
    return get_application_or_404(session, application_id)


@app.patch("/applications/{application_id}", response_model=ApplicationPublic)
def update_application(
    application_id: int, changes: ApplicationUpdate, session: SessionDep
):
    """Update only the fields sent by the client."""
    application = get_application_or_404(session, application_id)
    update_data = changes.model_dump(exclude_unset=True)
    application.sqlmodel_update(update_data)
    session.add(application)
    session.commit()
    session.refresh(application)
    return application


@app.delete("/applications/{application_id}", status_code=204)
def delete_application(application_id: int, session: SessionDep) -> None:
    """Delete a job application."""
    application = get_application_or_404(session, application_id)
    session.delete(application)
    session.commit()
