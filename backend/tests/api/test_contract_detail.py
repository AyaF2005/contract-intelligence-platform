from types import SimpleNamespace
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
        "name": "Example NDA",
        "status": "ready",
        "createdBy": "demo-editor",
        "createdAt": "2026-08-13T08:00:00Z",
    }
    version = {
        "id": version_id,
        "organizationId": ORG,
        "type": "contract_version",
        "contractId": contract_id,
        "versionNumber": 3,
        "uploadedBy": "demo-editor",
        "uploadedAt": "2026-08-13T08:30:00Z",
        "fileName": "example-nda.pdf",
        "fileUrl": "https://storage.example/contracts/example-nda.pdf",
        "fileSizeBytes": 2048,
        "pageCount": 4,
        "processingStatus": "done",
    }
    uploader = {
        "id": "demo-editor",
        "organizationId": ORG,
        "type": "user",
        "fullName": "Demo Editor",
    }
    return contract, version, uploader


@pytest.fixture
def client(records, monkeypatch):
    contract, version, uploader = records

    def find_contract(organization_id, contract_id):
        assert organization_id == ORG
        return contract if contract_id == contract["id"] else None

    def find_version(organization_id, contract_id):
        assert organization_id == ORG
        return version if contract_id == contract["id"] else None

    def find_user(organization_id, user_id):
        assert organization_id == ORG
        return uploader if user_id == uploader["id"] else None

    monkeypatch.setattr(routes, "get_contract_by_id", find_contract)
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        find_version,
    )
    monkeypatch.setattr(routes, "get_user_by_id", find_user)
    monkeypatch.setattr(
        routes,
        "get_job_for_version",
        lambda organization_id, version_id: None,
        raising=False,
    )
    monkeypatch.setattr(
        routes,
        "get_paginated_pages",
        lambda organization_id, version_id, page, page_size: (0, []),
    )
    monkeypatch.setattr(
        routes,
        "get_versions_for_contract",
        lambda organization_id, contract_id: [version],
    )

    app.dependency_overrides[current_organization_id] = (
        lambda: UUID(ORG)
    )

    yield TestClient(app)

    app.dependency_overrides.pop(current_organization_id, None)


def test_returns_contract_detail(client, records):
    contract, version, _ = records

    response = client.get(f"/api/contracts/{contract['id']}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == contract["id"]
    assert body["name"] == "Example NDA"
    assert body["status"] == "ready"
    assert body["current_version"]["version_number"] == 3
    assert body["current_version"]["uploaded_by"] == "Demo Editor"
    assert body["current_version"]["file_name"] == "example-nda.pdf"
    assert body["current_version"]["file_url"] == version["fileUrl"]
    assert body["current_version"]["file_size_bytes"] == 2048
    assert body["current_version"]["page_count"] == 4
    assert body["current_version"]["processing_status"] == "done"
    assert body["current_version"]["uploaded_at"]
    assert body["current_version"]["error_message"] is None


def test_failed_contract_detail_returns_error_message(
    client,
    records,
    monkeypatch,
):
    contract, version, _ = records
    reason = (
        "This looks like a scanned PDF. "
        "Text extraction is not supported yet."
    )
    version["processingStatus"] = "failed"

    monkeypatch.setattr(
        routes,
        "get_job_for_version",
        lambda organization_id, version_id: SimpleNamespace(
            error_message=reason,
        ),
    )

    response = client.get(f"/api/contracts/{contract['id']}")

    assert response.status_code == 200
    current_version = response.json()["current_version"]
    assert current_version["processing_status"] == "failed"
    assert current_version["error_message"] == reason


def test_unknown_contract_returns_404(client):
    response = client.get(f"/api/contracts/{uuid4()}")

    assert response.status_code == 404
    assert response.json()["detail"] == "Contract not found"


def test_text_endpoint_returns_paginated_chunks(
    client,
    records,
    monkeypatch,
):
    contract, version, _ = records
    received = {}

    def get_chunks(
        organization_id,
        version_id,
        page,
        page_size,
    ):
        received.update(
            organization_id=organization_id,
            version_id=version_id,
            page=page,
            page_size=page_size,
        )
        return 5, [
            {
                "pageNumber": 2,
                "chunkOrder": 2,
                "text": "Second page text",
            },
            {
                "pageNumber": 3,
                "chunkOrder": 3,
                "text": "Third page text",
            },
        ]

    monkeypatch.setattr(
        routes,
        "get_paginated_pages",
        get_chunks,
    )

    response = client.get(
        f"/api/contracts/{contract['id']}/text",
        params={"page": 2, "page_size": 2},
    )

    assert response.status_code == 200
    assert received == {
        "organization_id": ORG,
        "version_id": version["id"],
        "page": 2,
        "page_size": 2,
    }

    body = response.json()
    assert body["contract_id"] == contract["id"]
    assert body["version_number"] == 3
    assert body["page"] == 2
    assert body["page_size"] == 2
    assert body["total_items"] == 5
    assert body["total_pages"] == 3
    assert body["items"] == [
        {
            "page_number": 2,
            "chunk_order": 0,
            "text": "Second page text",
        },
        {
            "page_number": 3,
            "chunk_order": 1,
            "text": "Third page text",
        },
    ]


def test_unknown_contract_text_returns_404(client):
    response = client.get(f"/api/contracts/{uuid4()}/text")

    assert response.status_code == 404
    assert response.json()["detail"] == "Contract not found"


def test_text_pagination_parameters_are_validated(client, records):
    contract, _, _ = records

    response = client.get(
        f"/api/contracts/{contract['id']}/text",
        params={"page": 0, "page_size": 101},
    )

    assert response.status_code == 422

def test_the_detail_lists_every_version_newest_first(client, records, monkeypatch):
    contract, version, _ = records
    older = {**version, "id": f"{contract['id']}-version-1", "versionNumber": 1,
             "fileName": "original.pdf"}
    newer = {**version, "id": f"{contract['id']}-version-2", "versionNumber": 2,
             "fileName": "amended.pdf"}
    monkeypatch.setattr(
        routes, "get_versions_for_contract",
        lambda organization_id, contract_id: [newer, older],
    )

    body = client.get(f"/api/contracts/{contract['id']}").json()

    assert [v["version_number"] for v in body["versions"]] == [2, 1]
    assert [v["file_name"] for v in body["versions"]] == ["amended.pdf", "original.pdf"]


def test_each_listed_version_can_be_told_apart(client, records, monkeypatch):
    contract, version, _ = records
    monkeypatch.setattr(
        routes, "get_versions_for_contract",
        lambda organization_id, contract_id: [version],
    )

    listed = client.get(f"/api/contracts/{contract['id']}").json()["versions"][0]

    assert listed["version_id"] == version["id"]
    assert listed["processing_status"] == version["processingStatus"]
    assert listed["uploaded_at"]


def test_a_contract_with_one_version_still_lists_it(client, records):
    contract, _, _ = records

    body = client.get(f"/api/contracts/{contract['id']}").json()

    assert len(body["versions"]) == 1
    assert body["versions"][0]["version_number"] == body["current_version"]["version_number"]
