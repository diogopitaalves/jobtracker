from collections.abc import Generator
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.analysis import JobAnalysis, get_llm_client, load_profile
from app.main import app
from app.models import JobFit

FAKE_PROFILE = "Skills: Python, SQL, Git"

FAKE_JOB_AD = (
    "Acme Corp is hiring a Junior Python Developer in Lisbon (hybrid). "
    "Requirements: Python, FastAPI, SQL. Nice to have: Docker."
)

FAKE_ANALYSIS = JobAnalysis(
    company="Acme Corp",
    role="Junior Python Developer",
    location="Lisbon (hybrid)",
    required_skills=["Python", "FastAPI", "SQL"],
    nice_to_have_skills=["Docker"],
    years_of_experience=None,
    matching_skills=["Python", "SQL"],
    missing_skills=["FastAPI"],
    fit=JobFit.PARTIAL_FIT,
    fit_reason="Meets Python and SQL but lacks FastAPI.",
    summary="Good fit: the candidate meets most mandatory requirements.",
)


class FakeMessages:
    """Stands in for client.messages: records calls, returns a canned response."""

    def __init__(self, response: SimpleNamespace):
        self.response = response
        self.calls: list[dict] = []

    def parse(self, **kwargs) -> SimpleNamespace:
        self.calls.append(kwargs)
        return self.response


class FakeLLMClient:
    """Stands in for anthropic.Anthropic. No network, no cost."""

    def __init__(self, stop_reason: str = "end_turn", parsed_output=FAKE_ANALYSIS):
        response = SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed_output)
        self.messages = FakeMessages(response)


@pytest.fixture
def fake_llm() -> Generator[FakeLLMClient, None, None]:
    """Replace the real LLM client and profile with fakes for one test."""
    fake = FakeLLMClient()
    app.dependency_overrides[get_llm_client] = lambda: fake
    app.dependency_overrides[load_profile] = lambda: FAKE_PROFILE
    yield fake
    app.dependency_overrides.clear()


def test_analyze_returns_structured_analysis(fake_llm: FakeLLMClient):
    response = TestClient(app).post("/analyze", json={"job_ad": FAKE_JOB_AD})

    assert response.status_code == 200
    data = response.json()
    assert data["company"] == "Acme Corp"
    assert data["missing_skills"] == ["FastAPI"]
    assert data["fit"] == "partial_fit"


def test_analyze_sends_job_ad_profile_and_schema(fake_llm: FakeLLMClient):
    TestClient(app).post("/analyze", json={"job_ad": FAKE_JOB_AD})

    assert len(fake_llm.messages.calls) == 1
    call = fake_llm.messages.calls[0]
    user_message = call["messages"][0]["content"]
    assert FAKE_JOB_AD in user_message
    assert FAKE_PROFILE in user_message
    assert call["output_format"] is JobAnalysis


def test_analyze_rejects_short_job_ad_without_calling_llm(fake_llm: FakeLLMClient):
    response = TestClient(app).post("/analyze", json={"job_ad": "too short"})

    assert response.status_code == 422
    assert fake_llm.messages.calls == []


def test_analyze_returns_502_when_model_does_not_finish(fake_llm: FakeLLMClient):
    fake_llm.messages.response = SimpleNamespace(stop_reason="refusal", parsed_output=None)

    response = TestClient(app).post("/analyze", json={"job_ad": FAKE_JOB_AD})

    assert response.status_code == 502
    assert "refusal" in response.json()["detail"]
