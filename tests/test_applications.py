from fastapi.testclient import TestClient

# Fictional sample data used across tests.
SAMPLE = {"company": "Acme Corp", "role": "Junior Python Developer", "location": "Lisbon"}


def create_sample(client: TestClient, **overrides) -> dict:
    """Helper: create an application through the API and return its JSON."""
    response = client.post("/applications", json={**SAMPLE, **overrides})
    assert response.status_code == 201
    return response.json()


def test_health(client: TestClient):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_create_application_uses_defaults(client: TestClient):
    data = create_sample(client)

    assert data["id"] is not None
    assert data["company"] == "Acme Corp"
    assert data["status"] == "applied"
    assert data["notes"] is None


def test_create_application_rejects_empty_company(client: TestClient):
    response = client.post("/applications", json={**SAMPLE, "company": ""})

    assert response.status_code == 422


def test_create_application_rejects_unknown_status(client: TestClient):
    response = client.post("/applications", json={**SAMPLE, "status": "hired"})

    assert response.status_code == 422


def test_list_applications(client: TestClient):
    create_sample(client)
    create_sample(client, company="Globex")

    response = client.get("/applications")

    assert response.status_code == 200
    assert len(response.json()) == 2


def test_list_applications_filters_by_status(client: TestClient):
    create_sample(client)
    create_sample(client, company="Globex", status="interviewing")

    response = client.get("/applications", params={"status": "interviewing"})

    companies = [a["company"] for a in response.json()]
    assert companies == ["Globex"]


def test_read_application(client: TestClient):
    created = create_sample(client)

    response = client.get(f"/applications/{created['id']}")

    assert response.status_code == 200
    assert response.json() == created


def test_read_missing_application_returns_404(client: TestClient):
    response = client.get("/applications/999")

    assert response.status_code == 404
    assert response.json() == {"detail": "Application not found"}


def test_update_changes_only_sent_fields(client: TestClient):
    created = create_sample(client)

    response = client.patch(
        f"/applications/{created['id']}", json={"status": "interviewing"}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "interviewing"
    assert data["company"] == "Acme Corp"
    assert data["location"] == "Lisbon"


def test_update_rejects_null_company(client: TestClient):
    created = create_sample(client)

    response = client.patch(f"/applications/{created['id']}", json={"company": None})

    assert response.status_code == 422


def test_delete_application(client: TestClient):
    created = create_sample(client)

    response = client.delete(f"/applications/{created['id']}")

    assert response.status_code == 204
    assert client.get(f"/applications/{created['id']}").status_code == 404


def test_delete_missing_application_returns_404(client: TestClient):
    response = client.delete("/applications/999")

    assert response.status_code == 404


def test_list_applications_most_recent_first(client: TestClient):
    client.post("/applications", json={"company": "Old Corp", "role": "Dev", "applied_on": "2026-01-10"})
    client.post("/applications", json={"company": "New Corp", "role": "Dev", "applied_on": "2026-03-01"})

    response = client.get("/applications")

    assert [a["company"] for a in response.json()] == ["New Corp", "Old Corp"]
