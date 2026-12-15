from typing import Any

import app.data_access.clauses as clause_data

ORG = "00000000-0000-0000-0000-000000000001"
VERSION_ID = "version-1"
RUN_ID = "run-a"


class FakeContainer:
    def __init__(self, rows: list[dict[str, Any]]):
        self.rows = rows
        self.calls: list[dict[str, Any]] = []
        self.deleted: list[str] = []

    def query_items(self, **kwargs):
        self.calls.append(kwargs)
        return list(self.rows)

    def delete_item(self, item, partition_key):
        self.deleted.append(item)


def test_get_clauses_for_run_is_scoped_to_the_version_and_run(monkeypatch):
    # Cosmos applies ORDER BY before returning these rows.
    container = FakeContainer(
        [
            {"clauseOrder": 0, "rawType": "Termination", "text": "..."},
            {"clauseOrder": 1, "rawType": "Confidentiality", "text": "..."},
        ]
    )
    monkeypatch.setattr(clause_data, "get_chunks_container", lambda: container)

    clauses = clause_data.get_clauses_for_run(ORG, VERSION_ID, RUN_ID)

    assert [c["rawType"] for c in clauses] == ["Termination", "Confidentiality"]
    call = container.calls[0]
    assert call["partition_key"] == ORG
    assert "ORDER BY c.clauseOrder" in call["query"]
    assert "c.runId = @runId" in call["query"]
    assert {"name": "@versionId", "value": VERSION_ID} in call["parameters"]
    assert {"name": "@runId", "value": RUN_ID} in call["parameters"]
    # a pure read -- nothing is deleted
    assert container.deleted == []


def test_get_clauses_for_run_returns_empty_when_none_stored(monkeypatch):
    container = FakeContainer([])
    monkeypatch.setattr(clause_data, "get_chunks_container", lambda: container)

    assert clause_data.get_clauses_for_run(ORG, VERSION_ID, RUN_ID) == []


def test_get_missing_clause_findings_for_run_is_scoped_to_the_version_and_run(monkeypatch):
    container = FakeContainer(
        [
            {"category": "Confidentiality", "runId": RUN_ID},
            {"category": "Governing Law", "runId": RUN_ID},
        ]
    )
    monkeypatch.setattr(clause_data, "get_chunks_container", lambda: container)

    findings = clause_data.get_missing_clause_findings_for_run(ORG, VERSION_ID, RUN_ID)

    assert [f["category"] for f in findings] == ["Confidentiality", "Governing Law"]
    call = container.calls[0]
    assert call["partition_key"] == ORG
    assert "ORDER BY c.category" in call["query"]
    assert "c.runId = @runId" in call["query"]
    assert {
        "name": "@type",
        "value": "missing_clause_finding",
    } in call["parameters"]
    assert {"name": "@versionId", "value": VERSION_ID} in call["parameters"]
    assert {"name": "@runId", "value": RUN_ID} in call["parameters"]
    # a pure read -- nothing is deleted
    assert container.deleted == []


def test_get_missing_clause_findings_for_run_returns_empty_when_none_stored(monkeypatch):
    container = FakeContainer([])
    monkeypatch.setattr(clause_data, "get_chunks_container", lambda: container)

    assert clause_data.get_missing_clause_findings_for_run(ORG, VERSION_ID, RUN_ID) == []


def test_delete_superseded_clause_runs_only_targets_other_old_runs(monkeypatch):
    container = FakeContainer([{"id": "old-1"}, {"id": "old-2"}])
    monkeypatch.setattr(clause_data, "get_chunks_container", lambda: container)

    removed = clause_data.delete_superseded_clause_runs(
        ORG, VERSION_ID, "run-current", "2026-08-30T09:00:00.000000Z"
    )

    assert removed == 2
    assert container.deleted == ["old-1", "old-2"]
    query = container.calls[0]["query"]
    # never deletes the current run, never deletes anything recent
    assert "c.runId != @currentRunId" in query
    assert "c.createdAt < @createdBefore" in query
    params = container.calls[0]["parameters"]
    assert {"name": "@currentRunId", "value": "run-current"} in params
    assert {
        "name": "@createdBefore",
        "value": "2026-08-30T09:00:00.000000Z",
    } in params


def test_delete_superseded_clause_runs_no_op_when_nothing_matches(monkeypatch):
    container = FakeContainer([])
    monkeypatch.setattr(clause_data, "get_chunks_container", lambda: container)

    removed = clause_data.delete_superseded_clause_runs(
        ORG, VERSION_ID, "run-current", "2026-08-30T09:00:00.000000Z"
    )

    assert removed == 0
    assert container.deleted == []


def test_delete_superseded_clause_runs_also_sweeps_missing_clause_findings(monkeypatch):
    # Cosmos would return both a stale clause and a stale finding for the old run
    container = FakeContainer([{"id": "old-clause-0"}, {"id": "old-missing-governing_law"}])
    monkeypatch.setattr(clause_data, "get_chunks_container", lambda: container)

    removed = clause_data.delete_superseded_clause_runs(
        ORG, VERSION_ID, "run-current", "2026-08-30T09:00:00.000000Z"
    )

    assert removed == 2
    assert container.deleted == ["old-clause-0", "old-missing-governing_law"]
    query = container.calls[0]["query"]
    assert "c.type IN (@clauseType, @findingType)" in query
    params = container.calls[0]["parameters"]
    assert {"name": "@clauseType", "value": "clause"} in params
    assert {"name": "@findingType", "value": "missing_clause_finding"} in params
    # still scoped away from the current run and anything recent
    assert "c.runId != @currentRunId" in query
    assert "c.createdAt < @createdBefore" in query