from datetime import datetime, timezone

import pytest

from app.data_access import risk_findings as data_access
from app.documents.enums import (
    BusinessImpact,
    DecisionType,
    FindingStatus,
    FindingType,
    Severity,
)
from app.documents.shapes import (
    FindingDecision,
    RiskFindingDocument,
)

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"
VERSION_ID = "version-1"
RUN_ID = "risk-run-1"


class FakeContainer:
    def __init__(self):
        self.events = []
        self.query_calls = []
        self.patch_calls = []
        self.query_result = []
        self.fail_upsert_at = None

    def upsert_item(self, item):
        upsert_count = len([event for event in self.events if event[0] == "upsert"])

        if self.fail_upsert_at == upsert_count:
            raise RuntimeError("write failed")

        self.events.append(("upsert", item))
        return item

    def query_items(
        self,
        query,
        parameters,
        partition_key,
    ):
        self.query_calls.append(
            {
                "query": query,
                "parameters": parameters,
                "partition_key": partition_key,
            }
        )
        return self.query_result

    def patch_item(
        self,
        item,
        partition_key,
        patch_operations,
    ):
        call = {
            "item": item,
            "partition_key": partition_key,
            "patch_operations": patch_operations,
        }
        self.patch_calls.append(call)
        self.events.append(("patch", call))

        return {
            "id": item,
            "status": "overridden",
        }


def a_finding(
    finding_id: str = "finding-1",
    order: int = 0,
) -> RiskFindingDocument:
    return RiskFindingDocument(
        id=finding_id,
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id=VERSION_ID,
        run_id=RUN_ID,
        finding_order=order,
        finding_type=FindingType.RISKY_LANGUAGE,
        severity=Severity.HIGH,
        category="Termination Rights",
        evidence=("The Company may terminate immediately."),
        chunk_id="chunk-1",
        page_number=1,
        explanation="Immediate termination risk.",
        suggested_wording=("The Company may terminate with 30 days' notice."),
        business_impact=BusinessImpact.OPERATIONAL,
    )


def test_saves_complete_run_before_committing_it(
    monkeypatch,
):
    container = FakeContainer()
    monkeypatch.setattr(
        data_access,
        "get_contracts_container",
        lambda: container,
    )
    completed_at = datetime(
        2026,
        9,
        2,
        8,
        0,
        tzinfo=timezone.utc,
    )

    data_access.save_risk_analysis_run(
        organization_id=ORG,
        version_id=VERSION_ID,
        run_id=RUN_ID,
        findings=[
            a_finding("finding-1", 0),
            a_finding("finding-2", 1),
        ],
        completed_at=completed_at,
    )

    assert [event[0] for event in container.events] == [
        "upsert",
        "upsert",
        "patch",
    ]

    first_item = container.events[0][1]
    assert first_item["type"] == "risk_finding"
    assert first_item["contractId"] == CONTRACT_ID
    assert first_item["versionId"] == VERSION_ID
    assert first_item["runId"] == RUN_ID
    assert first_item["findingOrder"] == 0

    commit = container.patch_calls[0]
    assert commit["item"] == VERSION_ID
    assert commit["partition_key"] == ORG
    assert commit["patch_operations"] == [
        {
            "op": "set",
            "path": "/currentRiskRunId",
            "value": RUN_ID,
        },
        {
            "op": "set",
            "path": "/riskAnalysisCompletedAt",
            "value": "2026-09-02T08:00:00Z",
        },
    ]


def test_empty_run_supersedes_previous_results(
    monkeypatch,
):
    container = FakeContainer()
    monkeypatch.setattr(
        data_access,
        "get_contracts_container",
        lambda: container,
    )

    data_access.save_risk_analysis_run(
        organization_id=ORG,
        version_id=VERSION_ID,
        run_id="empty-run",
        findings=[],
        completed_at=datetime(
            2026,
            9,
            2,
            8,
            30,
            tzinfo=timezone.utc,
        ),
    )

    assert len(container.events) == 1
    assert container.events[0][0] == "patch"
    assert container.patch_calls[0]["patch_operations"][0]["value"] == "empty-run"


def test_failed_run_never_becomes_current(
    monkeypatch,
):
    container = FakeContainer()
    container.fail_upsert_at = 1
    monkeypatch.setattr(
        data_access,
        "get_contracts_container",
        lambda: container,
    )

    with pytest.raises(
        RuntimeError,
        match="write failed",
    ):
        data_access.save_risk_analysis_run(
            organization_id=ORG,
            version_id=VERSION_ID,
            run_id=RUN_ID,
            findings=[
                a_finding("finding-1", 0),
                a_finding("finding-2", 1),
            ],
            completed_at=datetime.now(timezone.utc),
        )

    assert container.patch_calls == []


def test_lists_only_current_run_findings(
    monkeypatch,
):
    container = FakeContainer()
    container.query_result = [
        {
            "id": "finding-1",
            "type": "risk_finding",
            "organizationId": ORG,
            "contractId": CONTRACT_ID,
            "versionId": VERSION_ID,
            "runId": RUN_ID,
            "findingOrder": 0,
            "findingType": "risky_language",
            "severity": "high",
            "category": "Termination Rights",
            "explanation": ("Immediate termination risk."),
            "status": "open",
            "decisions": [],
        }
    ]
    monkeypatch.setattr(
        data_access,
        "get_contracts_container",
        lambda: container,
    )

    findings = data_access.get_risk_findings(
        ORG,
        CONTRACT_ID,
        VERSION_ID,
        RUN_ID,
    )

    assert len(findings) == 1
    call = container.query_calls[0]
    assert call["partition_key"] == ORG
    assert {parameter["name"]: parameter["value"] for parameter in call["parameters"]} == {
        "@type": "risk_finding",
        "@contractId": CONTRACT_ID,
        "@versionId": VERSION_ID,
        "@runId": RUN_ID,
    }
    assert "ORDER BY c.findingOrder" in call["query"]


def test_atomically_updates_status_and_appends_audit(
    monkeypatch,
):
    container = FakeContainer()
    monkeypatch.setattr(
        data_access,
        "get_contracts_container",
        lambda: container,
    )
    decided_at = datetime(
        2026,
        9,
        2,
        9,
        0,
        tzinfo=timezone.utc,
    )
    replacement = "Either party may terminate with 60 days' notice."
    decision = FindingDecision(
        decision=DecisionType.OVERRIDE,
        decided_by="user-1",
        decided_at=decided_at,
        replacement_wording=replacement,
    )

    result = data_access.update_finding_decision(
        organization_id=ORG,
        finding_id="finding-1",
        status=FindingStatus.OVERRIDDEN,
        replacement_wording=replacement,
        decision=decision,
    )

    assert result["status"] == "overridden"
    assert len(container.patch_calls) == 1
    call = container.patch_calls[0]
    assert call["item"] == "finding-1"
    assert call["partition_key"] == ORG
    assert call["patch_operations"] == [
        {
            "op": "set",
            "path": "/status",
            "value": "overridden",
        },
        {
            "op": "set",
            "path": "/replacementWording",
            "value": replacement,
        },
        {
            "op": "add",
            "path": "/decisions/-",
            "value": {
                "decision": "override",
                "decidedBy": "user-1",
                "decidedAt": ("2026-09-02T09:00:00Z"),
                "replacementWording": replacement,
            },
        },
    ]
