from collections.abc import Generator
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import analysis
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


def test_analyze_returns_structured_analysis(client: TestClient, fake_llm: FakeLLMClient):
    response = client.post("/analyze", json={"job_ad": FAKE_JOB_AD})

    assert response.status_code == 201
    data = response.json()
    assert data["company"] == "Acme Corp"
    assert data["missing_skills"] == ["FastAPI"]
    assert data["fit"] == "partial_fit"


def test_analyze_sends_job_ad_profile_and_schema(client: TestClient, fake_llm: FakeLLMClient):
    client.post("/analyze", json={"job_ad": FAKE_JOB_AD})

    assert len(fake_llm.messages.calls) == 1
    call = fake_llm.messages.calls[0]
    user_message = call["messages"][0]["content"]
    assert FAKE_JOB_AD in user_message
    assert FAKE_PROFILE in user_message
    assert call["output_format"] is JobAnalysis


def test_analyze_rejects_short_job_ad_without_calling_llm(client: TestClient, fake_llm: FakeLLMClient):
    response = client.post("/analyze", json={"job_ad": "too short"})

    assert response.status_code == 422
    assert fake_llm.messages.calls == []


def test_analyze_returns_502_when_model_does_not_finish(client: TestClient, fake_llm: FakeLLMClient):
    fake_llm.messages.response = SimpleNamespace(stop_reason="refusal", parsed_output=None)

    response = client.post("/analyze", json={"job_ad": FAKE_JOB_AD})

    assert response.status_code == 502
    assert "refusal" in response.json()["detail"]
    assert client.get("/analyses").json() == []  # nothing saved on failure


def test_analyze_saves_the_analysis(client: TestClient, fake_llm: FakeLLMClient):
    created = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()

    saved = client.get("/analyses").json()

    assert len(saved) == 1
    assert saved[0]["id"] == created["id"]
    assert saved[0]["required_skills"] == ["Python", "FastAPI", "SQL"]
    assert saved[0]["fit"] == "partial_fit"


def test_list_analyses_filters_by_fit(client: TestClient, fake_llm: FakeLLMClient):
    client.post("/analyze", json={"job_ad": FAKE_JOB_AD})
    not_a_fit = FAKE_ANALYSIS.model_copy(update={"fit": JobFit.NOT_A_FIT})
    fake_llm.messages.response = SimpleNamespace(stop_reason="end_turn", parsed_output=not_a_fit)
    client.post("/analyze", json={"job_ad": FAKE_JOB_AD})

    response = client.get("/analyses", params={"fit": "not_a_fit"})

    assert [a["fit"] for a in response.json()] == ["not_a_fit"]


def test_user_can_override_fit(client: TestClient, fake_llm: FakeLLMClient):
    created = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()

    response = client.patch(f"/analyses/{created['id']}", json={"fit": "good_fit"})

    assert response.status_code == 200
    assert response.json()["fit"] == "good_fit"


def test_update_missing_analysis_returns_404(client: TestClient):
    response = client.patch("/analyses/999", json={"fit": "good_fit"})

    assert response.status_code == 404


def test_update_analysis_rejects_unknown_fit(client: TestClient, fake_llm: FakeLLMClient):
    created = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()

    response = client.patch(f"/analyses/{created['id']}", json={"fit": "maybe"})

    assert response.status_code == 422


def test_update_analysis_changes_only_given_fields(client: TestClient, fake_llm: FakeLLMClient):
    created = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()

    response = client.patch(f"/analyses/{created['id']}", json={"role": "Python Developer"})

    assert response.status_code == 200
    assert response.json()["role"] == "Python Developer"
    assert response.json()["company"] == "Acme Corp"
    assert response.json()["fit"] == "partial_fit"


def test_update_analysis_rejects_null_fit(client: TestClient, fake_llm: FakeLLMClient):
    created = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()

    response = client.patch(f"/analyses/{created['id']}", json={"fit": None})

    assert response.status_code == 422


def test_delete_analysis(client: TestClient, fake_llm: FakeLLMClient):
    created = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()

    response = client.delete(f"/analyses/{created['id']}")

    assert response.status_code == 204
    assert client.get("/analyses").json() == []


def test_delete_missing_analysis_returns_404(client: TestClient):
    response = client.delete("/analyses/999")

    assert response.status_code == 404


def test_update_analysis_replaces_skill_lists(client: TestClient, fake_llm: FakeLLMClient):
    created = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()

    response = client.patch(
        f"/analyses/{created['id']}",
        json={"matching_skills": ["Python"], "missing_skills": ["FastAPI", "SQL"]},
    )

    assert response.json()["matching_skills"] == ["Python"]
    assert client.get("/analyses").json()[0]["missing_skills"] == ["FastAPI", "SQL"]


def test_update_analysis_rejects_null_skill_list(client: TestClient, fake_llm: FakeLLMClient):
    created = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()

    response = client.patch(f"/analyses/{created['id']}", json={"missing_skills": None})

    assert response.status_code == 422


def test_list_analyses_most_recent_first(client: TestClient, fake_llm: FakeLLMClient):
    first = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()
    second = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()

    response = client.get("/analyses")

    assert [a["id"] for a in response.json()] == [second["id"], first["id"]]


def test_analyze_returns_clear_error_when_profile_is_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    fake = FakeLLMClient()
    app.dependency_overrides[get_llm_client] = lambda: fake  # real load_profile is used
    monkeypatch.setattr(analysis, "PROFILE_PATH", "does-not-exist.md")

    response = client.post("/analyze", json={"job_ad": FAKE_JOB_AD})

    assert response.status_code == 500
    assert "does-not-exist.md" in response.json()["detail"]
    assert fake.messages.calls == []  # no LLM call, no cost


def test_analysis_keeps_the_job_ad_text(client: TestClient, fake_llm: FakeLLMClient):
    created = client.post("/analyze", json={"job_ad": FAKE_JOB_AD}).json()

    response = client.get(f"/analyses/{created['id']}")

    assert response.status_code == 200
    assert response.json()["job_ad"] == FAKE_JOB_AD


def test_list_analyses_leaves_out_the_job_ad_text(client: TestClient, fake_llm: FakeLLMClient):
    client.post("/analyze", json={"job_ad": FAKE_JOB_AD})

    response = client.get("/analyses")

    assert "job_ad" not in response.json()[0]


def test_read_missing_analysis_returns_404(client: TestClient):
    response = client.get("/analyses/999")

    assert response.status_code == 404


def test_analyze_job_ad_uses_the_configured_model_by_default():
    fake = FakeLLMClient()

    analysis.analyze_job_ad(fake, FAKE_JOB_AD, FAKE_PROFILE)

    assert fake.messages.calls[0]["model"] == analysis.LLM_MODEL


def test_analyze_job_ad_can_use_another_model():
    """The evals compare models by passing one explicitly."""
    fake = FakeLLMClient()

    analysis.analyze_job_ad(fake, FAKE_JOB_AD, FAKE_PROFILE, model="claude-sonnet-5-5")

    assert fake.messages.calls[0]["model"] == "claude-sonnet-5-5"
