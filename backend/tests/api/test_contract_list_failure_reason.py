from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.core.dependencies import current_organization_id
from app.main import app

ORG = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def records():
    contract_id = str(uuid4())
    version_id = str(uuid4())

    contract = {
        "id": contract_id,
        "organizationId": ORG,
        "type": "contract",
        "name": "Scanned Agreement",
        "status": "processing",
        "createdAt": "2026-08-19T08:00:00Z",
    }

    version = {
        "id": version_id,
        "organizationId": ORG,
        "type": "contract_version",
        "contractId": contract_id,
        "versionNumber": 1,
        "uploadedAt": "2026-08-19T08:30:00Z",
        "pageCount": None,
        "processingStatus": "failed",
    }

    job = {
        "id": "job-1",
        "organizationId": ORG,
        "type": "processing_job",
        "versionId": version_id,
        "status": "failed",
        "errorMessage": (
            "This looks like a scanned PDF. "
            "Text extraction is not supported yet."
        ),
    }

    return contract, version, job


@pytest.fixture
def client(records, monkeypatch):
    contract, version, job = records

    def get_page(*args):
        assert args[0] == ORG
        return (
            [contract],
            {contract["id"]: version},
            {contract["id"]: 1},
            1,
        )

    def get_jobs(organization_id, version_ids):
        assert organization_id == ORG
        assert version_ids == [version["id"]]
        return {
            version["id"]: job,
        }

    monkeypatch.setattr(
        routes,
        "get_contracts_page_with_versions",
        get_page,
    )
    monkeypatch.setattr(
        routes,
        "get_jobs_by_version_ids",
        get_jobs,
        raising=False,
    )

    app.dependency_overrides[current_organization_id] = (
        lambda: UUID(ORG)
    )

    yield TestClient(app)

    app.dependency_overrides.pop(
        current_organization_id,
        None,
    )


def test_failed_contract_list_item_returns_error_message(
    client,
    records,
):
    contract, _, job = records

    response = client.get("/api/contracts/")

    assert response.status_code == 200

    item = response.json()["items"][0]

    assert item["id"] == contract["id"]
    assert item["error_message"] == job["errorMessage"]


def test_contract_without_failure_returns_null_error_message(
    client,
    records,
):
    _, _, job = records
    job["errorMessage"] = None
    job["status"] = "succeeded"

    response = client.get("/api/contracts/")

    assert response.status_code == 200

    item = response.json()["items"][0]

    assert item["error_message"] is None