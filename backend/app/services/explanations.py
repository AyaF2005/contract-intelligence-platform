import json

from pydantic import (
    BaseModel,
    Field,
    ValidationError,
)

from app.core.openai_client import get_completion
from app.documents.enums import FindingType
from app.schemas.explanations import (
    ExplanationInputFinding,
    FindingExplanation,
    FindingExplanationResponse,
)

MAX_FINDINGS_PER_BATCH = 25


SYSTEM_PROMPT = """
You are a contract-risk explanation assistant.

Write one short, user-facing explanation for every supplied
finding.

Requirements:

- Use plain language.
- Explain why the finding matters.
- Keep each explanation concise and under 500 characters.
- Do not provide legal advice.
- Do not invent contract wording, facts, or consequences.
- Do not reveal hidden reasoning or chain of thought.
- For risky_language and unfair_language, copy the supplied
  evidence exactly into evidence_used.
- For missing_protection, evidence_used must be null because
  the protection is absent.
- Return every finding_index exactly once.

Return only valid JSON in this exact structure:

{
  "explanations": [
    {
      "finding_index": 0,
      "explanation": "Short plain-language explanation.",
      "evidence_used": "Exact supplied evidence or null"
    }
  ]
}
""".strip()


class InvalidExplanationInputError(Exception):
    """A finding does not contain required input."""


class InvalidExplanationResponseError(Exception):
    """The AI explanation response is invalid."""


class GroundedExplanation(BaseModel):
    finding_index: int = Field(..., ge=0)
    explanation: str = Field(
        ...,
        min_length=1,
        max_length=500,
    )
    evidence_used: str | None = Field(
        default=None,
        min_length=1,
    )


class GroundedExplanationResponse(BaseModel):
    explanations: list[GroundedExplanation]


def validate_input_findings(
    findings: list[ExplanationInputFinding],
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
            raise InvalidExplanationInputError


def batch_findings(
    findings: list[ExplanationInputFinding],
    batch_size: int,
) -> list[tuple[int, list[ExplanationInputFinding]]]:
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


def build_explanation_prompt(
    findings: list[ExplanationInputFinding],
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

    return f"Explain why every finding matters using plain language.\n\n{json.dumps(payload)}"


def parse_explanation_response(
    raw_response: str,
) -> GroundedExplanationResponse:
    try:
        return GroundedExplanationResponse.model_validate_json(raw_response)
    except ValidationError as error:
        raise InvalidExplanationResponseError from error


def validate_batch_explanations(
    response: GroundedExplanationResponse,
    findings: list[ExplanationInputFinding],
    start_index: int,
) -> None:
    expected_indexes = set(
        range(
            start_index,
            start_index + len(findings),
        )
    )

    returned_indexes = [explanation.finding_index for explanation in response.explanations]

    if len(returned_indexes) != len(set(returned_indexes)) or set(returned_indexes) != expected_indexes:
        raise InvalidExplanationResponseError

    for explanation in response.explanations:
        local_index = explanation.finding_index - start_index
        finding = findings[local_index]

        if finding.finding_type == FindingType.MISSING_PROTECTION:
            if explanation.evidence_used is not None:
                raise InvalidExplanationResponseError
        elif explanation.evidence_used != finding.evidence:
            raise InvalidExplanationResponseError


def generate_finding_explanations(
    findings: list[ExplanationInputFinding],
) -> FindingExplanationResponse:
    if not findings:
        return FindingExplanationResponse(explanations=[])

    validate_input_findings(findings)

    explanations: list[FindingExplanation] = []

    for start_index, batch in batch_findings(
        findings,
        MAX_FINDINGS_PER_BATCH,
    ):
        prompt = build_explanation_prompt(
            batch,
            start_index,
        )

        raw_response = get_completion(
            prompt,
            system_prompt=SYSTEM_PROMPT,
        )

        response = parse_explanation_response(raw_response)

        validate_batch_explanations(
            response,
            batch,
            start_index,
        )

        explanations.extend(
            FindingExplanation(
                finding_index=(explanation.finding_index),
                explanation=(explanation.explanation),
            )
            for explanation in response.explanations
        )

    explanations.sort(key=lambda explanation: explanation.finding_index)

    return FindingExplanationResponse(explanations=explanations)
