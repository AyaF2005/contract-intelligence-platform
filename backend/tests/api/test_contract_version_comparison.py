from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.api.deps import get_current_user
from app.core.dependencies import current_organization_id
from app.documents.enums import ProcessingStatus
from app.main import app
from app.services.comparison import ClauseChange, ComparedClause

ORG = "00000000-0000-0000-0000-000000000001"
EDITOR_ID = "demo-editor"


@pytest.fixture
def client():
    app.dependency_overrides[current_organization_id] = lambda: UUID(ORG)
    app.dependency_overrides[get_current_user] = lambda: {"id": EDITOR_ID, "role": "editor"}

    yield TestClient(app)

    app.dependency_overrides.pop(current_organization_id, None)
    app.dependency_overrides.pop(get_current_user, None)


def version(number):
    return {
        "id": f"version-{number}",
        "versionNumber": number,
        "processingStatus": ProcessingStatus.DONE.value,
        "currentClauseRunId": f"run-{number}",
    }


def compared_clause(label="14. Termination", change=ClauseChange.CHANGED):
    return ComparedClause(
        label=label,
        change=change,
        left=None,
        right=None,
        similarity=0.8,
        left_segments=[],
        right_segments=[],
    )


def stub(monkeypatch, contract_name="Acme MSA", versions=None, compared=None):
    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: {"id": cid, "name": contract_name}
    )
    monkeypatch.setattr(routes, "comparable_versions", lambda org, cid, left, right: versions)
    monkeypatch.setattr(routes, "compare_versions", lambda org, left, right: compared or [])
    monkeypatch.setattr(
        routes, "summarise_changes", lambda left, right, compared: "One clause changed."
    )


def test_comparing_versions_returns_both_sides(client, monkeypatch):
    contract_id = uuid4()
    stub(monkeypatch, versions=(version(2), version(3)), compared=[compared_clause()])

    response = client.get(f"/api/contracts/{contract_id}/versions/compare")

    assert response.status_code == 200
    body = response.json()
    assert body["left"]["version_number"] == 2
    assert body["right"]["version_number"] == 3
    # both sides are the same contract, which is the point of this route
    assert body["left"]["contract_id"] == body["right"]["contract_id"]
    assert body["summary"]["changed"] == 1
    assert body["change_summary"] == "One clause changed."


def test_the_chosen_versions_are_passed_through(client, monkeypatch):
    contract_id = uuid4()
    asked = {}

    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: {"id": cid, "name": "Acme MSA"}
    )

    def fake_comparable(org, cid, left, right):
        asked.update(left=left, right=right)
        return version(1), version(4)

    monkeypatch.setattr(routes, "comparable_versions", fake_comparable)
    monkeypatch.setattr(routes, "compare_versions", lambda org, left, right: [])
    monkeypatch.setattr(routes, "summarise_changes", lambda left, right, compared: None)

    response = client.get(
        f"/api/contracts/{contract_id}/versions/compare",
        params={"left": "version-1", "right": "version-4"},
    )

    assert response.status_code == 200
    assert asked == {"left": "version-1", "right": "version-4"}


def test_an_unknown_contract_is_not_found(client, monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

    response = client.get(f"/api/contracts/{uuid4()}/versions/compare")

    assert response.status_code == 404


def test_one_version_is_a_conflict_naming_the_contract(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: {"id": cid, "name": "Acme MSA"}
    )

    def only_one(org, cid, left, right):
        raise routes.NotEnoughVersionsError

    monkeypatch.setattr(routes, "comparable_versions", only_one)

    response = client.get(f"/api/contracts/{uuid4()}/versions/compare")

    assert response.status_code == 409
    assert "Acme MSA" in response.json()["detail"]


def test_the_same_version_twice_is_rejected(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: {"id": cid, "name": "Acme MSA"}
    )

    def same(org, cid, left, right):
        raise routes.SameVersionError

    monkeypatch.setattr(routes, "comparable_versions", same)

    response = client.get(f"/api/contracts/{uuid4()}/versions/compare")

    assert response.status_code == 400


def test_an_unprocessed_version_says_which_one(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: {"id": cid, "name": "Acme MSA"}
    )

    def not_ready(org, cid, left, right):
        raise routes.VersionNotReadyError(3, "has no clauses extracted")

    monkeypatch.setattr(routes, "comparable_versions", not_ready)

    response = client.get(f"/api/contracts/{uuid4()}/versions/compare")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "Version 3" in detail
    assert "clauses" in detail


def test_a_version_belonging_to_another_contract_is_not_found(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: {"id": cid, "name": "Acme MSA"}
    )

    def missing(org, cid, left, right):
        raise routes.VersionNotFoundError("version-9")

    monkeypatch.setattr(routes, "comparable_versions", missing)

    response = client.get(f"/api/contracts/{uuid4()}/versions/compare")

    assert response.status_code == 404
    assert "version-9" in response.json()["detail"]
