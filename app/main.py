from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import anthropic
from fastapi import Depends, FastAPI, HTTPException
from sqlmodel import Session, col, select

from app.analysis import (
    AnalysisDetail,
    AnalysisError,
    AnalysisPublic,
    AnalysisUpdate,
    JobAnalysisRequest,
    analyze_job_ad,
    get_llm_client,
    load_profile,
)
from app.database import get_session, run_migrations
from app.models import (
    Analysis,
    Application,
    ApplicationCreate,
    ApplicationPublic,
    ApplicationStatus,
    ApplicationUpdate,
    JobFit,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Run setup code once when the app starts."""
    run_migrations()
    yield


app = FastAPI(
    title="JobTracker",
    description="Track job applications and analyze job ads with an LLM.",
    version="0.1.0",
    lifespan=lifespan,
)

# Any endpoint that declares a parameter of this type gets a fresh session.
SessionDep = Annotated[Session, Depends(get_session)]
# Same idea for the LLM client and the profile, so tests can swap in fakes.
LLMClientDep = Annotated[anthropic.Anthropic, Depends(get_llm_client)]
ProfileDep = Annotated[str, Depends(load_profile)]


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
    """List job applications, most recent first, optionally filtered by status."""
    statement = select(Application).order_by(
        col(Application.applied_on).desc(), col(Application.id).desc()
    )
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


@app.post("/analyze", response_model=AnalysisPublic, status_code=201)
def analyze_job(
    request: JobAnalysisRequest, client: LLMClientDep, profile: ProfileDep, session: SessionDep
):
    """Analyze a job ad with the LLM, compare it with the profile and save the result."""
    try:
        result = analyze_job_ad(client, request.job_ad, profile)
    except (AnalysisError, anthropic.APIError) as error:
        raise HTTPException(status_code=502, detail=f"LLM analysis failed: {error}") from error

    analysis = Analysis(**result.model_dump(), job_ad=request.job_ad)
    session.add(analysis)
    session.commit()
    session.refresh(analysis)
    return analysis


@app.get("/analyses", response_model=list[AnalysisPublic])
def list_analyses(session: SessionDep, fit: JobFit | None = None):
    """List saved analyses, most recent first, optionally filtered by fit verdict."""
    statement = select(Analysis).order_by(col(Analysis.id).desc())
    if fit is not None:
        statement = statement.where(Analysis.fit == fit)
    return session.exec(statement).all()


def get_analysis_or_404(session: Session, analysis_id: int) -> Analysis:
    """Fetch an analysis by id or stop the request with a 404 error."""
    analysis = session.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return analysis


@app.get("/analyses/{analysis_id}", response_model=AnalysisDetail)
def read_analysis(analysis_id: int, session: SessionDep):
    """Get one saved analysis, including the original job ad text."""
    return get_analysis_or_404(session, analysis_id)


@app.patch("/analyses/{analysis_id}", response_model=AnalysisPublic)
def update_analysis(analysis_id: int, changes: AnalysisUpdate, session: SessionDep):
    """Correct a saved analysis (e.g. override the fit verdict). Only sent fields change."""
    analysis = get_analysis_or_404(session, analysis_id)
    analysis.sqlmodel_update(changes.model_dump(exclude_unset=True))
    session.add(analysis)
    session.commit()
    session.refresh(analysis)
    return analysis


@app.delete("/analyses/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: int, session: SessionDep) -> None:
    """Delete a saved analysis."""
    analysis = get_analysis_or_404(session, analysis_id)
    session.delete(analysis)
    session.commit()
