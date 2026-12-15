import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.core.config import settings
from app.main import app

CONTRACT_ID = "11111111-1111-1111-1111-111111111111"
ORG = str(settings.DEVELOPMENT_ORGANIZATION_ID)

GOVERNING_LAW_FINDING = {
    "id": "version-1-run-active-missing-governing_law",
    "category": "Governing Law",
    "explanation": (
        "No clause categorized as 'Governing Law' was found. "
        "Expected for nda contracts."
    ),
    "contractType": "nda",
    "status": "open",
    "runId": "run-active",
}
CONFIDENTIALITY_FINDING = {
    "id": "version-1-run-active-missing-confidentiality",
    "category": "Confidentiality",
    "explanation": "No clause categorized as 'Confidentiality' was found.",
    "contractType": "nda",
    "status": "open",
    "runId": "run-active",
}


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def stub_lookups(monkeypatch):
    # contract type now lives on the contract document, not the version
    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: {"id": cid, "contractType": "nda"}
    )
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: {
            "id": "version-1",
            "versionNumber": 3,
            "processingStatus": "done",
            "clauseExtractionCompletedAt": "2026-09-01T10:00:00Z",
            "currentClauseRunId": "run-active",
        },
    )
    monkeypatch.setattr(
        routes,
        "get_missing_clause_findings_for_run",
        lambda org, version_id, run_id: [GOVERNING_LAW_FINDING],
    )
    # no decisions by default -- Story 204 tests override this explicitly
    monkeypatch.setattr(
        routes,
        "get_decisions_for_version",
        lambda org, version_id: [],
    )
    yield


def get(client):
    return client.get(f"/api/contracts/{CONTRACT_ID}/missing-clauses")


def version_without_analysis():
    return {
        "id": "version-1",
        "versionNumber": 3,
        "processingStatus": "done",
    }


# --- happy path ------------------------------------------------------------


def test_get_returns_one_finding_from_the_committed_run(client):
    response = get(client)

    assert response.status_code == 200
    body = response.json()
    assert body["contract_id"] == CONTRACT_ID
    assert body["version_number"] == 3
    assert body["analysis_state"] == "ok"
    assert body["contract_type"] == "nda"
    assert body["findings"] == [
        {
            "id": "version-1-run-active-missing-governing_law",
            "category": "Governing Law",
            "explanation": (
                "No clause categorized as 'Governing Law' was found. "
                "Expected for nda contracts."
            ),
            "expected_because": "nda",
            "status": "open",
            "still_missing": True,
            # no decision has been made yet -- everything decision-derived is
            # empty/None, and there is nothing to flag for re-review (Story 204)
            "override_value": None,
            "justification": None,
            "decided_by": None,
            "decided_at": None,
            "needs_re_review": False,
            "re_review_reason": None,
            "decisions": [],
        }
    ]


def test_get_returns_multiple_findings_in_the_order_read(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_missing_clause_findings_for_run",
        lambda org, version_id, run_id: [
            CONFIDENTIALITY_FINDING,
            GOVERNING_LAW_FINDING,
        ],
    )

    body = get(client).json()

    assert [f["category"] for f in body["findings"]] == [
        "Confidentiality",
        "Governing Law",
    ]


def test_committed_run_with_nothing_missing_reports_ok_and_empty(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_missing_clause_findings_for_run", lambda org, v, r: []
    )

    body = get(client).json()

    assert body["analysis_state"] == "ok"
    assert body["contract_type"] == "nda"
    assert body["findings"] == []


def test_other_contract_type_reports_ok_and_no_findings(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: {"id": cid, "contractType": "other"}
    )
    monkeypatch.setattr(
        routes, "get_missing_clause_findings_for_run", lambda org, v, r: []
    )

    body = get(client).json()

    assert body["analysis_state"] == "ok"
    assert body["contract_type"] == "other"
    assert body["findings"] == []


def test_a_committed_run_whose_categorization_failed_reports_it_as_unavailable(
    client, monkeypatch
):
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: {
            "id": "version-1",
            "versionNumber": 3,
            "clauseExtractionCompletedAt": "2026-09-01T10:00:00Z",
            "currentClauseRunId": "run-active",
            "contractType": "nda",
            "categorizationStatus": "failed",
        },
    )

    def fail(*args, **kwargs):
        raise AssertionError("no findings exist for a categorization-failed run")

    monkeypatch.setattr(routes, "get_missing_clause_findings_for_run", fail)
    monkeypatch.setattr(routes, "get_decisions_for_version", fail)

    body = get(client).json()

    assert body["analysis_state"] == "categorization_unavailable"
    assert body["findings"] == []


# --- decisions merged into findings (Story 204) --------------------------


DECIDED_GOVERNING_LAW = {
    "id": "version-1-missing-governing_law",
    "category": "Governing Law",
    "status": "rejected",
    "overrideValue": None,
    "justification": None,
    "decidedRunId": "run-active",
    "decidedContractType": "nda",
    "decisions": [
        {
            "decision": "reject",
            "decidedBy": "demo-editor",
            "decidedAt": "2026-09-04T10:00:00Z",
        }
    ],
}


def test_a_decided_finding_shows_its_status_and_full_history(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_decisions_for_version", lambda org, version_id: [DECIDED_GOVERNING_LAW]
    )

    finding = get(client).json()["findings"][0]

    assert finding["status"] == "rejected"
    assert finding["decided_by"] == "demo-editor"
    assert finding["decided_at"] == "2026-09-04T10:00:00Z"
    assert finding["needs_re_review"] is False
    assert finding["decisions"] == [
        {
            "decision": "reject",
            "decided_by": "demo-editor",
            "decided_at": "2026-09-04T10:00:00Z",
            "override_value": None,
            "justification": None,
        }
    ]


def test_a_decision_whose_contract_type_changed_is_flagged_for_re_review(client, monkeypatch):
    # the decision was made when the contract was classified "nda"; it has
    # since been manually corrected to "employment"
    monkeypatch.setattr(
        routes,
        "get_contract_by_id",
        lambda org, cid: {"id": cid, "contractType": "employment"},
    )
    monkeypatch.setattr(
        routes, "get_decisions_for_version", lambda org, version_id: [DECIDED_GOVERNING_LAW]
    )

    finding = get(client).json()["findings"][0]

    assert finding["needs_re_review"] is True
    assert finding["re_review_reason"] == "The contract type has changed since this decision was made."


def test_a_decision_with_no_matching_finding_is_surfaced_not_dropped(client, monkeypatch):
    # the category was rejected on an earlier run; the current run no longer
    # reports it as missing at all
    monkeypatch.setattr(routes, "get_missing_clause_findings_for_run", lambda org, v, r: [])
    monkeypatch.setattr(
        routes, "get_decisions_for_version", lambda org, version_id: [DECIDED_GOVERNING_LAW]
    )

    body = get(client).json()

    assert len(body["findings"]) == 1
    finding = body["findings"][0]
    assert finding["category"] == "Governing Law"
    assert finding["status"] == "rejected"
    assert finding["needs_re_review"] is True
    assert finding["re_review_reason"] == "This category is no longer detected as missing."


# --- before a run has committed -----------------------------------------


def test_get_before_analysis_reports_not_ran_and_reads_no_findings(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_contract_by_id", lambda org, cid: {"id": cid}
    )
    monkeypatch.setattr(
        routes, "get_current_version_for_contract", lambda org, cid: version_without_analysis()
    )

    def fail(*args, **kwargs):
        raise AssertionError("GET must not read findings when no run is committed")

    monkeypatch.setattr(routes, "get_missing_clause_findings_for_run", fail)
    monkeypatch.setattr(routes, "get_decisions_for_version", fail)

    body = get(client).json()

    assert body["analysis_state"] == "not_run"
    # contract type is unset on this contract too
    assert body["contract_type"] is None
    assert body["findings"] == []


# --- only the committed run --------------------------------------------


def test_get_reads_exactly_the_committed_run(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: {
            "id": "version-1",
            "versionNumber": 3,
            "clauseExtractionCompletedAt": "2026-09-01T10:00:00Z",
            "currentClauseRunId": "run-two",
            "contractType": "nda",
        },
    )
    captured = {}

    def fake_read(org, version_id, run_id):
        captured["version_id"] = version_id
        captured["run_id"] = run_id
        return []

    monkeypatch.setattr(routes, "get_missing_clause_findings_for_run", fake_read)

    get(client)

    assert captured["version_id"] == "version-1"
    assert captured["run_id"] == "run-two"


def test_superseded_run_findings_are_never_requested(client, monkeypatch):
    # the version is committed to run-two; a stale run-one must never be read
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: {
            "id": "version-1",
            "versionNumber": 3,
            "clauseExtractionCompletedAt": "2026-09-01T10:00:00Z",
            "currentClauseRunId": "run-two",
            "contractType": "nda",
        },
    )

    def fake_read(org, version_id, run_id):
        assert run_id == "run-two", "read a run other than the committed one"
        return [GOVERNING_LAW_FINDING]

    monkeypatch.setattr(routes, "get_missing_clause_findings_for_run", fake_read)

    assert get(client).status_code == 200


# --- errors ------------------------------------------------------------


def test_get_404_when_the_contract_does_not_exist(client, monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

    assert get(client).status_code == 404


def test_get_404_when_there_is_no_current_version(client, monkeypatch):
    monkeypatch.setattr(routes, "get_current_version_for_contract", lambda org, cid: None)

    assert get(client).status_code == 404


# --- scoping, serialisation, read-only ---------------------------------


def test_get_is_organization_scoped(client, monkeypatch):
    seen = {}

    def fake_contract(org, cid):
        seen["contract_org"] = org
        return {"id": cid}

    def fake_read(org, version_id, run_id):
        seen["findings_org"] = org
        return []

    monkeypatch.setattr(routes, "get_contract_by_id", fake_contract)
    monkeypatch.setattr(routes, "get_missing_clause_findings_for_run", fake_read)

    get(client)

    assert seen["contract_org"] == ORG
    assert seen["findings_org"] == ORG


def test_get_serialises_category_contract_type_status_and_explanation(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_missing_clause_findings_for_run",
        lambda org, v, r: [
            {
                "id": "f-1",
                "category": "Employment Terms",
                "explanation": "spelled out reason",
                "contractType": "employment",
                "status": "open",
                "runId": "run-active",
            }
        ],
    )
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: {
            "id": "version-1",
            "versionNumber": 3,
            "clauseExtractionCompletedAt": "2026-09-01T10:00:00Z",
            "currentClauseRunId": "run-active",
            "contractType": "employment",
        },
    )

    finding = get(client).json()["findings"][0]

    assert finding["category"] == "Employment Terms"
    assert finding["expected_because"] == "employment"
    assert finding["status"] == "open"
    assert finding["explanation"] == "spelled out reason"


def test_get_performs_no_model_calls_or_writes(client, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("GET must not run extraction / classification / detection")

    monkeypatch.setattr(routes, "extract_and_save_clauses", fail)
    monkeypatch.setattr(routes, "get_missing_clause_findings_for_run", lambda org, v, r: [])

    assert get(client).status_code == 200
