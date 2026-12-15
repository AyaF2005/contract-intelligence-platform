import json

from pydantic import ValidationError

from app.core.openai_client import get_completion
from app.documents.enums import FindingType
from app.schemas.severity import (
    SeverityAssessment,
    SeverityAssessmentResponse,
    SeverityInputFinding,
)

MAX_FINDINGS_PER_BATCH = 25

SYSTEM_PROMPT = """
You are a contract risk severity classifier.

Assign exactly one severity to every supplied finding:

- high: clear potential for major financial, legal,
  regulatory, operational, or rights-related harm
- medium: meaningful exposure or imbalance, but the
  impact is limited, conditional, or reasonably remediable
- low: minor drafting, clarity, or low-impact concern

Use high severity only when the potential consequences
are clearly substantial. Do not classify every finding
as high.

Also assign exactly one business_impact category to every
supplied finding:

- financial: primarily affects money - unlimited liability,
  missing payment protections, uncapped damages
- operational: primarily affects the ability to run the
  business or the relationship - termination rights,
  service continuity, delivery obligations
- compliance: primarily affects legal or regulatory
  standing - data protection, confidentiality,
  jurisdiction, statutory obligations

Pick the single closest category. If a finding could
reasonably fit more than one, pick the most direct cause
of harm.

Consider the finding type, category, and evidence when
evidence is available. A missing protection may not have
evidence because it is absent from the contract.

Return only valid JSON in this exact structure:

{
  "assessments": [
    {
      "finding_index": 0,
      "severity": "high",
      "business_impact": "financial"
    }
  ]
}

Return every supplied finding_index exactly once.
Do not add unknown indexes.
""".strip()


class InvalidSeverityInputError(Exception):
    """A finding does not contain the required input."""


class InvalidSeverityResponseError(Exception):
    """The AI severity response is invalid or incomplete."""


def validate_input_findings(
    findings: list[SeverityInputFinding],
) -> None:
    for finding in findings:
        if (
            finding.finding_type
            in {
                FindingType.RISKY_LANGUAGE,
                FindingType.UNFAIR_LANGUAGE,
            }
            and finding.evidence is None
        ):
            raise InvalidSeverityInputError


def batch_findings(
    findings: list[SeverityInputFinding],
    batch_size: int,
) -> list[tuple[int, list[SeverityInputFinding]]]:
    return [
        (
            start,
            findings[start : start + batch_size],
        )
        for start in range(
            0,
            len(findings),
            batch_size,
        )
    ]


def build_severity_prompt(
    findings: list[SeverityInputFinding],
    start_index: int,
) -> str:
    payload = {
        "findings": [
            {
                "finding_index": (start_index + local_index),
                **finding.model_dump(
                    mode="json",
                    exclude_none=True,
                ),
            }
            for local_index, finding in enumerate(findings)
        ]
    }

    return f"Classify the severity of every finding in this JSON payload.\n\n{json.dumps(payload)}"


def parse_severity_response(
    raw_response: str,
) -> SeverityAssessmentResponse:
    try:
        return SeverityAssessmentResponse.model_validate_json(raw_response)
    except ValidationError as error:
        raise InvalidSeverityResponseError from error


def validate_batch_assessments(
    response: SeverityAssessmentResponse,
    expected_indexes: set[int],
) -> None:
    returned_indexes = [assessment.finding_index for assessment in response.assessments]

    if len(returned_indexes) != len(set(returned_indexes)) or set(returned_indexes) != expected_indexes:
        raise InvalidSeverityResponseError


def assess_finding_severity(
    findings: list[SeverityInputFinding],
) -> SeverityAssessmentResponse:
    if not findings:
        return SeverityAssessmentResponse(assessments=[])

    validate_input_findings(findings)

    assessments: list[SeverityAssessment] = []

    for start_index, batch in batch_findings(
        findings,
        MAX_FINDINGS_PER_BATCH,
    ):
        prompt = build_severity_prompt(
            batch,
            start_index,
        )

        raw_response = get_completion(
            prompt,
            system_prompt=SYSTEM_PROMPT,
        )

        response = parse_severity_response(raw_response)

        expected_indexes = set(
            range(
                start_index,
                start_index + len(batch),
            )
        )

        validate_batch_assessments(
            response,
            expected_indexes,
        )

        assessments.extend(response.assessments)

    assessments.sort(key=lambda assessment: assessment.finding_index)

    return SeverityAssessmentResponse(assessments=assessments)
