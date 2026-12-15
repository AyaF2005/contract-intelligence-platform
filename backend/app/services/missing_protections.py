import json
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
from app.schemas.missing_protections import (
    ContextReductionResponse,
    MissingProtectionFinding,
    MissingProtectionResponse,
    PresentProtection,
    ProtectionBatchResponse,
    ProtectionId,
)

MAX_BATCH_CHARACTERS = 24_000
MAX_REDUCE_CHARACTERS = 12_000


BATCH_SYSTEM_PROMPT = """
You are a contract protection extraction assistant.

For the supplied contract chunks:

1. Write a short summary of the contract context.
2. Identify legal protections explicitly present.

Use only the supplied contract text.
Do not report missing protections.
Do not invent text, facts, clauses, or chunk IDs.
Evidence must be copied exactly from the source chunk.

Use only these canonical protection identifiers:

- liability_cap
- termination_rights
- confidentiality_survival
- data_protection
- indemnification
- governing_law
- dispute_resolution

Return only valid JSON in this exact structure:

{
  "context_summary": "Short contract context summary",
  "protections": [
    {
      "protection_id": "liability_cap",
      "category": "Liability Cap",
      "evidence": "Exact text from the contract",
      "chunk_id": "chunk-id"
    }
  ]
}

If no protection is present, return an empty protections list,
but still provide the context summary.
""".strip()


CONTEXT_REDUCTION_SYSTEM_PROMPT = """
You are a contract context consolidation assistant.

Combine the supplied contract context summaries into one short,
accurate summary.

Preserve legally relevant contract context.
Do not identify missing protections.
Do not invent facts or contract language.

Return only valid JSON in this exact structure:

{
  "context_summary": "Consolidated contract context"
}
""".strip()


REDUCE_SYSTEM_PROMPT = """
You are a contract protection gap-analysis assistant.

You will receive:

- bounded context summaries collected across the contract
- canonical identifiers for protections already found

Identify important legal protections that appear to be missing
for this contract and its context.

Use only these canonical protection identifiers:

- liability_cap
- termination_rights
- confidentiality_survival
- data_protection
- indemnification
- governing_law
- dispute_resolution

Do not return protections that are already present.
Do not invent contract text or evidence.

Return only valid JSON in this exact structure:

{
  "findings": [
    {
      "finding_type": "missing_protection",
      "protection_id": "governing_law",
      "category": "Governing Law"
    }
  ]
}

If no important protection appears to be missing, return:

{"findings": []}
""".strip()


class ContractNotFoundError(Exception):
    """The contract or current version does not exist."""


class ContractNotReadyError(Exception):
    """The current version has not finished processing."""


class InvalidProtectionResponseError(Exception):
    """The AI response is invalid or cannot be parsed safely."""


def format_chunk(
    chunk: dict[str, Any],
) -> str:
    return f'<chunk id="{chunk["id"]}" page="{chunk.get("pageNumber")}">\n{chunk["text"]}\n</chunk>'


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


def build_batch_prompt(
    chunks: list[dict[str, Any]],
) -> str:
    contract_text = "\n\n".join(format_chunk(chunk) for chunk in chunks)

    return (
        "Summarize the context and identify legal "
        "protections explicitly present in these "
        "contract chunks.\n\n"
        f"{contract_text}"
    )


def parse_batch_response(
    raw_response: str,
) -> ProtectionBatchResponse:
    try:
        return ProtectionBatchResponse.model_validate_json(raw_response)
    except ValidationError as error:
        raise InvalidProtectionResponseError from error


def parse_context_reduction_response(
    raw_response: str,
) -> ContextReductionResponse:
    try:
        return ContextReductionResponse.model_validate_json(raw_response)
    except ValidationError as error:
        raise InvalidProtectionResponseError from error


def parse_missing_response(
    raw_response: str,
) -> MissingProtectionResponse:
    try:
        return MissingProtectionResponse.model_validate_json(raw_response)
    except ValidationError as error:
        raise InvalidProtectionResponseError from error


def get_grounded_present_protections(
    response: ProtectionBatchResponse,
    chunks: list[dict[str, Any]],
) -> list[PresentProtection]:
    """Return only protections grounded in source chunks."""
    chunks_by_id = {chunk["id"]: chunk for chunk in chunks}
    grounded_protections: list[PresentProtection] = []

    for protection in response.protections:
        source_chunk = chunks_by_id.get(protection.chunk_id)

        if source_chunk is None:
            continue

        if protection.evidence not in source_chunk["text"]:
            continue

        grounded_protections.append(protection)

    return grounded_protections


def protection_key(
    protection: PresentProtection,
) -> ProtectionId:
    return protection.protection_id


def build_context_reduction_prompt(
    context_summaries: list[str],
) -> str:
    payload = {
        "context_summaries": context_summaries,
    }

    return f"Consolidate these contract context summaries without adding new facts.\n\n{json.dumps(payload)}"


def batch_context_summaries(
    context_summaries: list[str],
    max_characters: int,
) -> list[list[str]]:
    batches: list[list[str]] = []
    current_batch: list[str] = []

    for summary in context_summaries:
        candidate = [
            *current_batch,
            summary,
        ]
        candidate_prompt = build_context_reduction_prompt(candidate)

        if current_batch and len(candidate_prompt) > max_characters:
            batches.append(current_batch)
            current_batch = [summary]
        else:
            current_batch = candidate

        single_prompt = build_context_reduction_prompt(current_batch)

        if len(single_prompt) > max_characters:
            raise InvalidProtectionResponseError

    if current_batch:
        batches.append(current_batch)

    return batches


def build_reduce_prompt(
    context_summaries: list[str],
    present_protections: list[PresentProtection],
) -> str:
    payload = {
        "context_summaries": context_summaries,
        "present_protections": [
            {
                "protection_id": (protection.protection_id.value),
                "category": protection.category,
            }
            for protection in present_protections
        ],
    }

    return (
        "Determine important legal protections "
        "that appear to be missing after reviewing "
        "this aggregated contract analysis.\n\n"
        f"{json.dumps(payload)}"
    )


def reduce_context_summaries(
    context_summaries: list[str],
    present_protections: list[PresentProtection],
    max_characters: int,
) -> list[str]:
    reduced_summaries = context_summaries

    while (
        len(
            build_reduce_prompt(
                reduced_summaries,
                present_protections,
            )
        )
        > max_characters
    ):
        summary_batches = batch_context_summaries(
            reduced_summaries,
            max_characters,
        )

        if len(summary_batches) >= len(reduced_summaries):
            raise InvalidProtectionResponseError

        next_level: list[str] = []

        for summary_batch in summary_batches:
            prompt = build_context_reduction_prompt(summary_batch)

            if len(prompt) > max_characters:
                raise (InvalidProtectionResponseError)

            raw_response = get_completion(
                prompt,
                system_prompt=(CONTEXT_REDUCTION_SYSTEM_PROMPT),
            )
            response = parse_context_reduction_response(raw_response)
            next_level.append(response.context_summary)

        reduced_summaries = next_level

    return reduced_summaries


def validate_and_deduplicate_missing_findings(
    response: MissingProtectionResponse,
    present_ids: set[ProtectionId],
) -> MissingProtectionResponse:
    findings: list[MissingProtectionFinding] = []
    seen_missing_ids: set[ProtectionId] = set()

    for finding in response.findings:
        key = finding.protection_id

        if key in present_ids:
            continue

        if key not in seen_missing_ids:
            seen_missing_ids.add(key)
            findings.append(finding)

    return MissingProtectionResponse(findings=findings)


def analyze_missing_protections_from_chunks(
    chunks: list[dict[str, Any]],
) -> MissingProtectionResponse:
    context_summaries: list[str] = []
    present_protections: list[PresentProtection] = []
    seen_protection_ids: set[ProtectionId] = set()

    for batch in batch_chunks(
        chunks,
        MAX_BATCH_CHARACTERS,
    ):
        batch_prompt = build_batch_prompt(batch)
        raw_batch_response = get_completion(
            batch_prompt,
            system_prompt=BATCH_SYSTEM_PROMPT,
        )
        batch_response = parse_batch_response(raw_batch_response)
        grounded_protections = get_grounded_present_protections(
            batch_response,
            batch,
        )

        context_summaries.append(batch_response.context_summary)

        for protection in grounded_protections:
            key = protection_key(protection)

            if key not in seen_protection_ids:
                seen_protection_ids.add(key)
                present_protections.append(protection)

    bounded_context_summaries = reduce_context_summaries(
        context_summaries,
        present_protections,
        MAX_REDUCE_CHARACTERS,
    )
    reduce_prompt = build_reduce_prompt(
        bounded_context_summaries,
        present_protections,
    )

    if len(reduce_prompt) > MAX_REDUCE_CHARACTERS:
        raise InvalidProtectionResponseError

    raw_missing_response = get_completion(
        reduce_prompt,
        system_prompt=REDUCE_SYSTEM_PROMPT,
    )
    missing_response = parse_missing_response(raw_missing_response)

    return validate_and_deduplicate_missing_findings(
        missing_response,
        seen_protection_ids,
    )


def identify_missing_protections(
    organization_id: str,
    contract_id: str,
) -> MissingProtectionResponse:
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

    if not chunks:
        return MissingProtectionResponse(findings=[])

    return analyze_missing_protections_from_chunks(chunks)


def identify_missing_protections_in_chunks(
    chunks: list[dict[str, Any]],
) -> MissingProtectionResponse:
    """Analyze missing protections using one fixed chunk set."""
    if not chunks:
        return MissingProtectionResponse(findings=[])

    return analyze_missing_protections_from_chunks(chunks)
