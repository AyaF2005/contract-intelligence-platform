import pytest

from app.documents.enums import (
    FindingType,
    Severity,
)
from app.schemas.explanations import (
    ExplanationInputFinding,
)
from app.services import explanations as service


def risky_finding(
    evidence: str | None = ("The supplier has unlimited liability."),
) -> ExplanationInputFinding:
    return ExplanationInputFinding(
        finding_type=FindingType.RISKY_LANGUAGE,
        category="Liability",
        severity=Severity.HIGH,
        evidence=evidence,
    )


def missing_finding() -> ExplanationInputFinding:
    return ExplanationInputFinding(
        finding_type=(FindingType.MISSING_PROTECTION),
        category="Governing Law",
        severity=Severity.MEDIUM,
    )


def test_rejects_changed_source_evidence(
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: (
            """
        {
          "explanations": [
            {
              "finding_index": 0,
              "explanation": "This creates major financial exposure.",
              "evidence_used": "The supplier has limited liability."
            }
          ]
        }
        """
        ),
    )

    with pytest.raises(service.InvalidExplanationResponseError):
        service.generate_finding_explanations([risky_finding()])


def test_missing_protection_rejects_invented_evidence(
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: (
            """
        {
          "explanations": [
            {
              "finding_index": 0,
              "explanation": "The applicable law is unclear.",
              "evidence_used": "No governing law applies."
            }
          ]
        }
        """
        ),
    )

    with pytest.raises(service.InvalidExplanationResponseError):
        service.generate_finding_explanations([missing_finding()])


def test_rejects_incomplete_explanations(
    monkeypatch,
):
    findings = [
        risky_finding(),
        missing_finding(),
    ]

    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: (
            """
        {
          "explanations": [
            {
              "finding_index": 0,
              "explanation": "This creates major financial exposure.",
              "evidence_used": "The supplier has unlimited liability."
            }
          ]
        }
        """
        ),
    )

    with pytest.raises(service.InvalidExplanationResponseError):
        service.generate_finding_explanations(findings)


def test_rejects_invalid_json(
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: "This clause is risky.",
    )

    with pytest.raises(service.InvalidExplanationResponseError):
        service.generate_finding_explanations([risky_finding()])


def test_risky_language_requires_evidence(
    monkeypatch,
):
    def fail_if_ai_is_called(*args, **kwargs):
        raise AssertionError("OpenAI must not be called")

    monkeypatch.setattr(
        service,
        "get_completion",
        fail_if_ai_is_called,
    )

    with pytest.raises(service.InvalidExplanationInputError):
        service.generate_finding_explanations([risky_finding(evidence=None)])


def test_empty_findings_do_not_call_ai(
    monkeypatch,
):
    def fail_if_ai_is_called(*args, **kwargs):
        raise AssertionError("OpenAI must not be called")

    monkeypatch.setattr(
        service,
        "get_completion",
        fail_if_ai_is_called,
    )

    result = service.generate_finding_explanations([])

    assert result.explanations == []
