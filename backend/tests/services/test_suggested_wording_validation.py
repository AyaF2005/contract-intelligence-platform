import pytest

from app.documents.enums import (
    FindingType,
    Severity,
)
from app.schemas.suggested_wording import (
    SuggestedWordingInputFinding,
)
from app.services import suggested_wording as service


def risky_finding(
    evidence: str | None = ("The Company may terminate immediately."),
) -> SuggestedWordingInputFinding:
    return SuggestedWordingInputFinding(
        finding_type=FindingType.RISKY_LANGUAGE,
        category="Termination Rights",
        severity=Severity.HIGH,
        explanation=("The provision permits termination without giving the other party time to respond."),
        evidence=evidence,
    )


def missing_protection(
    evidence: str | None = None,
) -> SuggestedWordingInputFinding:
    return SuggestedWordingInputFinding(
        finding_type=FindingType.MISSING_PROTECTION,
        category="Governing Law",
        severity=Severity.MEDIUM,
        explanation=("The agreement does not identify which jurisdiction's law applies."),
        evidence=evidence,
    )


def test_rejects_invalid_json(monkeypatch):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: "Use a 30-day notice period.",
    )

    with pytest.raises(service.InvalidSuggestedWordingResponseError):
        service.generate_suggested_wording([risky_finding()])


def test_rejects_duplicate_finding_index(
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: (
            """
        {
          "suggestions": [
            {
              "finding_index": 0,
              "suggested_wording": "First suggestion.",
              "evidence_used":
                "The Company may terminate immediately."
            },
            {
              "finding_index": 0,
              "suggested_wording": "Second suggestion.",
              "evidence_used":
                "The Company may terminate immediately."
            }
          ]
        }
        """
        ),
    )

    with pytest.raises(service.InvalidSuggestedWordingResponseError):
        service.generate_suggested_wording([risky_finding()])


def test_rejects_missing_finding_index(
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: '{"suggestions": []}',
    )

    with pytest.raises(service.InvalidSuggestedWordingResponseError):
        service.generate_suggested_wording([risky_finding()])


def test_rejects_out_of_range_finding_index(
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: (
            """
        {
          "suggestions": [
            {
              "finding_index": 7,
              "suggested_wording": "Alternative wording.",
              "evidence_used":
                "The Company may terminate immediately."
            }
          ]
        }
        """
        ),
    )

    with pytest.raises(service.InvalidSuggestedWordingResponseError):
        service.generate_suggested_wording([risky_finding()])


def test_rejects_changed_evidence(monkeypatch):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: (
            """
        {
          "suggestions": [
            {
              "finding_index": 0,
              "suggested_wording": "Alternative wording.",
              "evidence_used":
                "The Company may terminate with notice."
            }
          ]
        }
        """
        ),
    )

    with pytest.raises(service.InvalidSuggestedWordingResponseError):
        service.generate_suggested_wording([risky_finding()])


def test_rejects_evidence_for_missing_protection(
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: (
            """
        {
          "suggestions": [
            {
              "finding_index": 0,
              "suggested_wording":
                "This agreement is governed by the laws of [Jurisdiction].",
              "evidence_used": "Invented contract text."
            }
          ]
        }
        """
        ),
    )

    with pytest.raises(service.InvalidSuggestedWordingResponseError):
        service.generate_suggested_wording([missing_protection()])


def test_rejects_risky_finding_without_evidence():
    with pytest.raises(service.InvalidSuggestedWordingResponseError):
        service.generate_suggested_wording([risky_finding(evidence=None)])


def test_rejects_missing_protection_with_evidence():
    with pytest.raises(service.InvalidSuggestedWordingResponseError):
        service.generate_suggested_wording([missing_protection(evidence="Invented contract text.")])


def test_empty_input_does_not_call_model(
    monkeypatch,
):
    def unexpected_completion(
        prompt,
        system_prompt=None,
    ):
        raise AssertionError("The model should not be called")

    monkeypatch.setattr(
        service,
        "get_completion",
        unexpected_completion,
    )

    response = service.generate_suggested_wording([])

    assert response.suggestions == []
