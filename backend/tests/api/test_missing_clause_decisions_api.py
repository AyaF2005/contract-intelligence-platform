from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.api.deps import get_current_user
from app.core.config import settings
from app.documents.enums import ClauseCategory, ContractType, DecisionType, FindingStatus
from app.main import app

ORG = str(settings.DEVELOPMENT_ORGANIZATION_ID)
USER_ID = "demo-editor"
VERSION_ID = "version-1"
RUN_ID = "run-active"


def stored_contract(contract_id: str, contract_type: str = "framework_agreement") -> dict:
    return {"id": contract_id, "contractType": contract_type}


def stored_version() -> dict:
    return {
        "id": VERSION_ID,
        "versionNumber": 3,
        "clauseExtractionCompletedAt": "2026-09-01T10:00:00Z",
        "currentClauseRunId": RUN_ID,
    }


def stored_decision_document(status_value: str, decisions: list[dict]) -> dict:
    return {
        "id": "version-1-missing-liability",
        "type": "missing_clause_decision",
        "organizationId": ORG,
        "contractId": "contract-1",
        "versionId": VERSION_ID,
        "category": "Liability",
        "status": status_value,
        "overrideValue": decisions[-1].get("overrideValue"),
        "justification": decisions[-1].get("justification"),
        "decidedRunId": RUN_ID,
        "decidedContractType": "framework_agreement",
        "decisions": decisions,
        "createdAt": "2026-09-01T10:00:00Z",
    }


@pytest.fixture
def client():
    # get_current_user hits Cosmos (app.data_access.contracts.get_editor) --
    # override it so these tests never depend on a live emulator or seed data
    app.dependency_overrides[get_current_user] = lambda: {
        "id": USER_ID,
        "organizationId": ORG,
    }
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def stub_lookups(monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: stored_contract(cid))
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: stored_version(),
    )
    yield


def patch(client, contract_id, category, body):
    return client.patch(
        f"/api/contracts/{contract_id}/missing-clauses/{category}/decision",
        json=body,
    )


# --- happy paths -------------------------------------------------------


def test_accept_returns_200_and_calls_the_service_with_resolved_context(client, monkeypatch):
    contract_id = str(uuid4())
    captured = {}

    def fake_apply(**kwargs):
        captured.update(kwargs)
        return stored_decision_document(
            "accepted",
            [{"decision": "accept", "decidedBy": USER_ID, "decidedAt": "2026-09-04T10:00:00Z"}],
        )

    monkeypatch.setattr(routes, "apply_missing_clause_decision", fake_apply)

    response = patch(client, contract_id, "Liability", {"decision": "accept"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "accepted"
    assert body["category"] == "Liability"
    assert body["decided_by"] == USER_ID
    assert body["decisions"][0]["decision"] == "accept"

    assert captured["organization_id"] == ORG
    assert captured["contract_id"] == contract_id
    assert captured["version_id"] == VERSION_ID
    assert captured["run_id"] == RUN_ID
    assert captured["contract_type"] == ContractType.FRAMEWORK_AGREEMENT
    assert captured["category"] == ClauseCategory.LIABILITY
    assert captured["user_id"] == USER_ID
    assert captured["request"].decision == DecisionType.ACCEPT


def test_reject_returns_200(client, monkeypatch):
    contract_id = str(uuid4())
    monkeypatch.setattr(
        routes,
        "apply_missing_clause_decision",
        lambda **kwargs: stored_decision_document(
            "rejected",
            [{"decision": "reject", "decidedBy": USER_ID, "decidedAt": "2026-09-04T10:00:00Z"}],
        ),
    )

    response = patch(client, contract_id, "Liability", {"decision": "reject"})

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"


def test_override_returns_200_and_forwards_value_and_justification(client, monkeypatch):
    contract_id = str(uuid4())
    captured = {}

    def fake_apply(**kwargs):
        captured.update(kwargs)
        return stored_decision_document(
            "overridden",
            [
                {
                    "decision": "override",
                    "decidedBy": USER_ID,
                    "decidedAt": "2026-09-04T10:00:00Z",
                    "overrideValue": "Liability capped at 12 months' Charges.",
                    "justification": "Liability exists under 4.6, categorized as Warranty.",
                }
            ],
        )

    monkeypatch.setattr(routes, "apply_missing_clause_decision", fake_apply)

    response = patch(
        client,
        contract_id,
        "Liability",
        {
            "decision": "override",
            "override_value": "Liability capped at 12 months' Charges.",
            "justification": "Liability exists under 4.6, categorized as Warranty.",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "overridden"
    assert body["override_value"] == "Liability capped at 12 months' Charges."
    assert body["justification"] == "Liability exists under 4.6, categorized as Warranty."
    assert captured["request"].override_value == "Liability capped at 12 months' Charges."
    assert captured["request"].justification == "Liability exists under 4.6, categorized as Warranty."


# --- validation ----------------------------------------------------------


def test_override_without_value_is_rejected_with_422(client, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("the service must not be called when the request fails validation")

    monkeypatch.setattr(routes, "apply_missing_clause_decision", unexpected)

    response = patch(
        client,
        str(uuid4()),
        "Liability",
        {"decision": "override", "justification": "Liability exists under 4.6."},
    )

    assert response.status_code == 422


def test_override_value_on_a_non_override_decision_is_rejected_with_422(client, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("the service must not be called when the request fails validation")

    monkeypatch.setattr(routes, "apply_missing_clause_decision", unexpected)

    response = patch(
        client,
        str(uuid4()),
        "Liability",
        {"decision": "accept", "override_value": "Not allowed here."},
    )

    assert response.status_code == 422


def test_unknown_category_is_rejected_with_422(client, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("the service must not be called for an invalid category")

    monkeypatch.setattr(routes, "apply_missing_clause_decision", unexpected)

    response = patch(client, str(uuid4()), "not-a-real-category", {"decision": "accept"})

    assert response.status_code == 422


# --- not found / conflict -------------------------------------------------


def test_returns_404_when_contract_does_not_exist(client, monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

    response = patch(client, str(uuid4()), "Liability", {"decision": "accept"})

    assert response.status_code == 404


def test_returns_404_when_there_is_no_current_version(client, monkeypatch):
    monkeypatch.setattr(routes, "get_current_version_for_contract", lambda org, cid: None)

    response = patch(client, str(uuid4()), "Liability", {"decision": "accept"})

    assert response.status_code == 404


def test_returns_409_when_no_clause_run_has_ever_completed(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: {"id": VERSION_ID, "currentClauseRunId": None},
    )

    def unexpected(*args, **kwargs):
        raise AssertionError("the service must not be called with no run context")

    monkeypatch.setattr(routes, "apply_missing_clause_decision", unexpected)

    response = patch(client, str(uuid4()), "Liability", {"decision": "accept"})

    assert response.status_code == 409


# --- context resolution ----------------------------------------------------


def test_a_manually_corrected_contract_type_is_what_gets_stamped_on_the_decision(
    client, monkeypatch
):
    # the contract was corrected to "lease" after the run that produced the
    # finding -- the decision must be stamped with the CURRENT type, since
    # that is what "decided against" means; a stale finding.contractType is
    # never consulted here
    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: stored_contract(cid, "lease")
    )
    captured = {}

    def fake_apply(**kwargs):
        captured.update(kwargs)
        return stored_decision_document(
            "accepted",
            [{"decision": "accept", "decidedBy": USER_ID, "decidedAt": "2026-09-04T10:00:00Z"}],
        )

    monkeypatch.setattr(routes, "apply_missing_clause_decision", fake_apply)

    patch(client, str(uuid4()), "Termination", {"decision": "accept"})

    assert captured["contract_type"] == ContractType.LEASE


def test_an_unrecognised_contract_type_falls_back_to_other_instead_of_erroring(
    client, monkeypatch
):
    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: stored_contract(cid, "not-a-real-type")
    )
    captured = {}

    def fake_apply(**kwargs):
        captured.update(kwargs)
        return stored_decision_document(
            "rejected",
            [{"decision": "reject", "decidedBy": USER_ID, "decidedAt": "2026-09-04T10:00:00Z"}],
        )

    monkeypatch.setattr(routes, "apply_missing_clause_decision", fake_apply)

    response = patch(client, str(uuid4()), "Termination", {"decision": "reject"})

    assert response.status_code == 200
    assert captured["contract_type"] == ContractType.OTHER


def test_status_mapping_reaches_the_response_unmodified(client, monkeypatch):
    assert FindingStatus.ACCEPTED.value == "accepted"
    contract_id = str(uuid4())
    monkeypatch.setattr(
        routes,
        "apply_missing_clause_decision",
        lambda **kwargs: stored_decision_document(
            "accepted",
            [{"decision": "accept", "decidedBy": USER_ID, "decidedAt": "2026-09-04T10:00:00Z"}],
        ),
    )

    response = patch(client, contract_id, "Liability", {"decision": "accept"})

    assert response.json()["status"] == FindingStatus.ACCEPTED.value
