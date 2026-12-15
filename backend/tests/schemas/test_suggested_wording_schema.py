import pytest
from pydantic import ValidationError

from app.documents.enums import (
    FindingType,
    Severity,
)
from app.schemas.suggested_wording import (
    SuggestedWording,
    SuggestedWordingInputFinding,
    SuggestedWordingResponse,
)


def test_accepts_suggested_wording_response():
    response = SuggestedWordingResponse(
        suggestions=[
            SuggestedWording(
                finding_index=0,
                suggested_wording=("Either party may terminate this agreement with 30 days' written notice."),
            )
        ]
    )

    assert response.suggestions[0].finding_index == 0
    assert (
        response.suggestions[0].suggested_wording == "Either party may terminate this agreement "
        "with 30 days' written notice."
    )


def test_allows_null_when_replacement_is_not_applicable():
    response = SuggestedWordingResponse(
        suggestions=[
            SuggestedWording(
                finding_index=0,
                suggested_wording=None,
            )
        ]
    )

    assert response.suggestions[0].suggested_wording is None


def test_accepts_supported_finding_types():
    for finding_type in (
        FindingType.RISKY_LANGUAGE,
        FindingType.UNFAIR_LANGUAGE,
        FindingType.MISSING_PROTECTION,
    ):
        finding = SuggestedWordingInputFinding(
            finding_type=finding_type,
            category="Termination Rights",
            severity=Severity.HIGH,
            explanation="The provision may expose one party to risk.",
            evidence="Either party may terminate immediately.",
        )

        assert finding.finding_type == finding_type


def test_rejects_unsupported_finding_type():
    with pytest.raises(ValidationError):
        SuggestedWordingInputFinding(
            finding_type=FindingType.MISSING_CLAUSE,
            category="Governing Law",
            severity=Severity.MEDIUM,
            explanation="The agreement lacks a governing-law provision.",
            evidence=None,
        )


def test_rejects_blank_suggested_wording():
    with pytest.raises(ValidationError):
        SuggestedWording(
            finding_index=0,
            suggested_wording="",
        )
