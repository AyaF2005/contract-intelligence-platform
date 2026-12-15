"""
Detects a contract's type (NDA, employment, lease, vendor, and so on) by
asking the OpenAI model, then stores it on the contract.

Runs as part of the same processing pass as the rest of the AI pipeline
(clause extraction, and eventually the summary). The model is asked to pick
from a fixed set of labels -- unlike clause extraction, where the model's own
wording is kept verbatim -- because the contracts list filters by this value
and a dropdown needs a closed set of options to offer.
"""

import json
import logging
from dataclasses import dataclass

from azure.core import MatchConditions
from azure.cosmos import exceptions

from app.core.cosmos import get_contracts_container
from app.core.openai_client import get_completion
from app.documents.enums import ContractType, ContractTypeSource, DocumentType
from app.documents.shapes import ContractDocument

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a contracts analyst. You classify a contract's overall type "
    "based on its text."
)

_ALLOWED_TYPES = [t.value for t in ContractType]

_INSTRUCTIONS = (
    "Classify the contract below into exactly one of these types:\n"
    f"{', '.join(_ALLOWED_TYPES)}\n"
    "Use \"other\" only if none of the other types reasonably fit.\n"
    "Respond with ONLY a JSON object of the form:\n"
    '  {"type": "<one of the types above>"}\n'
)

_SEPARATOR = "\n\n---\n\n"

# Classification only needs enough of the contract to identify its type --
# the title, recitals, and opening clauses are almost always where that's
# evident. Bounding the input (rather than sending the whole document, which
# can run to hundreds of pages) keeps the request well under the model's
# context window regardless of how large the source PDF is. Without this, a
# sufficiently large valid contract would produce a request that fails
# outright and, since that failure path currently leaves the contract
# unclassified, would never get classified on any later attempt either.
_MAX_INPUT_CHARS = 20_000


class ClassificationError(RuntimeError):
    """The model's response could not be understood as a contract type."""


@dataclass(frozen=True)
class ClassificationResult:
    contract_type: ContractType
    # exactly what the model answered, before it was mapped/validated --
    # kept for debugging a bad classification, never shown to the user
    raw_answer: str


def _bound_text(full_text: str) -> str:
    if len(full_text) <= _MAX_INPUT_CHARS:
        return full_text
    return full_text[:_MAX_INPUT_CHARS]


def classify_contract(full_text: str) -> ClassificationResult:
    """Ask the model what type of contract ``full_text`` is.

    Pure: it calls the model but touches no storage. Always returns a valid
    ContractType -- an answer the model returns that isn't one of the
    allowed labels is mapped to OTHER rather than raising, since a
    classification pass that can't confidently label a document should not
    be treated the same as one that failed outright.
    """
    prompt = f"{_INSTRUCTIONS}{_SEPARATOR}{_bound_text(full_text)}"
    answer = get_completion(prompt, system_prompt=SYSTEM_PROMPT)

    raw_type = _parse_type(answer)
    contract_type = _to_contract_type(raw_type)
    return ClassificationResult(contract_type=contract_type, raw_answer=answer)


def _parse_type(answer: str) -> str:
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
        raise ClassificationError(f"model did not return valid JSON: {err}") from err

    if not isinstance(payload, dict):
        raise ClassificationError("model did not return a JSON object")

    raw_type = payload.get("type")
    if not isinstance(raw_type, str) or not raw_type.strip():
        raise ClassificationError("model response had no usable \"type\" field")

    return raw_type.strip()


def _to_contract_type(raw_type: str) -> ContractType:
    normalized = raw_type.strip().lower().replace(" ", "_").replace("-", "_")
    try:
        return ContractType(normalized)
    except ValueError:
        logger.info("model returned an unrecognised contract type %r, using OTHER", raw_type)
        return ContractType.OTHER


def save_ai_contract_type(
    organization_id: str,
    contract_id: str,
    contract_type: ContractType,
) -> bool:
    """Set contract_type (source "ai") on one tenant-scoped contract.

    Never overwrites a manual correction: if the contract's current
    contract_type_source is already MANUAL, this is a no-op. That can
    happen if classification finishes after a user has already corrected
    the type -- e.g. a slow reprocessing run racing a user's edit -- and a
    manual correction must always win over an AI-detected value, never the
    other way round.

    The "is it manual" check and the write are made atomic against a
    concurrent write using an ETag-conditioned replace: a plain
    read-then-check-then-write has a race window where a manual correction
    could land in between the read and the write and get silently
    clobbered anyway. If the ETag no longer matches (something else wrote
    to this contract in between), the write is not retried -- the other
    write already won, so this call simply reports it did not apply and
    returns False, the same value used for "the contract does not exist".

    Returns False if the contract does not exist, if this write lost a
    concurrency race, or if the current value is already a manual
    correction.
    """
    container = get_contracts_container()
    rows = list(
        container.query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.id = @id",
            parameters=[
                {"name": "@type", "value": DocumentType.CONTRACT.value},
                {"name": "@id", "value": contract_id},
            ],
            partition_key=organization_id,
        )
    )
    if not rows:
        return False

    current = rows[0]
    if current.get("contractTypeSource") == ContractTypeSource.MANUAL.value:
        logger.info(
            "skipping AI classification write for contract %s: already manually set",
            contract_id,
        )
        return False

    contract = ContractDocument.model_validate(current)
    contract.contract_type = contract_type
    contract.contract_type_source = ContractTypeSource.AI

    try:
        container.replace_item(
            item=contract.id,
            body=contract.to_item(),
            etag=current["_etag"],
            match_condition=MatchConditions.IfNotModified,
        )
    except exceptions.CosmosAccessConditionFailedError:
        # something else -- a manual correction, or another classification
        # run -- wrote to this contract between our read and our write.
        # don't retry: that write already won
        logger.info(
            "contract %s was modified concurrently, skipping this write",
            contract_id,
        )
        return False

    return True


def classify_and_save_contract_type(
    organization_id: str,
    contract_id: str,
    full_text: str,
) -> ContractType | None:
    """Classify a contract's type from its text and store the result.

    Returns None (and stores nothing further) when there is no text to
    classify, when the model call/response fails, or when persisting the
    result fails -- callers in the processing pipeline treat all of these
    as "leave it unclassified", not as a reason to fail the whole run,
    since this is an enrichment step, not a requirement for a contract to
    be usable. In particular, a transient Cosmos error while saving must
    not propagate out of this function: the model call already succeeded,
    losing that work to an unrelated storage hiccup would be worse than
    just leaving the contract unclassified for now.
    """
    if not full_text or not full_text.strip():
        logger.warning("contract %s has no text to classify", contract_id)
        return None

    try:
        result = classify_contract(full_text)
    except (ClassificationError, RuntimeError):
        logger.exception("classification failed for contract %s", contract_id)
        return None

    try:
        save_ai_contract_type(
            organization_id,
            contract_id,
            result.contract_type,
        )
    except exceptions.CosmosHttpResponseError:
        logger.exception(
            "failed to persist classification for contract %s", contract_id
        )
        return None

    logger.info(
        "classified contract %s as %s",
        contract_id,
        result.contract_type.value,
    )
    return result.contract_type
