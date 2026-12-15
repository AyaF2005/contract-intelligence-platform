from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.core.dependencies import current_organization_id
from app.main import app

ORG = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def override_org(client):
    app.dependency_overrides[current_organization_id] = lambda: UUID(ORG)
    yield
    app.dependency_overrides.pop(current_organization_id, None)


def patch_type(client, contract_id, contract_type):
    return client.patch(
        f"/api/contracts/{contract_id}/type",
        json={"contract_type": contract_type},
    )


def test_404_when_the_contract_does_not_exist(client, monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

    response = patch_type(client, uuid4(), "nda")

    assert response.status_code == 404
    assert response.json()["detail"] == "Contract not found"


def test_422_for_a_type_outside_the_fixed_set(client, monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: {"id": str(cid)})

    response = patch_type(client, uuid4(), "not-a-real-type")

    assert response.status_code == 422


def test_updates_the_contract_and_marks_the_source_manual(client, monkeypatch):
    contract_id = uuid4()
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: {"id": str(cid)})

    captured = {}

    def fake_set_contract_type(organization_id, cid, contract_type, source):
        captured.update(
            organization_id=organization_id,
            contract_id=cid,
            contract_type=contract_type,
            source=source,
        )
        return True

    monkeypatch.setattr(routes, "set_contract_type", fake_set_contract_type)

    response = patch_type(client, contract_id, "lease")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(contract_id)
    assert body["contract_type"] == "lease"
    assert body["contract_type_source"] == "manual"

    assert captured["organization_id"] == ORG
    assert captured["contract_id"] == str(contract_id)
    assert captured["contract_type"].value == "lease"
    assert captured["source"].value == "manual"


def test_a_manual_correction_overrides_whatever_the_ai_had_set(client, monkeypatch):
    """Regardless of what contract_type_source was before the call, a
    successful PATCH always reports the new source as manual."""
    contract_id = uuid4()
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: {"id": str(cid)})
    monkeypatch.setattr(
        routes,
        "set_contract_type",
        lambda organization_id, cid, contract_type, source: True,
    )

    response = patch_type(client, contract_id, "vendor")

    assert response.status_code == 200
    assert response.json()["contract_type_source"] == "manual"
