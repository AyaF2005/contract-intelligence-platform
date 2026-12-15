from typing import Any

from pydantic import ValidationError

from app.core.openai_client import get_completion
from app.data_access.chunks import (
    get_chunks_for_version,
)
from app.data_access.contracts import (
    get_current_version_for_contract,
)
from app.documents.enums import ProcessingStatus
from app.schemas.risks import (
    RiskIdentificationFinding,
    RiskIdentificationResponse,
)

MAX_BATCH_CHARACTERS = 24_000

SYSTEM_PROMPT = """
You are a contract risk identification assistant.

Identify only:
- risky_language
- unfair_language

Use only the supplied contract chunks.
Do not invent text, facts, clauses, or chunk IDs.
The evidence must be copied exactly from the supplied contract text.

Return only valid JSON in this exact structure:
{
  "findings": [
    {
      "finding_type": "risky_language",
      "category": "Liability",
      "evidence": "Exact text from the contract",
      "chunk_id": "chunk-id",
      "page_number": 1
    }
  ]
}

If no risky or unfair language is found, return:
{"findings": []}
""".strip()


class ContractNotFoundError(Exception):
    """The contract or its current version does not exist."""


class ContractNotReadyError(Exception):
    """The current version has not finished processing."""


class InvalidRiskResponseError(Exception):
    """The AI risk response cannot be parsed safely."""


def format_chunk(
    chunk: dict[str, Any],
) -> str:
    return f'<chunk id="{chunk["id"]}" page="{chunk.get("pageNumber")}">\n{chunk["text"]}\n</chunk>'


def build_risk_prompt(
    chunks: list[dict[str, Any]],
) -> str:
    contract_text = "\n\n".join(format_chunk(chunk) for chunk in chunks)

    return f"Identify risky or unfair contract language in these chunks.\n\n{contract_text}"


def batch_chunks(
    chunks: list[dict[str, Any]],
    max_characters: int,
) -> list[list[dict[str, Any]]]:
    batches: list[list[dict[str, Any]]] = []
    current_batch: list[dict[str, Any]] = []
    current_size = 0

    for chunk in chunks:
        chunk_size = len(format_chunk(chunk))

        if current_batch and current_size + chunk_size > max_characters:
            batches.append(current_batch)
            current_batch = []
            current_size = 0

        current_batch.append(chunk)
        current_size += chunk_size

    if current_batch:
        batches.append(current_batch)

    return batches


def parse_risk_response(
    raw_response: str,
) -> RiskIdentificationResponse:
    try:
        return RiskIdentificationResponse.model_validate_json(raw_response)
    except ValidationError as error:
        raise InvalidRiskResponseError from error


def get_grounded_findings(
    response: RiskIdentificationResponse,
    chunks: list[dict[str, Any]],
) -> list[RiskIdentificationFinding]:
    """Return only findings grounded in their source chunks."""
    chunks_by_id = {chunk["id"]: chunk for chunk in chunks}
    grounded_findings: list[RiskIdentificationFinding] = []

    for finding in response.findings:
        source_chunk = chunks_by_id.get(finding.chunk_id)

        if source_chunk is None:
            continue

        if finding.evidence not in source_chunk["text"]:
            continue

        finding.page_number = source_chunk.get("pageNumber")
        grounded_findings.append(finding)

    return grounded_findings


def finding_key(
    finding: RiskIdentificationFinding,
) -> tuple[str, str, str, str]:
    return (
        finding.finding_type.value,
        finding.category.casefold(),
        finding.evidence,
        finding.chunk_id,
    )


def identify_risks_in_chunks(
    chunks: list[dict[str, Any]],
) -> RiskIdentificationResponse:
    """Analyze exactly the supplied immutable version chunks."""
    if not chunks:
        return RiskIdentificationResponse(findings=[])

    batches = batch_chunks(
        chunks,
        MAX_BATCH_CHARACTERS,
    )
    merged_findings: list[RiskIdentificationFinding] = []
    seen_findings: set[tuple[str, str, str, str]] = set()

    for batch in batches:
        prompt = build_risk_prompt(batch)
        raw_response = get_completion(
            prompt,
            system_prompt=SYSTEM_PROMPT,
        )
        response = parse_risk_response(raw_response)
        grounded_findings = get_grounded_findings(
            response,
            batch,
        )

        for finding in grounded_findings:
            key = finding_key(finding)

            if key not in seen_findings:
                seen_findings.add(key)
                merged_findings.append(finding)

    return RiskIdentificationResponse(findings=merged_findings)


def identify_contract_risks(
    organization_id: str,
    contract_id: str,
) -> RiskIdentificationResponse:
    """Compatibility entry point for current-version analysis."""
    version = get_current_version_for_contract(
        organization_id,
        contract_id,
    )

    if version is None:
        raise ContractNotFoundError

    if version.get("processingStatus") != ProcessingStatus.DONE.value:
        raise ContractNotReadyError

    chunks = get_chunks_for_version(
        organization_id,
        version["id"],
    )

    return identify_risks_in_chunks(chunks)
