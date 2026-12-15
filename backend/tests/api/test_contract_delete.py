from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.api.deps import get_current_user
from app.core.dependencies import current_organization_id
from app.main import app

ORG = "00000000-0000-0000-0000-000000000001"
EDITOR_ID = "demo-editor"


@pytest.fixture
def client():
    app.dependency_overrides[current_organization_id] = lambda: UUID(ORG)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": EDITOR_ID,
        "role": "editor",
    }

    yield TestClient(app)

    app.dependency_overrides.pop(current_organization_id, None)
    app.dependency_overrides.pop(get_current_user, None)


def test_delete_contract_returns_204(client, monkeypatch):
    contract_id = uuid4()
    received = {}

    def fake_delete(organization_id, contract_id, deleted_by):
        received.update(
            organization_id=organization_id,
            contract_id=contract_id,
            deleted_by=deleted_by,
        )

    monkeypatch.setattr(routes, "hard_delete_contract", fake_delete)

    response = client.delete(f"/api/contracts/{contract_id}")

    assert response.status_code == 204
    assert received == {
        "organization_id": ORG,
        "contract_id": str(contract_id),
        "deleted_by": EDITOR_ID,
    }


def test_delete_unknown_contract_returns_404(client, monkeypatch):
    contract_id = uuid4()

    def fake_delete(organization_id, contract_id, deleted_by):
        raise routes.ContractNotFoundError(contract_id)

    monkeypatch.setattr(routes, "hard_delete_contract", fake_delete)

    response = client.delete(f"/api/contracts/{contract_id}")

    assert response.status_code == 404
    assert response.json()["detail"] == "Contract not found"