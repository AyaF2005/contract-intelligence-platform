from app.documents.enums import (
    BusinessImpact,
    FindingType,
    Severity,
)
from app.schemas.severity import SeverityInputFinding
from app.services import severity as service


def test_assigns_severity_to_each_finding(
    monkeypatch,
):
    findings = [
        SeverityInputFinding(
            finding_type=(FindingType.RISKY_LANGUAGE),
            category="Liability",
            evidence=("The supplier shall have unlimited liability."),
        ),
        SeverityInputFinding(
            finding_type=(FindingType.MISSING_PROTECTION),
            category="Governing Law",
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
          "assessments": [
            {
              "finding_index": 0,
              "severity": "high",
              "business_impact": "financial"
            },
            {
              "finding_index": 1,
              "severity": "medium",
              "business_impact": "compliance"
            }
          ]
        }
        """

    monkeypatch.setattr(
        service,
        "get_completion",
        fake_completion,
    )

    result = service.assess_finding_severity(findings)

    assert len(result.assessments) == 2

    assert result.assessments[0].finding_index == 0
    assert result.assessments[0].severity == Severity.HIGH
    assert result.assessments[0].business_impact == BusinessImpact.FINANCIAL
    assert result.assessments[1].finding_index == 1
    assert result.assessments[1].severity == Severity.MEDIUM
    assert result.assessments[1].business_impact == BusinessImpact.COMPLIANCE
    assert "unlimited liability" in captured["prompt"]
    assert "Governing Law" in captured["prompt"]
    assert "Use high severity only" in captured["system_prompt"]
