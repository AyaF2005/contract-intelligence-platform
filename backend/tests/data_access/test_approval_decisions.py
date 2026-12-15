from datetime import datetime, timezone

from app.data_access import approval_decisions as data_access
from app.documents.enums import ApprovalDecisionType

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"
VERSION_ID = "version-1"


class FakeContainer:
    def __init__(self):
        self.upserted_items = []
        self.query_result = []

    def upsert_item(self, item):
        self.upserted_items.append(item)
        return item

    def query_items(self, query, parameters, partition_key):
        return self.query_result


def test_records_a_decision_with_a_unique_id(monkeypatch):
    container = FakeContainer()
    monkeypatch.setattr(data_access, "get_contracts_container", lambda: container)

    decided_at = datetime(2026, 9, 4, 10, 0, tzinfo=timezone.utc)

    result = data_access.record_approval_decision(
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id=VERSION_ID,
        decision=ApprovalDecisionType.APPROVE,
        reason="All required protections are present.",
        decided_by="demo-approver",
        decided_at=decided_at,
    )

    assert len(container.upserted_items) == 1
    saved = container.upserted_items[0]
    assert saved["contractId"] == CONTRACT_ID
    assert saved["decision"] == "approve"
    assert saved["reason"] == "All required protections are present."
    assert saved["decidedBy"] == "demo-approver"
    assert result == saved


def test_two_decisions_get_different_ids(monkeypatch):
    container = FakeContainer()
    monkeypatch.setattr(data_access, "get_contracts_container", lambda: container)

    decided_at = datetime(2026, 9, 4, 10, 0, tzinfo=timezone.utc)

    data_access.record_approval_decision(
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id=VERSION_ID,
        decision=ApprovalDecisionType.REQUEST_CHANGES,
        reason="First decision.",
        decided_by="demo-approver",
        decided_at=decided_at,
    )
    data_access.record_approval_decision(
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id=VERSION_ID,
        decision=ApprovalDecisionType.APPROVE,
        reason="Second decision.",
        decided_by="demo-approver",
        decided_at=decided_at,
    )

    ids = [item["id"] for item in container.upserted_items]
    assert len(set(ids)) == 2


def test_history_is_sorted_newest_first(monkeypatch):
    container = FakeContainer()
    monkeypatch.setattr(data_access, "get_contracts_container", lambda: container)

    older = {"decidedAt": "2026-09-01T10:00:00+00:00", "decision": "request_changes"}
    newer = {"decidedAt": "2026-09-03T10:00:00+00:00", "decision": "approve"}
    container.query_result = [older, newer]

    result = data_access.get_approval_decisions_for_contract(ORG, CONTRACT_ID)

    assert result[0]["decision"] == "approve"
    assert result[1]["decision"] == "request_changes"