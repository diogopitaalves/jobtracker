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

from app.analysis import JobAnalysis
from app.config import API_URL
from app.models import ApplicationPublic, ApplicationStatus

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
def analyze_job(job_ad: str) -> JobAnalysis:
    """Analyze a job ad with an LLM and compare it with the user's profile.

    Returns company, role, required and nice-to-have skills, and which
    requirements the user meets or misses. Each call costs a small amount of
    API credit, so only use it when the user asks to analyze a job ad.
    """
    return JobAnalysis.model_validate(call_api("POST", "/analyze", json={"job_ad": job_ad}))


if __name__ == "__main__":
    mcp.run()  # stdio transport: the AI client talks to this process via stdin/stdout
