import asyncio

import pytest
from fastapi.testclient import TestClient
from mcp import Client

from app import mcp_server
from app.analysis import get_llm_client, load_profile
from tests.test_analysis import FAKE_JOB_AD, FAKE_PROFILE, FakeLLMClient


@pytest.fixture
def api(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Point the MCP server at the in-memory test API instead of localhost."""
    monkeypatch.setattr(mcp_server, "http_client", client)
    return client


def call_tool(name: str, arguments: dict):
    """Call one MCP tool through a real MCP client connected in-process."""

    async def run():
        async with Client(mcp_server.mcp) as mcp_client:
            return await mcp_client.call_tool(name, arguments)

    return asyncio.run(run())


def list_tool_names() -> set[str]:
    async def run():
        async with Client(mcp_server.mcp) as mcp_client:
            result = await mcp_client.list_tools()
            return {tool.name for tool in result.tools}

    return asyncio.run(run())


def test_server_exposes_all_tools():
    assert list_tool_names() == {
        "add_application",
        "list_applications",
        "update_status",
        "update_application",
        "delete_application",
        "analyze_job",
        "list_analyses",
        "get_analysis",
        "update_fit",
        "update_analysis",
        "delete_analysis",
    }


def test_add_then_list_applications(api: TestClient):
    call_tool("add_application", {"company": "Acme Corp", "role": "Junior Dev"})

    result = call_tool("list_applications", {})

    assert not result.is_error
    companies = [a["company"] for a in result.structured_content["result"]]
    assert companies == ["Acme Corp"]


def test_update_status(api: TestClient):
    created = call_tool("add_application", {"company": "Acme Corp", "role": "Junior Dev"})
    application_id = created.structured_content["id"]

    result = call_tool("update_status", {"application_id": application_id, "status": "interviewing"})

    assert result.structured_content["status"] == "interviewing"


def test_update_status_of_missing_application_is_an_error(api: TestClient):
    result = call_tool("update_status", {"application_id": 999, "status": "offer"})

    assert result.is_error


def test_update_application_changes_only_given_fields(api: TestClient):
    created = call_tool("add_application", {"company": "Acme Corp", "role": "Junior Dev"})
    application_id = created.structured_content["id"]

    result = call_tool("update_application", {"application_id": application_id, "notes": "Referral"})

    assert result.structured_content["notes"] == "Referral"
    assert result.structured_content["company"] == "Acme Corp"


def test_update_application_without_fields_is_an_error(api: TestClient):
    created = call_tool("add_application", {"company": "Acme Corp", "role": "Junior Dev"})

    result = call_tool("update_application", {"application_id": created.structured_content["id"]})

    assert result.is_error


def test_delete_application(api: TestClient):
    created = call_tool("add_application", {"company": "Acme Corp", "role": "Junior Dev"})

    call_tool("delete_application", {"application_id": created.structured_content["id"]})

    assert call_tool("list_applications", {}).structured_content["result"] == []


def test_delete_application_is_marked_destructive():
    async def run():
        async with Client(mcp_server.mcp) as mcp_client:
            tools = (await mcp_client.list_tools()).tools
            return next(tool for tool in tools if tool.name == "delete_application")

    tool = asyncio.run(run())

    assert tool.annotations.destructive_hint is True


@pytest.fixture
def fake_llm(api: TestClient) -> FakeLLMClient:
    """Use the fake LLM and profile in the test API (overrides are cleared by `client`)."""
    fake = FakeLLMClient()
    api.app.dependency_overrides[get_llm_client] = lambda: fake
    api.app.dependency_overrides[load_profile] = lambda: FAKE_PROFILE
    return fake


def test_analyze_job_saves_the_analysis(api: TestClient, fake_llm: FakeLLMClient):
    result = call_tool("analyze_job", {"job_ad": FAKE_JOB_AD})

    assert result.structured_content["company"] == "Acme Corp"
    assert result.structured_content["fit"] == "partial_fit"
    assert len(fake_llm.messages.calls) == 1
    saved = call_tool("list_analyses", {}).structured_content["result"]
    assert [a["id"] for a in saved] == [result.structured_content["id"]]


def test_list_analyses_filters_by_fit(api: TestClient, fake_llm: FakeLLMClient):
    call_tool("analyze_job", {"job_ad": FAKE_JOB_AD})  # fake verdict: partial_fit

    result = call_tool("list_analyses", {"fit": "not_a_fit"})

    assert result.structured_content["result"] == []


def test_update_fit(api: TestClient, fake_llm: FakeLLMClient):
    created = call_tool("analyze_job", {"job_ad": FAKE_JOB_AD})

    result = call_tool("update_fit", {"analysis_id": created.structured_content["id"], "fit": "not_a_fit"})

    assert result.structured_content["fit"] == "not_a_fit"


def test_update_fit_of_missing_analysis_is_an_error(api: TestClient):
    result = call_tool("update_fit", {"analysis_id": 999, "fit": "good_fit"})

    assert result.is_error


def test_update_analysis_changes_only_given_fields(api: TestClient, fake_llm: FakeLLMClient):
    created = call_tool("analyze_job", {"job_ad": FAKE_JOB_AD})

    result = call_tool("update_analysis", {"analysis_id": created.structured_content["id"], "location": "Remote"})

    assert result.structured_content["location"] == "Remote"
    assert result.structured_content["company"] == "Acme Corp"


def test_update_analysis_without_fields_is_an_error(api: TestClient, fake_llm: FakeLLMClient):
    created = call_tool("analyze_job", {"job_ad": FAKE_JOB_AD})

    result = call_tool("update_analysis", {"analysis_id": created.structured_content["id"]})

    assert result.is_error


def test_delete_analysis(api: TestClient, fake_llm: FakeLLMClient):
    created = call_tool("analyze_job", {"job_ad": FAKE_JOB_AD})

    call_tool("delete_analysis", {"analysis_id": created.structured_content["id"]})

    assert call_tool("list_analyses", {}).structured_content["result"] == []


def test_update_analysis_can_move_a_skill(api: TestClient, fake_llm: FakeLLMClient):
    created = call_tool("analyze_job", {"job_ad": FAKE_JOB_AD})

    result = call_tool("update_analysis", {
        "analysis_id": created.structured_content["id"],
        "matching_skills": ["Python"],
        "missing_skills": ["FastAPI", "SQL"],
    })

    assert result.structured_content["matching_skills"] == ["Python"]
    assert result.structured_content["missing_skills"] == ["FastAPI", "SQL"]


def test_get_analysis_returns_the_job_ad(api: TestClient, fake_llm: FakeLLMClient):
    created = call_tool("analyze_job", {"job_ad": FAKE_JOB_AD})

    result = call_tool("get_analysis", {"analysis_id": created.structured_content["id"]})

    assert result.structured_content["job_ad"] == FAKE_JOB_AD
