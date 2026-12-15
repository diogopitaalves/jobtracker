"""MCP server exposing the JobTracker API as tools for an AI assistant.

It is a thin adapter: every tool calls the REST API over HTTP, so all
validation and business logic stay in one place (the FastAPI app).
Run it with: python -m app.mcp_server
"""

from datetime import date
from typing import Any

import httpx
from mcp.server import MCPServer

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

    applied_on defaults to today. cv_used is a label for the CV version sent.
    """
    payload = {"company": company, "role": role, "location": location,
               "cv_used": cv_used, "notes": notes}
    if applied_on is not None:
        payload["applied_on"] = applied_on.isoformat()
    return ApplicationPublic.model_validate(call_api("POST", "/applications", json=payload))


@mcp.tool()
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
def analyze_job(job_ad: str) -> JobAnalysis:
    """Analyze a job ad with an LLM and compare it with the user's profile.

    Returns company, role, required and nice-to-have skills, and which
    requirements the user meets or misses. Each call costs a small amount of
    API credit, so only use it when the user asks to analyze a job ad.
    """
    return JobAnalysis.model_validate(call_api("POST", "/analyze", json={"job_ad": job_ad}))


if __name__ == "__main__":
    mcp.run()  # stdio transport: the AI client talks to this process via stdin/stdout
