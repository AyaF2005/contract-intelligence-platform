import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.documents.enums import ProcessingStatus
from app.documents.shapes import ClauseDocument
from app.main import app
from app.services import comparison

ORG = "00000000-0000-0000-0000-000000000001"
NAMES = {
    "contract-1": "Nexa Services Agreement",
    "contract-2": "Orion Services Agreement",
    "contract-3": "Vega Services Agreement",
}


@pytest.fixture
def client():
    return TestClient(app)


def a_version(contract_id, status=ProcessingStatus.DONE):
    return {
        "id": f"{contract_id}-version",
        "contractId": contract_id,
        "versionNumber": 1,
        "processingStatus": status.value,
        "currentClauseRunId": f"{contract_id}-run",
    }


def clause(contract_id, raw_type, text, order=0):
    version_id = f"{contract_id}-version"
    return ClauseDocument(
        id=f"{version_id}-clause-{order}",
        organization_id=ORG,
        version_id=version_id,
        run_id=f"{version_id}-run",
        clause_order=order,
        raw_type=raw_type,
        text=text,
    )


@pytest.fixture(autouse=True)
def stub_contracts(monkeypatch):
    monkeypatch.setattr(
        routes, "get_contract_by_id",
        lambda org, contract_id: {"id": contract_id, "name": NAMES[contract_id]}
        if contract_id in NAMES else None,
    )
    monkeypatch.setattr(
        routes, "get_current_version_for_contract",
        lambda org, contract_id: a_version(contract_id) if contract_id in NAMES else None,
    )


def stub_clauses(monkeypatch, by_contract):
    stored = {f"{cid}-version": clauses for cid, clauses in by_contract.items()}
    monkeypatch.setattr(
        comparison, "get_clauses_for_run",
        lambda org, version_id, run_id: [c.to_item() for c in stored.get(version_id, [])],
    )


def compare(client, *contract_ids):
    query = "&".join(f"contract_id={contract_id}" for contract_id in contract_ids)
    return client.get(f"/api/contracts/compare/clause-types?{query}")


def test_a_clause_every_contract_has_comes_back_as_one_row(client, monkeypatch):
    stub_clauses(monkeypatch, {
        "contract-1": [clause("contract-1", "Termination", "Thirty days notice.")],
        "contract-2": [clause("contract-2", "Termination", "Thirty days notice.")],
    })

    response = compare(client, "contract-1", "contract-2")

    assert response.status_code == 200
    body = response.json()
    assert len(body["clauses"]) == 1
    assert body["clauses"][0]["label"] == "Termination"
    assert body["clauses"][0]["present_in"] == 2
    assert body["clauses"][0]["texts"] == ["Thirty days notice.", "Thirty days notice."]


def test_the_contracts_come_back_in_the_order_asked_for(client, monkeypatch):
    stub_clauses(monkeypatch, {cid: [clause(cid, "Termination", "same")] for cid in NAMES})

    body = compare(client, "contract-3", "contract-1").json()

    assert [c["name"] for c in body["contracts"]] == [
        "Vega Services Agreement", "Nexa Services Agreement"
    ]


def test_a_contract_missing_the_clause_shows_a_gap(client, monkeypatch):
    stub_clauses(monkeypatch, {
        "contract-1": [clause("contract-1", "Termination", "Thirty days notice.")],
        "contract-2": [],
        "contract-3": [clause("contract-3", "Termination", "Thirty days notice.")],
    })

    body = compare(client, "contract-1", "contract-2", "contract-3").json()

    assert body["clauses"][0]["texts"] == ["Thirty days notice.", None, "Thirty days notice."]
    assert body["clauses"][0]["present_in"] == 2


def test_matching_wording_across_contracts_reads_as_consistent(client, monkeypatch):
    stub_clauses(monkeypatch, {
        "contract-1": [clause("contract-1", "Governing Law", "English law.")],
        "contract-2": [clause("contract-2", "Governing Law", "English law.")],
    })

    body = compare(client, "contract-1", "contract-2").json()

    assert body["clauses"][0]["consistent"] is True


def test_wording_that_differs_reads_as_inconsistent(client, monkeypatch):
    stub_clauses(monkeypatch, {
        "contract-1": [clause("contract-1", "Termination", "Thirty days notice.")],
        "contract-2": [clause("contract-2", "Termination", "Seven days notice.")],
    })

    body = compare(client, "contract-1", "contract-2").json()

    assert body["clauses"][0]["consistent"] is False


def test_400_when_only_one_contract_is_asked_for(client):
    assert compare(client, "contract-1").status_code == 400


def test_400_when_the_same_contract_is_asked_for_twice(client):
    assert compare(client, "contract-1", "contract-1").status_code == 400


def test_400_when_too_many_contracts_are_asked_for(client):
    too_many = [f"contract-{number}" for number in range(routes.MAX_CONTRACTS_COMPARED + 1)]

    assert compare(client, *too_many).status_code == 400


def test_404_when_one_of_the_contracts_does_not_exist(client, monkeypatch):
    stub_clauses(monkeypatch, {})

    assert compare(client, "contract-1", "missing").status_code == 404


def test_409_when_one_of_the_contracts_is_still_processing(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_current_version_for_contract",
        lambda org, contract_id: a_version(contract_id, ProcessingStatus.EXTRACTING)
        if contract_id == "contract-2" else a_version(contract_id),
    )

    response = compare(client, "contract-1", "contract-2")

    assert response.status_code == 409
    assert "Orion Services Agreement" in response.json()["detail"]


def test_409_when_a_contract_has_had_no_extraction_run(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_current_version_for_contract",
        lambda org, contract_id: {**a_version(contract_id), "currentClauseRunId": None}
        if contract_id == "contract-2" else a_version(contract_id),
    )
    stub_clauses(monkeypatch, {"contract-1": [clause("contract-1", "Termination", "text")]})

    assert compare(client, "contract-1", "contract-2").status_code == 409
