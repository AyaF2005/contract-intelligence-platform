import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.documents.enums import ClauseCategory
from app.main import app
from app.services.clause_extraction import ClauseExtractionError, ExtractedClause

CONTRACT_ID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def stub_lookups(monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: {"id": cid})
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: {
            "id": "version-1",
            "versionNumber": 2,
            "processingStatus": "done",
            "fullText": "some contract text",
            "clauseExtractionCompletedAt": "2026-08-30T10:00:00Z",
            "currentClauseRunId": "run-active",
        },
    )
    yield


def version_without_extraction():
    return {
        "id": "version-1",
        "versionNumber": 2,
        "processingStatus": "done",
        "fullText": "some contract text",
    }


def post_clauses(client):
    return client.post(f"/api/contracts/{CONTRACT_ID}/clauses")


def get_clauses(client):
    return client.get(f"/api/contracts/{CONTRACT_ID}/clauses")


def test_404_when_the_contract_does_not_exist(client, monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

    assert post_clauses(client).status_code == 404


def test_404_when_there_is_no_current_version(client, monkeypatch):
    monkeypatch.setattr(routes, "get_current_version_for_contract", lambda org, cid: None)

    assert post_clauses(client).status_code == 404


def test_409_when_the_version_has_not_finished_processing(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: {
            "id": "version-1",
            "versionNumber": 2,
            "processingStatus": "extracting",
        },
    )

    assert post_clauses(client).status_code == 409


def test_502_when_the_model_output_cannot_be_parsed(client, monkeypatch):
    def raise_extraction_error(org, version, contract):
        raise ClauseExtractionError("bad json")

    monkeypatch.setattr(routes, "extract_and_save_clauses", raise_extraction_error)

    assert post_clauses(client).status_code == 502


def test_returns_the_clauses_from_the_service(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "extract_and_save_clauses",
        lambda org, version, contract: [
            ExtractedClause(
                raw_type="Termination for Convenience",
                text="Either party may terminate.",
                category=ClauseCategory.TERMINATION,
            ),
            ExtractedClause(raw_type="Confidentiality", text="Keep it secret."),
        ],
    )

    response = post_clauses(client)

    assert response.status_code == 200
    body = response.json()
    assert body["version_number"] == 2
    assert body["extraction_ran"] is True
    assert len(body["clauses"]) == 2
    assert body["clauses"][0]["raw_type"] == "Termination for Convenience"
    # the canonical category is returned alongside the untouched raw label
    assert body["clauses"][0]["category"] == "Termination"
    assert body["clauses"][0]["text"] == "Either party may terminate."
    # a clause the service left uncategorized comes back as null
    assert body["clauses"][1]["category"] is None


def test_post_returns_the_source_page_from_the_service(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "extract_and_save_clauses",
        lambda org, version, contract: [
            ExtractedClause(raw_type="Termination", text="...", page_number=7),
            ExtractedClause(raw_type="Confidentiality", text="...", page_number=None),
        ],
    )

    body = post_clauses(client).json()

    assert body["clauses"][0]["page_number"] == 7
    # a clause the locator could not place comes back as null
    assert body["clauses"][1]["page_number"] is None


def test_passes_the_current_version_to_the_service(client, monkeypatch):
    captured = {}

    def fake_service(org, version, contract):
        captured["org"] = org
        captured["version"] = version
        captured["contract"] = contract
        return []

    monkeypatch.setattr(routes, "extract_and_save_clauses", fake_service)

    post_clauses(client)

    assert captured["version"]["id"] == "version-1"
    assert captured["org"]  # organization id string is passed through


def test_get_returns_stored_clauses_ordered_by_clause_order(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_clauses_for_run",
        lambda org, version_id, run_id: [
            {
                "clauseOrder": 0,
                "rawType": "Termination",
                "category": "Termination",
                "text": "Either party may terminate.",
            },
            {
                "clauseOrder": 1,
                "rawType": "Confidentiality",
                "category": "Confidentiality",
                "text": "Keep it secret.",
            },
        ],
    )

    response = get_clauses(client)

    assert response.status_code == 200
    body = response.json()
    assert body["version_number"] == 2
    assert body["extraction_ran"] is True
    assert [c["raw_type"] for c in body["clauses"]] == ["Termination", "Confidentiality"]
    assert [c["category"] for c in body["clauses"]] == ["Termination", "Confidentiality"]
    assert body["clauses"][0]["text"] == "Either party may terminate."


def test_get_returns_a_null_category_for_a_clause_stored_without_one(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_clauses_for_run",
        lambda org, version_id, run_id: [
            {"clauseOrder": 0, "rawType": "Termination", "text": "Either party may terminate."},
        ],
    )

    body = get_clauses(client).json()

    assert body["clauses"][0]["category"] is None


def test_get_returns_the_stored_source_page(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_clauses_for_run",
        lambda org, version_id, run_id: [
            {"clauseOrder": 0, "rawType": "Termination", "text": "...", "pageNumber": 7},
            # a clause stored before page linking (or one that couldn't be placed)
            {"clauseOrder": 1, "rawType": "Confidentiality", "text": "..."},
        ],
    )

    body = get_clauses(client).json()

    assert body["clauses"][0]["page_number"] == 7
    assert body["clauses"][1]["page_number"] is None


def test_get_returns_only_the_committed_run(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: {
            "id": "version-1",
            "versionNumber": 2,
            "processingStatus": "done",
            "clauseExtractionCompletedAt": "2026-08-30T10:00:00Z",
            "currentClauseRunId": "run-two",
        },
    )
    captured = {}

    def fake_read(org, version_id, run_id):
        captured["run_id"] = run_id
        return []

    monkeypatch.setattr(routes, "get_clauses_for_run", fake_read)

    get_clauses(client)

    # GET reads exactly the run the version is committed to -- never a
    # concurrent or half-written one
    assert captured["run_id"] == "run-two"


def test_get_reports_extraction_ran_with_zero_clauses(client, monkeypatch):
    # the version records a completed run, but it produced no clauses
    monkeypatch.setattr(routes, "get_clauses_for_run", lambda org, version_id, run_id: [])

    body = get_clauses(client).json()

    assert body["extraction_ran"] is True
    assert body["clauses"] == []


def test_get_reports_extraction_never_ran(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_current_version_for_contract", lambda org, cid: version_without_extraction()
    )

    def fail(*args, **kwargs):
        raise AssertionError("GET must not read clauses when no run is committed")

    monkeypatch.setattr(routes, "get_clauses_for_run", fail)

    body = get_clauses(client).json()

    assert body["extraction_ran"] is False
    assert body["clauses"] == []


def test_get_does_not_run_extraction(client, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("GET must not call the model")

    monkeypatch.setattr(routes, "extract_and_save_clauses", fail)
    monkeypatch.setattr(routes, "get_clauses_for_run", lambda org, version_id, run_id: [])

    assert get_clauses(client).status_code == 200


def test_get_passes_the_current_version_and_run(client, monkeypatch):
    captured = {}

    def fake_read(org, version_id, run_id):
        captured["org"] = org
        captured["version_id"] = version_id
        captured["run_id"] = run_id
        return []

    monkeypatch.setattr(routes, "get_clauses_for_run", fake_read)

    get_clauses(client)

    assert captured["version_id"] == "version-1"
    assert captured["run_id"] == "run-active"
    assert captured["org"]


def test_get_404_when_the_contract_does_not_exist(client, monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

    assert get_clauses(client).status_code == 404
