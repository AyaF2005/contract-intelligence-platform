import json

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
)

from app.core.openai_client import get_completion
from app.documents.enums import FindingType
from app.schemas.suggested_wording import (
    SuggestedWording,
    SuggestedWordingInputFinding,
    SuggestedWordingResponse,
)

MAX_FINDINGS_PER_BATCH = 25

SYSTEM_PROMPT = """
You are a contract drafting assistant.

For each supplied risk finding, provide concise alternative contract
wording that reduces the identified risk when a responsible alternative
can be drafted.

Rules:

- Use the finding's category, severity, explanation, and evidence.
- For risky or unfair language, preserve the general commercial intent
  while drafting clearer and more balanced wording.
- For a missing protection, draft a neutral provision that adds the
  identified protection.
- Do not invent party names, dates, monetary amounts, jurisdictions,
  governing institutions, or business facts.
- Use clear placeholders such as [Party], [Amount], or [Jurisdiction]
  when specific information is required.
- Return null when responsible alternative wording cannot be drafted
  from the supplied information.
- Do not provide legal advice.
- Do not include reasoning outside the requested JSON.
- For risky or unfair language, evidence_used must exactly match the
  supplied evidence.
- For a missing protection, evidence_used must be null.

Return only valid JSON in this exact structure:

{
  "suggestions": [
    {
      "finding_index": 0,
      "suggested_wording": "Alternative contract wording or null",
      "evidence_used": "Exact supplied evidence or null"
    }
  ]
}
""".strip()


class InvalidSuggestedWordingResponseError(Exception):
    """The AI response is invalid, incomplete, or not grounded."""


class _GroundedSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_index: int = Field(..., ge=0)
    suggested_wording: str | None = Field(
        default=None,
        min_length=1,
        max_length=1500,
    )
    evidence_used: str | None = Field(
        default=None,
        min_length=1,
    )


class _GroundedSuggestionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suggestions: list[_GroundedSuggestion]


def build_prompt(
    indexed_findings: list[tuple[int, SuggestedWordingInputFinding]],
) -> str:
    payload = {
        "findings": [
            {
                "finding_index": finding_index,
                "finding_type": (finding.finding_type.value),
                "category": finding.category,
                "severity": finding.severity.value,
                "explanation": finding.explanation,
                "evidence": finding.evidence,
            }
            for finding_index, finding in indexed_findings
        ]
    }

    return f"Draft suggested alternative wording for each finding.\n\n{json.dumps(payload)}"


def parse_response(
    raw_response: str,
) -> _GroundedSuggestionResponse:
    try:
        return _GroundedSuggestionResponse.model_validate_json(raw_response)
    except ValidationError as error:
        raise InvalidSuggestedWordingResponseError from error


def validate_input_finding(
    finding: SuggestedWordingInputFinding,
) -> None:
    if (
        finding.finding_type
        in {
            FindingType.RISKY_LANGUAGE,
            FindingType.UNFAIR_LANGUAGE,
        }
        and finding.evidence is None
    ):
        raise InvalidSuggestedWordingResponseError

    if finding.finding_type == FindingType.MISSING_PROTECTION and finding.evidence is not None:
        raise InvalidSuggestedWordingResponseError


def validate_batch_response(
    response: _GroundedSuggestionResponse,
    indexed_findings: list[tuple[int, SuggestedWordingInputFinding]],
) -> None:
    findings_by_index = dict(indexed_findings)
    expected_indexes = set(findings_by_index)
    returned_indexes: set[int] = set()

    for suggestion in response.suggestions:
        finding_index = suggestion.finding_index

        if finding_index in returned_indexes:
            raise InvalidSuggestedWordingResponseError

        finding = findings_by_index.get(finding_index)
        if finding is None:
            raise InvalidSuggestedWordingResponseError

        if finding.finding_type == FindingType.MISSING_PROTECTION:
            if suggestion.evidence_used is not None:
                raise InvalidSuggestedWordingResponseError
        elif suggestion.evidence_used != finding.evidence:
            raise InvalidSuggestedWordingResponseError

        returned_indexes.add(finding_index)

    if returned_indexes != expected_indexes:
        raise InvalidSuggestedWordingResponseError


def batch_indexed_findings(
    findings: list[SuggestedWordingInputFinding],
) -> list[list[tuple[int, SuggestedWordingInputFinding]]]:
    indexed_findings = list(enumerate(findings))

    return [
        indexed_findings[start : start + MAX_FINDINGS_PER_BATCH]
        for start in range(
            0,
            len(indexed_findings),
            MAX_FINDINGS_PER_BATCH,
        )
    ]


def generate_suggested_wording(
    findings: list[SuggestedWordingInputFinding],
) -> SuggestedWordingResponse:
    if not findings:
        return SuggestedWordingResponse(suggestions=[])

    for finding in findings:
        validate_input_finding(finding)

    suggestions: list[SuggestedWording] = []

    for batch in batch_indexed_findings(findings):
        prompt = build_prompt(batch)
        raw_response = get_completion(
            prompt,
            system_prompt=SYSTEM_PROMPT,
        )
        response = parse_response(raw_response)

        validate_batch_response(
            response,
            batch,
        )

        suggestions.extend(
            SuggestedWording(
                finding_index=suggestion.finding_index,
                suggested_wording=(suggestion.suggested_wording),
            )
            for suggestion in response.suggestions
        )

    suggestions.sort(key=lambda suggestion: suggestion.finding_index)

    return SuggestedWordingResponse(suggestions=suggestions)
