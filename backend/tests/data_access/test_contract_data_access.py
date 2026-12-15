from typing import Any

import app.data_access.contracts as contract_data
from app.documents.enums import ContractStatus

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "11111111-1111-1111-1111-111111111111"


class FakeContainer:
    def __init__(self, rows: list[dict[str, Any]]):
        self.rows = rows
        self.calls: list[dict[str, Any]] = []
        self.upserted_items: list[dict[str, Any]] = []

    def query_items(self, **kwargs):
        self.calls.append(kwargs)
        return list(self.rows)

    def upsert_item(self, item):
        self.upserted_items.append(item)
        return item


def test_current_version_has_the_highest_version_number(
    monkeypatch,
):
    # Cosmos applies ORDER BY before returning these rows.
    container = FakeContainer(
        [
            {"id": "version-3", "versionNumber": 3},
            {"id": "version-2", "versionNumber": 2},
            {"id": "version-1", "versionNumber": 1},
        ]
    )
    monkeypatch.setattr(
        contract_data,
        "get_contracts_container",
        lambda: container,
    )

    current_version = (
        contract_data.get_current_version_for_contract(
            ORG,
            CONTRACT_ID,
        )
    )

    assert current_version is not None
    assert current_version["id"] == "version-3"
    assert current_version["versionNumber"] == 3
    assert container.calls[0]["partition_key"] == ORG
    assert (
        "ORDER BY c.versionNumber DESC"
        in container.calls[0]["query"]
    )


def test_current_version_returns_none_when_no_versions_exist(
    monkeypatch,
):
    container = FakeContainer([])
    monkeypatch.setattr(
        contract_data,
        "get_contracts_container",
        lambda: container,
    )

    current_version = (
        contract_data.get_current_version_for_contract(
            ORG,
            CONTRACT_ID,
        )
    )

    assert current_version is None


def test_pages_are_returned_in_page_number_order(
    monkeypatch,
):
    container = FakeContainer(
        [
            {
                "id": "version-3-page-2",
                "pageNumber": 2,
                "text": "Second page text",
            },
            {
                "id": "version-3-page-1",
                "pageNumber": 1,
                "text": "First page text",
            },
            {
                "id": "version-3-page-3",
                "pageNumber": 3,
                "text": "Third page text",
            },
        ]
    )
    monkeypatch.setattr(
        contract_data,
        "get_chunks_container",
        lambda: container,
    )

    total_items, items = (
        contract_data.get_paginated_pages(
            ORG,
            "version-3",
            page=1,
            page_size=3,
        )
    )

    assert total_items == 3
    assert [item["id"] for item in items] == [
        "version-3-page-1",
        "version-3-page-2",
        "version-3-page-3",
    ]
    assert container.calls[0]["partition_key"] == ORG


def test_page_pagination_returns_the_requested_page(
    monkeypatch,
):
    container = FakeContainer(
        [
            {
                "id": "version-3-page-1",
                "pageNumber": 1,
                "text": "First page text",
            },
            {
                "id": "version-3-page-2",
                "pageNumber": 2,
                "text": "Second page text",
            },
        ]
    )
    monkeypatch.setattr(
        contract_data,
        "get_chunks_container",
        lambda: container,
    )

    total_items, items = (
        contract_data.get_paginated_pages(
            ORG,
            "version-3",
            page=2,
            page_size=1,
        )
    )

    assert total_items == 2
    assert [item["id"] for item in items] == [
        "version-3-page-2",
    ]


def test_set_contract_status_updates_tenant_scoped_contract(
    monkeypatch,
):
    container = FakeContainer(
        [
            {
                "id": CONTRACT_ID,
                "type": "contract",
                "organizationId": ORG,
                "name": "Test Agreement",
                "status": "uploaded",
                "createdBy": "demo-editor",
            }
        ]
    )
    monkeypatch.setattr(
        contract_data,
        "get_contracts_container",
        lambda: container,
    )

    updated = contract_data.set_contract_status(
        ORG,
        CONTRACT_ID,
        ContractStatus.READY,
    )

    assert updated is True
    assert container.calls[0]["partition_key"] == ORG
    assert container.upserted_items[0]["id"] == CONTRACT_ID
    assert container.upserted_items[0]["organizationId"] == ORG
    assert container.upserted_items[0]["status"] == "ready"


def test_set_contract_status_returns_false_when_contract_is_missing(
    monkeypatch,
):
    container = FakeContainer([])
    monkeypatch.setattr(
        contract_data,
        "get_contracts_container",
        lambda: container,
    )

    updated = contract_data.set_contract_status(
        ORG,
        CONTRACT_ID,
        ContractStatus.READY,
    )

    assert updated is False
    assert container.calls[0]["partition_key"] == ORG
    assert container.upserted_items == []


def test_jobs_are_returned_by_version_id(
    monkeypatch,
):
    jobs = [
        {
            "id": "job-1",
            "type": "processing_job",
            "versionId": "version-1",
            "errorMessage": None,
        },
        {
            "id": "job-2",
            "type": "processing_job",
            "versionId": "version-2",
            "errorMessage": "This looks like a scanned PDF.",
        },
    ]
    container = FakeContainer(jobs)
    monkeypatch.setattr(
        contract_data,
        "get_contracts_container",
        lambda: container,
    )

    jobs_by_version = contract_data.get_jobs_by_version_ids(
        ORG,
        ["version-1", "version-2"],
    )

    assert jobs_by_version == {
        "version-1": jobs[0],
        "version-2": jobs[1],
    }

    call = container.calls[0]
    assert call["partition_key"] == ORG
    assert (
        "ARRAY_CONTAINS(@version_ids, c.versionId)"
        in call["query"]
    )
    assert {
        "name": "@version_ids",
        "value": ["version-1", "version-2"],
    } in call["parameters"]


class VersionQueryContainer:
    def __init__(self, rows):
        self.rows = rows
        self.queries = []
        self.partitions = []

    def query_items(self, query, parameters, partition_key):
        self.queries.append((query, parameters))
        self.partitions.append(partition_key)
        return list(self.rows)


def a_version_row(number, file_hash="hash-1", contract_id="contract-1"):
    return {"id": f"{contract_id}-version-{number}", "contractId": contract_id,
            "versionNumber": number, "fileHash": file_hash}


def test_every_version_of_a_contract_is_returned(monkeypatch):
    container = VersionQueryContainer([a_version_row(2), a_version_row(1)])
    monkeypatch.setattr(contract_data, "get_contracts_container", lambda: container)

    versions = contract_data.get_versions_for_contract(ORG, "contract-1")

    assert [v["versionNumber"] for v in versions] == [2, 1]
    assert container.partitions == [ORG]


def test_the_versions_are_asked_for_newest_first(monkeypatch):
    container = VersionQueryContainer([])
    monkeypatch.setattr(contract_data, "get_contracts_container", lambda: container)

    contract_data.get_versions_for_contract(ORG, "contract-1")

    assert "ORDER BY c.versionNumber DESC" in container.queries[0][0]


def test_a_contract_with_no_versions_reads_as_empty(monkeypatch):
    monkeypatch.setattr(contract_data, "get_contracts_container", lambda: VersionQueryContainer([]))

    assert contract_data.get_versions_for_contract(ORG, "contract-1") == []


def test_the_same_file_already_on_this_contract_is_found(monkeypatch):
    container = VersionQueryContainer([a_version_row(1)])
    monkeypatch.setattr(contract_data, "get_contracts_container", lambda: container)

    found = contract_data.get_contract_version_by_hash(ORG, "contract-1", "hash-1")

    assert found["id"] == "contract-1-version-1"


def test_the_duplicate_check_is_scoped_to_one_contract(monkeypatch):
    container = VersionQueryContainer([])
    monkeypatch.setattr(contract_data, "get_contracts_container", lambda: container)

    contract_data.get_contract_version_by_hash(ORG, "contract-1", "hash-1")

    query, parameters = container.queries[0]
    assert "c.contractId = @contract_id" in query
    assert "c.fileHash = @hash" in query
    assert {"name": "@contract_id", "value": "contract-1"} in parameters


def test_a_file_not_on_this_contract_is_not_a_duplicate(monkeypatch):
    monkeypatch.setattr(contract_data, "get_contracts_container", lambda: VersionQueryContainer([]))

    assert contract_data.get_contract_version_by_hash(ORG, "contract-1", "hash-1") is None


def test_get_distinct_contract_types_excludes_unclassified_contracts(monkeypatch):
    """Regression test: contract_type is stored as an explicit null on an
    unclassified contract (not omitted), so IS_DEFINED alone is not enough
    to exclude it -- the query must also filter out nulls, or a null makes
    it into the response and breaks list[str] validation."""
    container = FakeContainer(["nda", "lease"])
    monkeypatch.setattr(
        contract_data,
        "get_contracts_container",
        lambda: container,
    )

    types = contract_data.get_distinct_contract_types(ORG)

    assert types == ["nda", "lease"]
    call = container.calls[0]
    assert "IS_DEFINED(c.contractType)" in call["query"]
    assert "NOT IS_NULL(c.contractType)" in call["query"]
