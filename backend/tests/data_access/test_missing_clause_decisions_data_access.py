from typing import Any

import app.data_access.missing_clause_decisions as decision_data
from app.documents.enums import ClauseCategory, ContractType, DecisionType, FindingStatus
from app.documents.shapes import MissingClauseDecision

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"
VERSION_ID = "version-1"


class FakeContainer:
    def __init__(self, rows: list[dict[str, Any]] | None = None):
        self.rows = rows if rows is not None else []
        self.calls: list[dict[str, Any]] = []
        self.upserted: list[dict[str, Any]] = []

    def query_items(self, **kwargs):
        self.calls.append(kwargs)
        return list(self.rows)

    def upsert_item(self, body):
        self.upserted.append(body)
        return body


def stored_decision() -> dict[str, Any]:
    """One previously-recorded decision, as Cosmos would return it."""
    return {
        "id": "version-1-missing-governing_law",
        "type": "missing_clause_decision",
        "organizationId": ORG,
        "contractId": CONTRACT_ID,
        "versionId": VERSION_ID,
        "category": "Governing Law",
        "status": "rejected",
        "overrideValue": None,
        "justification": None,
        "decidedRunId": "run-a",
        "decidedContractType": "nda",
        "decisions": [
            {
                "decision": "reject",
                "decidedBy": "user-1",
                "decidedAt": "2026-09-01T10:00:00Z",
                "overrideValue": None,
                "justification": None,
                "runId": "run-a",
                "contractType": "nda",
            }
        ],
        "createdAt": "2026-09-01T10:00:00Z",
    }


# --- get_decision -----------------------------------------------------------


def test_get_decision_returns_none_when_nothing_stored(monkeypatch):
    container = FakeContainer([])
    monkeypatch.setattr(decision_data, "get_chunks_container", lambda: container)

    result = decision_data.get_decision(ORG, VERSION_ID, ClauseCategory.GOVERNING_LAW)

    assert result is None


def test_get_decision_returns_the_stored_row_and_is_scoped(monkeypatch):
    container = FakeContainer([stored_decision()])
    monkeypatch.setattr(decision_data, "get_chunks_container", lambda: container)

    result = decision_data.get_decision(ORG, VERSION_ID, ClauseCategory.GOVERNING_LAW)

    assert result == stored_decision()
    call = container.calls[0]
    assert call["partition_key"] == ORG
    assert {"name": "@type", "value": "missing_clause_decision"} in call["parameters"]
    assert {"name": "@versionId", "value": VERSION_ID} in call["parameters"]
    assert {"name": "@category", "value": "Governing Law"} in call["parameters"]


# --- get_decisions_for_version ----------------------------------------------


def test_get_decisions_for_version_returns_empty_when_none_stored(monkeypatch):
    container = FakeContainer([])
    monkeypatch.setattr(decision_data, "get_chunks_container", lambda: container)

    assert decision_data.get_decisions_for_version(ORG, VERSION_ID) == []


def test_get_decisions_for_version_is_scoped_and_ordered(monkeypatch):
    liability = {**stored_decision(), "id": "version-1-missing-liability", "category": "Liability"}
    container = FakeContainer([liability, stored_decision()])
    monkeypatch.setattr(decision_data, "get_chunks_container", lambda: container)

    results = decision_data.get_decisions_for_version(ORG, VERSION_ID)

    assert [row["category"] for row in results] == ["Liability", "Governing Law"]
    call = container.calls[0]
    assert call["partition_key"] == ORG
    assert "ORDER BY c.category" in call["query"]
    assert {"name": "@type", "value": "missing_clause_decision"} in call["parameters"]
    assert {"name": "@versionId", "value": VERSION_ID} in call["parameters"]


def test_get_decisions_for_version_includes_decisions_for_any_category(monkeypatch):
    # a category no longer part of the current run's findings must still be
    # returned -- Story 204 requires it be surfaced as "no longer applies",
    # never dropped from the read.
    container = FakeContainer([stored_decision()])
    monkeypatch.setattr(decision_data, "get_chunks_container", lambda: container)

    results = decision_data.get_decisions_for_version(ORG, VERSION_ID)

    assert len(results) == 1
    assert "runId" not in container.calls[0]["query"]


# --- upsert_decision: create -------------------------------------------------


def _entry(**overrides) -> MissingClauseDecision:
    defaults = dict(
        decision=DecisionType.REJECT,
        decided_by="user-1",
        run_id="run-a",
        contract_type=ContractType.NDA,
    )
    defaults.update(overrides)
    return MissingClauseDecision(**defaults)


def test_upsert_decision_creates_a_new_document_when_none_exists(monkeypatch):
    container = FakeContainer([])
    monkeypatch.setattr(decision_data, "get_chunks_container", lambda: container)

    entry = _entry()
    result = decision_data.upsert_decision(
        ORG,
        CONTRACT_ID,
        VERSION_ID,
        ClauseCategory.GOVERNING_LAW,
        FindingStatus.REJECTED,
        entry,
    )

    assert result["id"] == "version-1-missing-governing_law"
    assert result["status"] == "rejected"
    assert result["decidedRunId"] == "run-a"
    assert result["decidedContractType"] == "nda"
    assert len(result["decisions"]) == 1
    assert result["decisions"][0]["decidedBy"] == "user-1"
    assert container.upserted == [result]


def test_upsert_decision_id_is_stable_regardless_of_run(monkeypatch):
    container = FakeContainer([])
    monkeypatch.setattr(decision_data, "get_chunks_container", lambda: container)

    result = decision_data.upsert_decision(
        ORG,
        CONTRACT_ID,
        VERSION_ID,
        ClauseCategory.GOVERNING_LAW,
        FindingStatus.REJECTED,
        _entry(run_id="run-xyz"),
    )

    # no run_id anywhere in the id -- this is what lets the decision survive
    # a re-extraction run that writes a completely different run_id
    assert result["id"] == "version-1-missing-governing_law"


# --- upsert_decision: update + append history -------------------------------


def test_upsert_decision_appends_to_existing_history_instead_of_replacing(monkeypatch):
    container = FakeContainer([stored_decision()])
    monkeypatch.setattr(decision_data, "get_chunks_container", lambda: container)

    override_entry = _entry(
        decision=DecisionType.OVERRIDE,
        decided_by="user-2",
        override_value="Governed by the laws of England and Wales.",
        justification="Clause exists but was miscategorized.",
        contract_type=ContractType.NDA,
    )
    result = decision_data.upsert_decision(
        ORG,
        CONTRACT_ID,
        VERSION_ID,
        ClauseCategory.GOVERNING_LAW,
        FindingStatus.OVERRIDDEN,
        override_entry,
    )

    # the original entry is still there, first ...
    assert len(result["decisions"]) == 2
    assert result["decisions"][0]["decision"] == "reject"
    # ... the new one is appended after it, not replacing it
    assert result["decisions"][1]["decision"] == "override"
    assert result["decisions"][1]["decidedBy"] == "user-2"


def test_upsert_decision_overwrites_only_the_current_state_fields(monkeypatch):
    container = FakeContainer([stored_decision()])
    monkeypatch.setattr(decision_data, "get_chunks_container", lambda: container)

    result = decision_data.upsert_decision(
        ORG,
        CONTRACT_ID,
        VERSION_ID,
        ClauseCategory.GOVERNING_LAW,
        FindingStatus.OVERRIDDEN,
        _entry(
            decision=DecisionType.OVERRIDE,
            decided_by="user-2",
            override_value="Governed by the laws of England and Wales.",
            justification="Clause exists but was miscategorized.",
        ),
    )

    # current-state fields reflect only the LATEST decision
    assert result["status"] == "overridden"
    assert result["overrideValue"] == "Governed by the laws of England and Wales."
    assert result["justification"] == "Clause exists but was miscategorized."
    # identity fields untouched
    assert result["contractId"] == CONTRACT_ID
    assert result["versionId"] == VERSION_ID
    assert result["category"] == "Governing Law"


def test_upsert_decision_reads_before_writing_by_version_and_category(monkeypatch):
    container = FakeContainer([])
    monkeypatch.setattr(decision_data, "get_chunks_container", lambda: container)

    decision_data.upsert_decision(
        ORG,
        CONTRACT_ID,
        VERSION_ID,
        ClauseCategory.LIABILITY,
        FindingStatus.ACCEPTED,
        _entry(decision=DecisionType.ACCEPT),
    )

    read_call = container.calls[0]
    assert {"name": "@versionId", "value": VERSION_ID} in read_call["parameters"]
    assert {"name": "@category", "value": "Liability"} in read_call["parameters"]
