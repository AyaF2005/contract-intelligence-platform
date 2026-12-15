import json

from app.documents.enums import (
    FindingType,
    Severity,
)
from app.schemas.suggested_wording import (
    SuggestedWordingInputFinding,
)
from app.services import suggested_wording as service


def risky_finding() -> SuggestedWordingInputFinding:
    return SuggestedWordingInputFinding(
        finding_type=FindingType.RISKY_LANGUAGE,
        category="Termination Rights",
        severity=Severity.HIGH,
        explanation=("The provision permits termination without giving the other party time to respond."),
        evidence="The Company may terminate immediately.",
    )


def missing_protection() -> SuggestedWordingInputFinding:
    return SuggestedWordingInputFinding(
        finding_type=FindingType.MISSING_PROTECTION,
        category="Governing Law",
        severity=Severity.MEDIUM,
        explanation=("The agreement does not identify which jurisdiction's law applies."),
        evidence=None,
    )


def test_generates_suggested_wording_for_findings(
    monkeypatch,
):
    prompts = []

    def fake_completion(
        prompt,
        system_prompt=None,
    ):
        prompts.append(prompt)
        return """
        {
          "suggestions": [
            {
              "finding_index": 0,
              "suggested_wording":
                "The Company may terminate this agreement with 30 days' written notice.",
              "evidence_used":
                "The Company may terminate immediately."
            },
            {
              "finding_index": 1,
              "suggested_wording":
                "This agreement is governed by the laws of [Jurisdiction].",
              "evidence_used": null
            }
          ]
        }
        """

    monkeypatch.setattr(
        service,
        "get_completion",
        fake_completion,
    )

    response = service.generate_suggested_wording(
        [
            risky_finding(),
            missing_protection(),
        ]
    )

    assert len(prompts) == 1
    assert "The Company may terminate immediately." in prompts[0]
    assert "Governing Law" in prompts[0]
    assert len(response.suggestions) == 2
    assert (
        response.suggestions[0].suggested_wording == "The Company may terminate this agreement "
        "with 30 days' written notice."
    )
    assert response.suggestions[1].suggested_wording == "This agreement is governed by the laws of [Jurisdiction]."


def test_allows_no_suggestion_when_not_applicable(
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
              "suggested_wording": null,
              "evidence_used":
                "The Company may terminate immediately."
            }
          ]
        }
        """
        ),
    )

    response = service.generate_suggested_wording([risky_finding()])

    assert response.suggestions[0].suggested_wording is None


def test_splits_findings_into_bounded_batches(
    monkeypatch,
):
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
        payload = json.loads(prompt.split("\n\n", maxsplit=1)[1])
        finding_index = payload["findings"][0]["finding_index"]

        return json.dumps(
            {
                "suggestions": [
                    {
                        "finding_index": finding_index,
                        "suggested_wording": None,
                        "evidence_used": (payload["findings"][0]["evidence"]),
                    }
                ]
            }
        )

    monkeypatch.setattr(
        service,
        "get_completion",
        fake_completion,
    )

    response = service.generate_suggested_wording(
        [
            risky_finding(),
            missing_protection(),
        ]
    )

    assert len(prompts) == 2
    assert len(response.suggestions) == 2
    assert [suggestion.finding_index for suggestion in response.suggestions] == [0, 1]
