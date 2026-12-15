from app.documents.enums import (
    FindingType,
    Severity,
)
from app.schemas.explanations import (
    ExplanationInputFinding,
)
from app.services import explanations as service


def test_generates_grounded_plain_language_explanations(
    monkeypatch,
):
    findings = [
        ExplanationInputFinding(
            finding_type=(FindingType.RISKY_LANGUAGE),
            category="Liability",
            severity=Severity.HIGH,
            evidence=("The supplier shall have unlimited liability."),
        ),
        ExplanationInputFinding(
            finding_type=(FindingType.MISSING_PROTECTION),
            category="Governing Law",
            severity=Severity.MEDIUM,
        ),
    ]

    captured = {}

    def fake_completion(
        prompt,
        system_prompt=None,
    ):
        captured["prompt"] = prompt
        captured["system_prompt"] = system_prompt

        return """
        {
          "explanations": [
            {
              "finding_index": 0,
              "explanation": "This wording creates unlimited financial exposure.",
              "evidence_used": "The supplier shall have unlimited liability."
            },
            {
              "finding_index": 1,
              "explanation": "Without governing law, the applicable legal rules may be unclear.",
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

    result = service.generate_finding_explanations(findings)

    assert len(result.explanations) == 2

    assert result.explanations[0].finding_index == 0
    assert "unlimited financial exposure" in (result.explanations[0].explanation)

    assert result.explanations[1].finding_index == 1
    assert "legal rules" in (result.explanations[1].explanation)

    assert "unlimited liability" in captured["prompt"]
    assert "Governing Law" in captured["prompt"]
    assert "plain language" in captured["system_prompt"]
