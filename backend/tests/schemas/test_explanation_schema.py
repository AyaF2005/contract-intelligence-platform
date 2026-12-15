import pytest
from pydantic import ValidationError

from app.documents.enums import (
    FindingType,
    Severity,
)
from app.schemas.explanations import (
    ExplanationInputFinding,
    FindingExplanation,
    FindingExplanationResponse,
)


def test_accepts_valid_finding_explanation():
    response = FindingExplanationResponse(
        explanations=[
            FindingExplanation(
                finding_index=0,
                explanation=("Unlimited liability could expose the supplier to substantial losses."),
            )
        ]
    )

    assert len(response.explanations) == 1
    assert response.explanations[0].finding_index == 0
    assert "substantial losses" in (response.explanations[0].explanation)


def test_rejects_empty_explanation():
    with pytest.raises(ValidationError):
        FindingExplanation(
            finding_index=0,
            explanation="",
        )


def test_missing_protection_input_does_not_require_evidence():
    finding = ExplanationInputFinding(
        finding_type=(FindingType.MISSING_PROTECTION),
        category="Governing Law",
        severity=Severity.MEDIUM,
    )

    assert finding.evidence is None
    assert finding.severity == Severity.MEDIUM
