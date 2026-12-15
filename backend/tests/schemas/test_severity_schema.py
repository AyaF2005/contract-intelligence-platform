import pytest
from pydantic import ValidationError

from app.documents.enums import BusinessImpact, FindingType, Severity
from app.schemas.severity import (
    SeverityAssessment,
    SeverityAssessmentResponse,
    SeverityInputFinding,
)


def test_accepts_valid_severity_assessment():
    response = SeverityAssessmentResponse(
        assessments=[
            SeverityAssessment(
                finding_index=0,
                severity=Severity.HIGH,
                business_impact=BusinessImpact.FINANCIAL,
            )
        ]
    )

    assert len(response.assessments) == 1
    assert response.assessments[0].finding_index == 0
    assert response.assessments[0].severity == Severity.HIGH
    assert response.assessments[0].business_impact == BusinessImpact.FINANCIAL


def test_rejects_severity_outside_supported_values():
    with pytest.raises(ValidationError):
        SeverityAssessment(
            finding_index=0,
            severity="critical",
        )


def test_missing_protection_input_does_not_require_evidence():
    finding = SeverityInputFinding(
        finding_type=(FindingType.MISSING_PROTECTION),
        category="Governing Law",
    )

    assert finding.evidence is None
