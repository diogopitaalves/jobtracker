"""MCP server exposing the JobTracker API as tools for an AI assistant.

It is a thin adapter: every tool calls the REST API over HTTP, so all
validation and business logic stay in one place (the FastAPI app).
Run it with: python -m app.mcp_server
"""

from datetime import date
from typing import Any

import httpx
from mcp.server import MCPServer
from mcp_types import ToolAnnotations

from app.analysis import AnalysisDetail, AnalysisPublic
from app.config import API_URL
from app.models import ApplicationPublic, ApplicationStatus, JobFit

mcp = MCPServer(
    name="JobTracker",
    instructions=(
        "Tools to track the user's job applications and analyze job ads. "
        "The JobTracker API must be running locally."
    ),
)


# One HTTP client for the whole process. Tests replace it with FastAPI's TestClient.
http_client = httpx.Client(base_url=API_URL, timeout=60)


def call_api(method: str, path: str, json: dict | None = None) -> Any:
    """Send a request to the JobTracker API and return the decoded JSON body."""
    try:
        response = http_client.request(method, path, json=json)
    except httpx.ConnectError as error:
        raise RuntimeError(
            f"Cannot reach the JobTracker API at {API_URL}. "
            "Start it with: fastapi dev app/main.py"
        ) from error

    if response.is_error:
        raise RuntimeError(f"JobTracker API returned {response.status_code}: {response.text}")
    return response.json() if response.content else None


@mcp.tool()
def add_application(
    company: str,
    role: str,
    location: str | None = None,
    applied_on: date | None = None,
    cv_used: str | None = None,
    notes: str | None = None,
) -> ApplicationPublic:
    """Record a new job application. Status starts as 'applied'.

    Call list_applications first: if the same company and role already
    exists, ask the user before adding a duplicate.
    applied_on defaults to today. cv_used is a label for the CV version sent.
    """
    payload = {"company": company, "role": role, "location": location,
               "cv_used": cv_used, "notes": notes}
    if applied_on is not None:
        payload["applied_on"] = applied_on.isoformat()
    return ApplicationPublic.model_validate(call_api("POST", "/applications", json=payload))


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def list_applications(status: ApplicationStatus | None = None) -> list[ApplicationPublic]:
    """List the user's job applications, optionally only those with one status."""
    path = "/applications" if status is None else f"/applications?status={status.value}"
    return [ApplicationPublic.model_validate(item) for item in call_api("GET", path)]


@mcp.tool()
def update_status(application_id: int, status: ApplicationStatus) -> ApplicationPublic:
    """Move an application to a new stage (e.g. interviewing, offer, rejected).

    Use list_applications first to find the application_id.
    """
    data = call_api("PATCH", f"/applications/{application_id}", json={"status": status.value})
    return ApplicationPublic.model_validate(data)


@mcp.tool()
def update_application(
    application_id: int,
    company: str | None = None,
    role: str | None = None,
    location: str | None = None,
    applied_on: date | None = None,
    cv_used: str | None = None,
    notes: str | None = None,
) -> ApplicationPublic:
    """Edit details of an application. Only the fields given are changed.

    To change the stage of an application, use update_status instead.
    """
    changes = {"company": company, "role": role, "location": location,
               "cv_used": cv_used, "notes": notes}
    payload = {field: value for field, value in changes.items() if value is not None}
    if applied_on is not None:
        payload["applied_on"] = applied_on.isoformat()
    if not payload:
        raise ValueError("Give at least one field to change.")
    data = call_api("PATCH", f"/applications/{application_id}", json=payload)
    return ApplicationPublic.model_validate(data)


@mcp.tool(annotations=ToolAnnotations(destructive_hint=True, idempotent_hint=True))
def delete_application(application_id: int) -> str:
    """Permanently delete an application. This cannot be undone.

    Always confirm with the user before calling this tool.
    """
    call_api("DELETE", f"/applications/{application_id}")
    return f"Application {application_id} deleted."


@mcp.tool()
def analyze_job(job_ad: str) -> AnalysisPublic:
    """Analyze a job ad with an LLM, compare it with the user's profile and save it.

    Returns company, role, skills, which requirements the user meets or misses,
    and a fit verdict (good_fit, partial_fit, not_a_fit) with a reason.
    The analysis is saved automatically; it is NOT an application. If the user
    then applies, record it with add_application.
    Each call costs a small amount of API credit, so only use it when the user
    asks to analyze a job ad. Call list_analyses first to avoid analyzing the
    same ad twice.
    """
    return AnalysisPublic.model_validate(call_api("POST", "/analyze", json={"job_ad": job_ad}))


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def list_analyses(fit: JobFit | None = None) -> list[AnalysisPublic]:
    """List job ads the user already analyzed, optionally only those with one fit verdict."""
    path = "/analyses" if fit is None else f"/analyses?fit={fit.value}"
    return [AnalysisPublic.model_validate(item) for item in call_api("GET", path)]


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def get_analysis(analysis_id: int) -> AnalysisDetail:
    """Get one saved analysis, including the original job ad text.

    Use it when the user wants to reread a job ad; list_analyses does not include the text.
    The text is empty for analyses saved before job ads were stored.
    """
    return AnalysisDetail.model_validate(call_api("GET", f"/analyses/{analysis_id}"))


@mcp.tool()
def update_fit(analysis_id: int, fit: JobFit) -> AnalysisPublic:
    """Override the fit verdict of a saved analysis when the user disagrees with it.

    Use list_analyses first to find the analysis_id.
    """
    data = call_api("PATCH", f"/analyses/{analysis_id}", json={"fit": fit.value})
    return AnalysisPublic.model_validate(data)


@mcp.tool()
def update_analysis(
    analysis_id: int,
    company: str | None = None,
    role: str | None = None,
    location: str | None = None,
    fit_reason: str | None = None,
    required_skills: list[str] | None = None,
    nice_to_have_skills: list[str] | None = None,
    matching_skills: list[str] | None = None,
    missing_skills: list[str] | None = None,
) -> AnalysisPublic:
    """Correct details of a saved analysis. Only the fields given are changed.

    A skill list given here replaces the whole saved list, so send the full
    corrected list (e.g. to move a skill from matching_skills to
    missing_skills, send both lists). To change the fit verdict, use
    update_fit instead.
    """
    changes = {"company": company, "role": role, "location": location, "fit_reason": fit_reason,
               "required_skills": required_skills, "nice_to_have_skills": nice_to_have_skills,
               "matching_skills": matching_skills, "missing_skills": missing_skills}
    payload = {field: value for field, value in changes.items() if value is not None}
    if not payload:
        raise ValueError("Give at least one field to change.")
    data = call_api("PATCH", f"/analyses/{analysis_id}", json=payload)
    return AnalysisPublic.model_validate(data)


@mcp.tool(annotations=ToolAnnotations(destructive_hint=True, idempotent_hint=True))
def delete_analysis(analysis_id: int) -> str:
    """Permanently delete a saved analysis. This cannot be undone.

    Always confirm with the user before calling this tool.
    """
    call_api("DELETE", f"/analyses/{analysis_id}")
    return f"Analysis {analysis_id} deleted."


if __name__ == "__main__":
    mcp.run()  # stdio transport: the AI client talks to this process via stdin/stdout
