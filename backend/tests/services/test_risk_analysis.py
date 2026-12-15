from types import SimpleNamespace

import pytest

from app.documents.enums import (
    BusinessImpact,
    FindingStatus,
    FindingType,
    Severity,
)
from app.schemas.explanations import (
    FindingExplanation,
    FindingExplanationResponse,
)
from app.schemas.missing_protections import (
    MissingProtectionFinding,
    MissingProtectionResponse,
    ProtectionId,
)
from app.schemas.risks import (
    RiskIdentificationFinding,
    RiskIdentificationResponse,
)
from app.schemas.severity import (
    SeverityAssessment,
    SeverityAssessmentResponse,
)
from app.schemas.suggested_wording import (
    SuggestedWording,
    SuggestedWordingResponse,
)
from app.services import risk_analysis as service

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"
VERSION_ID = "version-1"
RUN_ID = "risk-run-1"

CHUNKS = [
    {
        "id": "chunk-1",
        "text": ("The Company may terminate immediately."),
        "pageNumber": 1,
        "chunkOrder": 0,
    }
]


def risk_response() -> RiskIdentificationResponse:
    return RiskIdentificationResponse(
        findings=[
            RiskIdentificationFinding(
                finding_type=(FindingType.RISKY_LANGUAGE),
                category="Termination Rights",
                evidence=("The Company may terminate immediately."),
                chunk_id="chunk-1",
                page_number=1,
            )
        ]
    )


def missing_response() -> MissingProtectionResponse:
    return MissingProtectionResponse(
        findings=[
            MissingProtectionFinding(
                finding_type=(FindingType.MISSING_PROTECTION),
                protection_id=(ProtectionId.GOVERNING_LAW),
                category="Governing Law",
            )
        ]
    )


def stub_identification(monkeypatch):
    captured = {}

    def fake_risks(chunks):
        captured["risk_chunks"] = chunks
        return risk_response()

    def fake_missing(chunks):
        captured["missing_chunks"] = chunks
        return missing_response()

    monkeypatch.setattr(
        service,
        "identify_risks_in_chunks",
        fake_risks,
    )
    monkeypatch.setattr(
        service,
        "identify_missing_protections_in_chunks",
        fake_missing,
    )
    monkeypatch.setattr(
        service,
        "uuid4",
        lambda: SimpleNamespace(hex=RUN_ID),
    )

    return captured


def test_analyzes_one_fixed_version_and_commits_run(
    monkeypatch,
):
    captured = stub_identification(monkeypatch)

    def fake_severity(findings):
        captured["severity_inputs"] = findings
        return SeverityAssessmentResponse(
            assessments=[
                SeverityAssessment(
                    finding_index=0,
                    severity=Severity.HIGH,
                    business_impact=BusinessImpact.OPERATIONAL,
                ),
                SeverityAssessment(
                    finding_index=1,
                    severity=Severity.MEDIUM,
                    business_impact=BusinessImpact.COMPLIANCE,
                ),
            ]
        )

    def fake_explanations(findings):
        captured["explanation_inputs"] = findings
        return FindingExplanationResponse(
            explanations=[
                FindingExplanation(
                    finding_index=0,
                    explanation=("The provision allows immediate termination without notice."),
                ),
                FindingExplanation(
                    finding_index=1,
                    explanation=("The agreement does not state which law governs it."),
                ),
            ]
        )

    def fake_wording(findings):
        captured["wording_inputs"] = findings
        return SuggestedWordingResponse(
            suggestions=[
                SuggestedWording(
                    finding_index=0,
                    suggested_wording=("The Company may terminate with 30 days' written notice."),
                ),
                SuggestedWording(
                    finding_index=1,
                    suggested_wording=("This agreement is governed by the laws of [Jurisdiction]."),
                ),
            ]
        )

    def fake_save(
        organization_id,
        version_id,
        run_id,
        findings,
        completed_at,
    ):
        captured["saved"] = {
            "organization_id": organization_id,
            "version_id": version_id,
            "run_id": run_id,
            "findings": findings,
            "completed_at": completed_at,
        }

    monkeypatch.setattr(
        service,
        "assess_finding_severity",
        fake_severity,
    )
    monkeypatch.setattr(
        service,
        "generate_finding_explanations",
        fake_explanations,
    )
    monkeypatch.setattr(
        service,
        "generate_suggested_wording",
        fake_wording,
    )
    monkeypatch.setattr(
        service,
        "save_risk_analysis_run",
        fake_save,
    )

    result = service.analyze_and_store_version_risks(
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id=VERSION_ID,
        chunks=CHUNKS,
    )

    assert captured["risk_chunks"] is CHUNKS
    assert captured["missing_chunks"] is CHUNKS
    assert len(result) == 2

    risky = result[0]
    assert risky.organization_id == ORG
    assert risky.contract_id == CONTRACT_ID
    assert risky.version_id == VERSION_ID
    assert risky.run_id == RUN_ID
    assert risky.finding_order == 0
    assert risky.status == FindingStatus.OPEN
    assert risky.severity == Severity.HIGH
    assert risky.chunk_id == "chunk-1"

    missing = result[1]
    assert missing.run_id == RUN_ID
    assert missing.finding_order == 1
    assert missing.severity == Severity.MEDIUM
    assert missing.evidence is None
    assert missing.protection_id == (ProtectionId.GOVERNING_LAW.value)
    assert missing.business_impact == BusinessImpact.COMPLIANCE

    saved = captured["saved"]
    assert saved["organization_id"] == ORG
    assert saved["version_id"] == VERSION_ID
    assert saved["run_id"] == RUN_ID
    assert saved["findings"] == result


def test_empty_analysis_commits_empty_run(
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "identify_risks_in_chunks",
        lambda chunks: RiskIdentificationResponse(findings=[]),
    )
    monkeypatch.setattr(
        service,
        "identify_missing_protections_in_chunks",
        lambda chunks: MissingProtectionResponse(findings=[]),
    )
    monkeypatch.setattr(
        service,
        "uuid4",
        lambda: SimpleNamespace(hex="empty-run"),
    )

    captured = {}

    def fake_save(
        organization_id,
        version_id,
        run_id,
        findings,
        completed_at,
    ):
        captured["run_id"] = run_id
        captured["findings"] = findings

    monkeypatch.setattr(
        service,
        "save_risk_analysis_run",
        fake_save,
    )

    result = service.analyze_and_store_version_risks(
        ORG,
        CONTRACT_ID,
        VERSION_ID,
        CHUNKS,
    )

    assert result == []
    assert captured == {
        "run_id": "empty-run",
        "findings": [],
    }


def test_failed_enrichment_does_not_commit_run(
    monkeypatch,
):
    stub_identification(monkeypatch)
    monkeypatch.setattr(
        service,
        "assess_finding_severity",
        lambda findings: (_ for _ in ()).throw(RuntimeError("AI failure")),
    )

    committed = []
    monkeypatch.setattr(
        service,
        "save_risk_analysis_run",
        lambda *args, **kwargs: committed.append(True),
    )

    with pytest.raises(
        RuntimeError,
        match="AI failure",
    ):
        service.analyze_and_store_version_risks(
            ORG,
            CONTRACT_ID,
            VERSION_ID,
            CHUNKS,
        )

    assert committed == []
