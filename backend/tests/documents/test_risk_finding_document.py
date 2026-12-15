from datetime import datetime, timezone

from app.documents.enums import (
    BusinessImpact,
    DecisionType,
    DocumentType,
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


def a_finding() -> RiskFindingDocument:
    return RiskFindingDocument(
        id="finding-1",
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id=VERSION_ID,
        run_id=RUN_ID,
        finding_order=0,
        finding_type=FindingType.RISKY_LANGUAGE,
        severity=Severity.HIGH,
        business_impact=BusinessImpact.OPERATIONAL,
        category="Termination Rights",
        evidence=("The Company may terminate immediately."),
        chunk_id="chunk-1",
        page_number=1,
        explanation=("The provision permits immediate termination without notice."),
        suggested_wording=("The Company may terminate with 30 days' written notice."),
    )


def test_risk_finding_defaults_to_open():
    finding = a_finding()

    assert finding.type == DocumentType.RISK_FINDING
    assert finding.run_id == RUN_ID
    assert finding.finding_order == 0
    assert finding.status == FindingStatus.OPEN
    assert finding.decisions == []
    assert finding.replacement_wording is None


def test_serializes_risk_finding_for_cosmos():
    finding = a_finding()
    item = finding.to_item()

    assert item["type"] == "risk_finding"
    assert item["organizationId"] == ORG
    assert item["contractId"] == CONTRACT_ID
    assert item["versionId"] == VERSION_ID
    assert item["runId"] == RUN_ID
    assert item["findingOrder"] == 0
    assert item["findingType"] == "risky_language"
    assert item["severity"] == "high"
    assert item["businessImpact"] == "operational"
    assert item["chunkId"] == "chunk-1"
    assert item["pageNumber"] == 1
    assert item["status"] == "open"
    assert item["decisions"] == []


def test_serializes_decision_audit_history():
    decided_at = datetime(
        2026,
        9,
        2,
        9,
        30,
        tzinfo=timezone.utc,
    )
    finding = a_finding()
    finding.status = FindingStatus.OVERRIDDEN
    finding.replacement_wording = "Either party may terminate with 60 days' notice."
    finding.decisions.append(
        FindingDecision(
            decision=DecisionType.OVERRIDE,
            decided_by="user-1",
            decided_at=decided_at,
            replacement_wording=("Either party may terminate with 60 days' notice."),
        )
    )

    item = finding.to_item()

    assert item["status"] == "overridden"
    assert item["replacementWording"] == ("Either party may terminate with 60 days' notice.")
    assert item["decisions"] == [
        {
            "decision": "override",
            "decidedBy": "user-1",
            "decidedAt": ("2026-09-02T09:30:00Z"),
            "replacementWording": ("Either party may terminate with 60 days' notice."),
        }
    ]
