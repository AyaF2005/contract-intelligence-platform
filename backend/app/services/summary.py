"""
Generates a short AI summary of a contract and extracts a fixed set of key
fields (parties, effective date, termination date, governing law) by asking
the OpenAI model, then stores both against the version.

Unlike clause extraction, the prompt is built from the version's saved PAGE
documents rather than its plain full_text, with each page explicitly marked.
That is what lets the model report which page a field's value came from, so
the contract detail page can jump a field to its source -- full_text on its
own has no page boundaries to attribute an answer to.
"""

import json
import logging
from dataclasses import dataclass
from uuid import uuid4

from azure.cosmos import exceptions

from app.core.cosmos import get_chunks_container
from app.core.openai_client import get_completion
from app.data_access.summary import (
    get_summary_for_version,
    summary_document_id,
)
from app.documents.enums import SummaryFieldKey
from app.documents.shapes import SummaryDocument, SummaryFieldEditDocument, SummaryFieldValue, utc_now

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a contracts analyst. You write a short, plain-language summary "
    "of a contract and pull out a fixed set of key fields from it."
)

_FIELD_KEYS = [key.value for key in SummaryFieldKey]

_FIELDS_SCHEMA = ", ".join(f'"{key}": {{"value": "...", "page": N}} or null' for key in _FIELD_KEYS)

_INSTRUCTIONS = (
    "The contract below is split into pages, each marked with a line like "
    "\"=== PAGE 3 ===\".\n"
    "Respond with ONLY a JSON object of the form:\n"
    "{\n"
    '  "summary": "a short, plain-language summary of the contract, '
    'a few sentences",\n'
    '  "fields": {\n'
    f"    {_FIELDS_SCHEMA}\n"
    "  }\n"
    "}\n"
    "For \"parties\", give every party's name in one string, separated by "
    "semicolons.\n"
    "For a field that does not appear in the contract, use null for that "
    "field -- do not guess or invent a value.\n"
    '"page" is the page number (from the "=== PAGE N ===" markers) where '
    "that field's value appears. Omit \"page\" (or use null) if you are not "
    "sure which page it is on."
)

_SEPARATOR = "\n\n---\n\n"

_PAGE_MARKER = "=== PAGE {page_number} ===\n{text}"

# Bound the page-marked text sent to the model so that a large but valid PDF
# does not produce a request that exceeds the deployment's context window.
# Pages are kept whole (we truncate at a page boundary, not mid-page) so the
# model retains correct page attribution for whatever portion it does see.
# The value is conservative enough to stay well within GPT-4o's 128 k-token
# window even when the instructions + model response are added.
_MAX_SUMMARY_CHARS = 100_000


class SummaryGenerationError(RuntimeError):
    """The model's response could not be understood as a summary."""


@dataclass(frozen=True)
class SummaryResult:
    summary_text: str
    fields: list[SummaryFieldValue]


def build_page_marked_text(pages: list[dict]) -> str:
    """Join a version's saved pages (dicts with pageNumber/text) into one
    string with explicit page markers the model can refer back to.

    Stops adding pages once the accumulated text would exceed
    _MAX_SUMMARY_CHARS so the prompt stays within the model context window.
    Pages added up to that point are still correctly attributed; the
    truncation is logged as a warning so it is visible in traces.
    """
    parts: list[str] = []
    total = 0
    for page in pages:
        part = _PAGE_MARKER.format(
            page_number=page["pageNumber"],
            text=page["text"],
        )
        if total + len(part) > _MAX_SUMMARY_CHARS:
            logger.warning(
                "truncating summary input at page %s (%d chars so far, limit %d)",
                page["pageNumber"],
                total,
                _MAX_SUMMARY_CHARS,
            )
            break
        parts.append(part)
        total += len(part)
    return "\n\n".join(parts)


def generate_summary(page_marked_text: str) -> SummaryResult:
    """Ask the model to summarise the contract and extract its key fields.

    Pure: it calls the model but touches no storage. Every key in
    SummaryFieldKey is always present in the result -- one the model omits,
    sets to something unparseable, or explicitly reports missing all come
    back as a SummaryFieldValue with value=None, which the UI shows as a
    "missing" indicator rather than treating differently from a genuine gap.
    """
    prompt = f"{_INSTRUCTIONS}{_SEPARATOR}{page_marked_text}"
    answer = get_completion(prompt, system_prompt=SYSTEM_PROMPT)

    payload = _parse_payload(answer)
    summary_text = _parse_summary_text(payload)
    fields = _parse_fields(payload)

    return SummaryResult(summary_text=summary_text, fields=fields)


def _parse_payload(answer: str) -> dict:
    text = answer.strip()
    if text.startswith("```"):
        # drop a ```json ... ``` fence if the model wrapped its answer in one
        fenced = text.split("```")
        text = fenced[1] if len(fenced) > 1 else text
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[len("json"):]
        text = text.strip()

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as err:
        raise SummaryGenerationError(f"model did not return valid JSON: {err}") from err

    if not isinstance(payload, dict):
        raise SummaryGenerationError("model did not return a JSON object")

    return payload


def _parse_summary_text(payload: dict) -> str:
    summary_text = payload.get("summary")
    if not isinstance(summary_text, str) or not summary_text.strip():
        raise SummaryGenerationError('model response had no usable "summary" field')
    return summary_text.strip()


def _parse_fields(payload: dict) -> list[SummaryFieldValue]:
    raw_fields = payload.get("fields")
    if not isinstance(raw_fields, dict):
        raw_fields = {}

    fields: list[SummaryFieldValue] = []
    for key in SummaryFieldKey:
        fields.append(_parse_one_field(key, raw_fields.get(key.value)))
    return fields


def _parse_one_field(key: SummaryFieldKey, raw: object) -> SummaryFieldValue:
    if not isinstance(raw, dict):
        # covers null (missing field), a bare string, or any other shape
        # the model might return instead of the requested object -- all
        # treated the same as "the model didn't give us this field"
        return SummaryFieldValue(key=key, value=None, page_number=None)

    value = raw.get("value")
    if not isinstance(value, str) or not value.strip():
        return SummaryFieldValue(key=key, value=None, page_number=None)

    page = raw.get("page")
    page_number = page if isinstance(page, int) else None

    return SummaryFieldValue(key=key, value=value.strip(), page_number=page_number)


def save_summary(
    result: SummaryResult,
    version_id: str,
    contract_id: str,
    organization_id: str,
) -> SummaryDocument:
    """Store (or overwrite) the summary for one version."""
    document = SummaryDocument(
        id=summary_document_id(version_id),
        organization_id=organization_id,
        version_id=version_id,
        contract_id=contract_id,
        summary_text=result.summary_text,
        fields=result.fields,
    )
    get_chunks_container().upsert_item(document.to_item())
    return document


def generate_and_save_summary(
    organization_id: str,
    contract_id: str,
    version_id: str,
    pages: list[dict],
) -> SummaryDocument | None:
    """Generate the summary and fields from a version's pages and store them.

    Returns None (and stores nothing) when there are no pages to summarise,
    or when the model call/response fails -- callers in the processing
    pipeline treat that as "leave it ungenerated", not as a reason to fail
    the whole run, since this is an enrichment step, not a requirement for a
    contract to be usable.
    """
    if not pages:
        logger.warning("version %s has no pages to summarise", version_id)
        return None

    page_marked_text = build_page_marked_text(pages)

    try:
        result = generate_summary(page_marked_text)
    except (SummaryGenerationError, RuntimeError):
        logger.exception("summary generation failed for version %s", version_id)
        return None

    try:
        document = save_summary(result, version_id, contract_id, organization_id)
    except Exception:
        # A transient Cosmos error must not bubble up and mark the contract
        # as failed -- summaries are optional enrichment. The contract is
        # still usable without one; it can be regenerated on the next PATCH.
        logger.exception(
            "summary persistence failed for version %s; leaving ungenerated",
            version_id,
        )
        return None

    logger.info("generated summary for version %s", version_id)
    return document


class SummaryNotFoundError(RuntimeError):
    """No summary has been generated for this version yet."""


def edit_summary_field(
    organization_id: str,
    contract_id: str,
    version_id: str,
    field_key: SummaryFieldKey,
    new_value: str | None,
    edited_by: str,
) -> SummaryDocument:
    """Apply a manual correction to one field's value and log it.

    An empty/blank new_value is stored as None -- the same "missing"
    representation the AI extraction uses -- so a user can deliberately
    clear a wrong value back to a flagged-missing state, not just replace
    it with another string. The edit is always logged, even when the new
    value is identical to the old one: the PATCH call is itself the
    traceable action being recorded, not just the resulting diff.

    Raises SummaryNotFoundError if no summary exists yet for this version --
    there is nothing to edit until generation has run at least once.

    Uses an ETag-conditioned transactional batch: the updated summary document
    and the new audit record are written together atomically, and the
    conditional write detects a concurrent edit that landed between our read
    and our write.  If the ETag no longer matches, we retry from scratch so
    both the user's edit and the concurrent edit eventually land, each with
    its own audit row.
    """
    _MAX_RETRIES = 5
    for attempt in range(_MAX_RETRIES):
        stored = get_summary_for_version(organization_id, version_id)
        if stored is None:
            raise SummaryNotFoundError(version_id)

        document = SummaryDocument.model_validate(stored)
        field = next((f for f in document.fields if f.key == field_key), None)
        if field is None:
            raise SummaryNotFoundError(version_id)

        previous_value = field.value
        normalized_value = new_value.strip() if new_value and new_value.strip() else None
        now = utc_now()

        field.value = normalized_value
        field.edited_by = edited_by
        field.edited_at = now

        # Build the audit record inline so it is part of the same batch.
        audit_item = SummaryFieldEditDocument(
            id=f"{version_id}-summary-edit-{field_key.value}-{uuid4()}",
            organization_id=organization_id,
            version_id=version_id,
            contract_id=contract_id,
            field_key=field_key,
            previous_value=previous_value,
            new_value=normalized_value,
            edited_by=edited_by,
            edited_at=now,
        ).to_item()

        # Transactional batch: replace summary (ETag-conditioned) + create audit.
        # Both documents share the same organizationId partition key.
        try:
            get_chunks_container().execute_item_batch(
                batch_operations=[
                    ("replace", stored["id"], document.to_item(), {"if_match_etag": stored["_etag"]}),
                    ("create", audit_item, {}),
                ],
                partition_key=organization_id,
            )
        except exceptions.CosmosAccessConditionFailedError:
            if attempt == _MAX_RETRIES - 1:
                logger.warning(
                    "edit_summary_field gave up after %d retries (version %s, field %s)",
                    _MAX_RETRIES,
                    version_id,
                    field_key.value,
                )
                raise
            # A concurrent edit landed between our read and replace -- re-read
            # and retry so this edit is not silently lost.
            continue

        logger.info(
            "field %s on version %s edited by %s",
            field_key.value,
            version_id,
            edited_by,
        )
        return document

    # unreachable -- the loop either returns or raises on the last retry
    raise SummaryNotFoundError(version_id)  # pragma: no cover
