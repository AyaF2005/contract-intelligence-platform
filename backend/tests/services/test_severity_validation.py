import json

import pytest

from app.documents.enums import FindingType
from app.schemas.severity import SeverityInputFinding
from app.services import severity as service


def risky_finding() -> SeverityInputFinding:
    return SeverityInputFinding(
        finding_type=FindingType.RISKY_LANGUAGE,
        category="Liability",
        evidence="The supplier has unlimited liability.",
    )


def missing_finding(
    category: str = "Governing Law",
) -> SeverityInputFinding:
    return SeverityInputFinding(
        finding_type=(FindingType.MISSING_PROTECTION),
        category=category,
    )


def test_rejects_incomplete_assessments(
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
          "assessments": [
            {
              "finding_index": 0,
              "severity": "high"
            }
          ]
        }
        """
        ),
    )

    with pytest.raises(service.InvalidSeverityResponseError):
        service.assess_finding_severity(findings)


def test_rejects_duplicate_finding_indexes(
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
          "assessments": [
            {
              "finding_index": 0,
              "severity": "high"
            },
            {
              "finding_index": 0,
              "severity": "medium"
            }
          ]
        }
        """
        ),
    )

    with pytest.raises(service.InvalidSeverityResponseError):
        service.assess_finding_severity(findings)


def test_rejects_invalid_json(
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: "The finding is high severity.",
    )

    with pytest.raises(service.InvalidSeverityResponseError):
        service.assess_finding_severity([risky_finding()])


def test_risky_language_requires_evidence(
    monkeypatch,
):
    finding = SeverityInputFinding(
        finding_type=FindingType.RISKY_LANGUAGE,
        category="Liability",
    )

    def fail_if_ai_is_called(*args, **kwargs):
        raise AssertionError("OpenAI must not be called")

    monkeypatch.setattr(
        service,
        "get_completion",
        fail_if_ai_is_called,
    )

    with pytest.raises(service.InvalidSeverityInputError):
        service.assess_finding_severity([finding])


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

    result = service.assess_finding_severity([])

    assert result.assessments == []


def test_batches_findings_with_global_indexes(
    monkeypatch,
):
    findings = [
        missing_finding("Governing Law"),
        missing_finding("Dispute Resolution"),
        missing_finding("Data Protection"),
    ]

    monkeypatch.setattr(
        service,
        "MAX_FINDINGS_PER_BATCH",
        1,
    )

    prompts = []

    def fake_completion(
        prompt,
        system_prompt=None,
    ):
        prompts.append(prompt)

        payload = json.loads(prompt.split("\n\n", 1)[1])
        finding_index = payload["findings"][0]["finding_index"]

        return json.dumps(
            {
                "assessments": [
                    {
                        "finding_index": (finding_index),
                        "severity": "medium",
                        "business_impact": "operational",
                    }
                ]
            }
        )

    monkeypatch.setattr(
        service,
        "get_completion",
        fake_completion,
    )

    result = service.assess_finding_severity(findings)

    assert len(prompts) == 3
    assert [assessment.finding_index for assessment in result.assessments] == [0, 1, 2]
