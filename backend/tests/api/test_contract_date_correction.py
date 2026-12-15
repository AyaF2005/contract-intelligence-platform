import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.documents.enums import ContractDateType
from app.documents.shapes import ContractDateDocument
from app.main import app

CONTRACT_ID = "contract-1"
ORG = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def stub_lookups(monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, contract_id: {"id": contract_id})
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, contract_id: {"id": "version-1"},
    )
    yield


def correct_date(client, date_type="start", value="March 1, 2023", date="2023-03-01"):
    return client.patch(
        f"/api/contracts/{CONTRACT_ID}/dates/{date_type}",
        json={"value": value, "date": date},
    )


def test_404_when_the_contract_does_not_exist(client, monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, contract_id: None)

    response = correct_date(client)

    assert response.status_code == 404


def test_404_when_the_contract_has_no_version(client, monkeypatch):
    monkeypatch.setattr(routes, "get_current_version_for_contract", lambda org, contract_id: None)

    response = correct_date(client)

    assert response.status_code == 404


def test_404_when_the_date_entry_does_not_exist(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "update_contract_date",
        lambda org, version_id, date_type, value, date: None,
    )

    response = correct_date(client)

    assert response.status_code == 404


def test_422_when_the_date_type_is_invalid(client):
    response = correct_date(client, date_type="not-a-real-type")

    assert response.status_code == 422


def test_200_returns_the_updated_date(client, monkeypatch):
    updated = ContractDateDocument(
        id="version-1-start",
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id="version-1",
        date_type=ContractDateType.START,
        found=True,
        value="March 1, 2023",
        date="2023-03-01",
        page_number=1,
    )
    monkeypatch.setattr(
        routes,
        "update_contract_date",
        lambda org, version_id, date_type, value, date: updated,
    )

    response = correct_date(client)

    assert response.status_code == 200
    body = response.json()
    assert body["value"] == "March 1, 2023"
    assert body["found"] is True
    assert body["pageNumber"] == 1
    assert body["derived"] is False
    assert body["needsReview"] is False
